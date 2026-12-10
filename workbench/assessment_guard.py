"""Durable assessment policy and idempotent, server-driven finalization."""
import hashlib
import json
import logging
import re
import threading
from datetime import datetime, timedelta
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction, close_old_connections
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from .models import (AssessmentGuardState, Assignment, SQLTest, TestAttempt, TestAnswer,
                     Submission, DailyTaskAnswerDraft, ProjectExecution, AuditEvent)

log = logging.getLogger(__name__)
EVENTS = {'tab_hidden', 'focus_lost', 'fullscreen_exit'}

def enabled():
    return getattr(settings, 'ASSESSMENT_GUARD_ENABLED', True)

def identity(item, kind, user):
    from .daily_task_workflow import daily_task_mappings, daily_task_started_at, start_daily_task_timer
    if kind == 'test':
        attempt, _ = TestAttempt.objects.get_or_create(test=item, student=user, defaults={'status':'in_progress'})
        return item, attempt.started_at, f'test:{attempt.pk}:{attempt.started_at.isoformat()}'
    tasks = daily_task_mappings(item).order_by('pk')
    anchor = tasks.first() or item
    started = daily_task_started_at(anchor, user)
    if not started and anchor.duration_minutes:
        started = start_daily_task_timer(anchor, user)
    return anchor, started, f'daily:{anchor.pk}:{started.isoformat() if started else "untimed"}'

def deadline_for(item, kind, user, started):
    candidates = []
    duration = getattr(item, 'duration_minutes', None)
    if duration and started:
        candidates.append(started + timedelta(minutes=duration))
    if kind == 'daily_task':
        cutoff = item.late_until or (item.due_at if item.late_policy == 'lock' else None)
        if cutoff: candidates.append(cutoff)
    else:
        attempt = TestAttempt.objects.get(test=item, student=user)
        cutoff = item.late_until or item.ends_at
        if cutoff and not attempt.allow_late_access:candidates.append(cutoff)
        if item.schedule_frequency != SQLTest.ScheduleFrequency.ANYTIME and item.schedule_end_time and not attempt.allow_full_duration:
            local_start = timezone.localtime(started)
            end = timezone.make_aware(datetime.combine(local_start.date(), item.schedule_end_time))
            if item.schedule_start_time and item.schedule_start_time > item.schedule_end_time and local_start.time() >= item.schedule_start_time:
                end += timedelta(days=1)
            if attempt.allow_late_access and end < started:end=started+timedelta(minutes=1)
            candidates.append(end)
    return min(candidates) if candidates else None

def get_guard(item, kind, user):
    anchor, started, key = identity(item, kind, user)
    # Daily submission removes timer drafts. Keep its confirmed guard on review pages.
    if kind == 'daily_task' and Submission.objects.filter(assignment=anchor, student=user).exists():
        previous = AssessmentGuardState.objects.filter(student=user, kind=kind, activity_id=anchor.pk, submitted_at__isnull=False).order_by('-pk').first()
        if previous: return previous, anchor
    guard, _ = AssessmentGuardState.objects.get_or_create(student=user, kind=kind, activity_id=anchor.pk,
        attempt_key=hashlib.sha256(key.encode()).hexdigest(), defaults={
            'deadline': deadline_for(anchor, kind, user, started),
            'max_violations': max(1, min(20, int(getattr(settings, 'ASSESSMENT_MAX_VIOLATIONS', 3))))})
    return guard, anchor

def due_reason(guard, now=None):
    now = now or timezone.now()
    if guard.deadline and now >= guard.deadline: return 'time_expired'
    if guard.violation_count >= guard.max_violations: return 'violation_limit'
    return guard.pending_reason

def state_payload(guard):
    item=(SQLTest if guard.kind=='test' else Assignment).objects.filter(pk=guard.activity_id).only('restrict_paste').first()
    restrict_paste=item.restrict_paste if item else True
    return {'guardId':guard.pk, 'studentId':guard.student_id, 'kind':guard.kind, 'activityId':guard.activity_id,
        'serverNow':timezone.now().isoformat(), 'deadline':guard.deadline.isoformat() if guard.deadline else None,
        'maxViolations':guard.max_violations, 'violations':guard.violation_count,
        'restrictPaste':restrict_paste, 'started':bool(guard.started_at), 'submitted':bool(guard.submitted_at),
        'pendingReason':due_reason(guard), 'result':guard.result,
        'endpoint':f'/api/portal/assessment-guard/{guard.kind}/{guard.activity_id}' }

def context_for(item, kind, user):
    if not enabled(): return None
    guard, _ = get_guard(item, kind, user)
    completed = TestAttempt.objects.filter(test=item,student=user,submitted_at__isnull=False).first() if kind=='test' else Submission.objects.filter(assignment=item,student=user).first()
    if completed and not guard.submitted_at:
        guard.submitted_at=completed.submitted_at;guard.submission_reason='manual';guard.result={'ok':True,'message':'Assessment already submitted.','reason':'manual'}
        guard.save(update_fields=['submitted_at','submission_reason','result'])
    return state_payload(guard)

def write_error(item, kind, user):
    if not enabled(): return ''
    guard, _ = get_guard(item, kind, user)
    if guard.submitted_at or due_reason(guard): return 'This assessment is locked for final submission. Reload to view its submission status.'
    if not guard.started_at: return 'Start the protected assessment in fullscreen before entering or saving answers.'
    return ''

def valid_sql(value):
    if not isinstance(value, str) or not value.strip(): return ''
    from .assessment_sandbox import checked_statements
    try:
        statements = checked_statements(value)
        return statements[0] if len(statements) == 1 else ''
    except (ValueError, TypeError): return ''

def snapshot_answers(guard, item):
    """Read eligible persisted SQL; never trust an answer in a guard request."""
    cutoff = guard.locked_at or (guard.deadline if guard.deadline and timezone.now() >= guard.deadline else None)
    user = guard.student
    if guard.kind == 'test':
        allowed = {str(q.pk): item for q in item.questions.all()}
        answers = {str(a.question_id):a.answer for a in TestAnswer.objects.filter(attempt__test=item, attempt__student=user)}
        ids = [item.pk]
    else:
        from .daily_task_workflow import daily_task_mappings
        tasks = list(daily_task_mappings(item))
        allowed = {str(task.pk):task for task in tasks}; ids = [task.pk for task in tasks]
        answers = {str(d.assignment_id):d.answer for d in DailyTaskAnswerDraft.objects.filter(student=user, assignment_id__in=ids)
                   if (not cutoff or d.updated_at <= cutoff) and (d.is_executed or allowed[str(d.assignment_id)].allow_unexecuted_statements)}
    answers = {**guard.answers, **answers}
    for run in reversed(list(ProjectExecution.objects.filter(owner=user, activity_kind=guard.kind, activity_id__in=ids).order_by('-pk')[:20])):
        if cutoff and run.updated_at > cutoff: continue
        state = run.workspace_state or {}
        for qid, value in state.get('drafts', {}).items():
            if qid in allowed and allowed[qid].allow_unexecuted_statements:
                sql = valid_sql(value)
                if sql: answers[qid] = sql
        for result in run.results or []:
            index = result.get('index', -1)
            if result.get('status') != 'success' or result.get('inputMethod') != 'typed' or not isinstance(index,int) or index < run.setup_statement_count: continue
            qid = str(state.get('statementQuestionIds', {}).get(str(index), run.activity_id if guard.kind == 'daily_task' else ''))
            if qid in allowed:
                sql = valid_sql(result.get('statement', ''))
                if sql: answers[qid] = sql
    guard.answers = {qid:sql for qid,sql in answers.items() if qid in allowed and isinstance(sql,str)}
    guard.save(update_fields=['answers'])

def _finish(guard, item, reason):
    now = timezone.now(); user = guard.student
    if guard.kind == 'test':
        attempt, _ = TestAttempt.objects.get_or_create(test=item, student=user)
        attempt = TestAttempt.objects.select_for_update().get(pk=attempt.pk)
        if not attempt.submitted_at:
            for question in item.questions.all():
                TestAnswer.objects.get_or_create(attempt=attempt, question=question, defaults={
                    'answer':guard.answers.get(str(question.pk), ''), 'feedback':''})
            attempt.status='submitted';attempt.submitted_at=now;attempt.score=None
            attempt.save(update_fields=['status','submitted_at','score'])
            if item.grading_mode != SQLTest.GradingMode.MANUAL:
                from .test_reevaluation import queue_reevaluation
                queue_reevaluation(item,user,attempt,None,'submission_test')
    else:
        from .daily_task_workflow import daily_task_mappings, late_submission
        from .test_reevaluation import queue_daily_submission
        for task in daily_task_mappings(item):
            draft = DailyTaskAnswerDraft.objects.filter(assignment=task,student=user).first()
            answer = guard.answers.get(str(task.pk),'')
            if draft and (not guard.deadline or draft.updated_at <= guard.deadline) and (draft.is_executed or task.allow_unexecuted_statements):
                answer = draft.answer
            submission, created = Submission.objects.get_or_create(assignment=task,student=user,defaults={
                'answer':answer, 'submitted_at':now, 'first_attempt_at':now, 'last_attempt_at':now,
                'is_late':late_submission(task,now), 'feedback':'' if answer else 'No eligible answer was saved before submission.'})
            if created and task.grading_mode != Assignment.GradingMode.MANUAL:
                if answer: queue_daily_submission(task,submission,user)
                else:
                    submission.status=Submission.Status.AUTO_GRADED;submission.score=Decimal('0');submission.reviewed_at=now
                    submission.save(update_fields=['status','score','reviewed_at'])
            # Retain timer/progress records for audit and attempt identity; they are now read-only.
    ids = [item.pk]
    if guard.kind == 'daily_task':
        from .daily_task_workflow import daily_task_mappings
        ids = list(daily_task_mappings(item).values_list('pk', flat=True))
    ProjectExecution.objects.filter(owner=user,activity_kind=guard.kind,activity_id__in=ids).exclude(status__in=['completed','cancelled']).update(status='cancelled',slot_reserved=False,schema_expires_at=now)
    guard.submitted_at=now;guard.submission_reason=reason;guard.pending_reason=''
    guard.result={'ok':True,'message':'Assessment submitted. Only eligible server-saved progress was included. Results will be available after evaluation.','reason':reason}
    guard.save(update_fields=['submitted_at','submission_reason','pending_reason','result'])
    AuditEvent.objects.create(actor=user,action='assessment_protected_submit',target=f'{guard.kind}:{guard.activity_id}',details={'guardId':guard.pk,'reason':reason,'violations':guard.violation_count})
    return guard

@transaction.atomic
def finalize(guard_id, requested_reason=None):
    guard=AssessmentGuardState.objects.select_for_update().select_related('student').get(pk=guard_id)
    if guard.submitted_at: return guard
    model = SQLTest if guard.kind=='test' else Assignment
    item=model.objects.filter(pk=guard.activity_id).first()
    superseded = item is None
    if item and guard.kind == 'test':
        attempt=TestAttempt.objects.filter(test=item,student=guard.student).first()
        key=f'test:{attempt.pk}:{attempt.started_at.isoformat()}' if attempt else ''
        superseded = hashlib.sha256(key.encode()).hexdigest() != guard.attempt_key
    if superseded:
        guard.submitted_at=timezone.now();guard.submission_reason='superseded';guard.result={'ok':True,'message':'This assessment attempt has been replaced or removed.'}
        guard.save(update_fields=['submitted_at','submission_reason','result'])
        return guard
    reason=due_reason(guard)
    if not reason: raise ValueError('The server has not reached the automatic submission threshold.')
    if not guard.locked_at:
        guard.locked_at=guard.deadline if reason=='time_expired' else timezone.now()
        guard.save(update_fields=['locked_at'])
    snapshot_answers(guard,item)
    return _finish(guard,item,reason)

@login_required
@never_cache
@require_POST
def guard_action(request,kind,item_id):
    from .views import same_origin
    from .portal_views import _active_portal_role
    from .assessment_sandbox import assessment_for
    if not same_origin(request) or _active_portal_role(request) != 'STUDENT':
        return JsonResponse({'error':'Student same-origin access is required.'},status=403)
    if not enabled(): return JsonResponse({'error':'Assessment protection is disabled.'},status=409)
    try:
        if len(request.body)>65536: raise ValueError('Request too large.')
        payload=json.loads(request.body or '{}')
        if not isinstance(payload,dict): raise ValueError('Invalid request.')
        # Existing attempts can still finalize after their schedule window closes.
        guard=AssessmentGuardState.objects.filter(pk=payload.get('guardId'),student=request.user,kind=kind,activity_id=item_id).first()
        if guard:
            item=(SQLTest if kind=='test' else Assignment).objects.get(pk=item_id)
        else:
            item=assessment_for(request,kind,item_id)
            guard,item=get_guard(item,kind,request.user)
            if payload.get('guardId') != guard.pk: return JsonResponse({'error':'Attempt changed. Reload this assessment.'},status=409)
        current,_=get_guard(item,kind,request.user)
        if current.pk != guard.pk:return JsonResponse({'error':'Attempt changed. Reload this assessment.'},status=409)
        with transaction.atomic():
            guard=AssessmentGuardState.objects.select_for_update().get(pk=guard.pk)
            if not guard.submitted_at:
                action=payload.get('action')
                if action not in {'start','status','events','submit'}: raise ValueError('Unknown protection action.')
                if action=='start' and not guard.started_at:
                    guard.started_at=timezone.now()
                events=payload.get('events',[])
                if not isinstance(events,list) or len(events)>30: raise ValueError('Invalid event batch.')
                if events and not guard.started_at: raise ValueError('Start the assessment before reporting events.')
                seen={event['id'] for event in guard.events}
                if not due_reason(guard):
                    for event in events:
                        if not isinstance(event,dict) or event.get('reason') not in EVENTS or not re.fullmatch(r'[a-zA-Z0-9_-]{16,80}',str(event.get('id',''))): raise ValueError('Invalid security event.')
                        if event['id'] not in seen:
                            guard.events.append({'id':event['id'],'reason':event['reason'],'at':timezone.now().isoformat()});seen.add(event['id']);guard.violation_count+=1
                            if guard.violation_count>=guard.max_violations:break
                guard.events=guard.events[-200:];guard.last_seen_at=timezone.now()
                guard.pending_reason=due_reason(guard)
                if guard.pending_reason and not guard.locked_at:guard.locked_at=guard.deadline if guard.pending_reason=='time_expired' else timezone.now()
                guard.save(update_fields=['started_at','events','violation_count','last_seen_at','pending_reason','locked_at'])
                if not guard.pending_reason: snapshot_answers(guard,item)
        if not guard.submitted_at and (due_reason(guard) or payload.get('action')=='submit'):
            guard=finalize(guard.pk,payload.get('reason'))
        return JsonResponse(state_payload(guard))
    except PermissionError as error:return JsonResponse({'error':str(error)},status=403)
    except (Assignment.DoesNotExist,SQLTest.DoesNotExist,AssessmentGuardState.DoesNotExist):return JsonResponse({'error':'Assessment not found.'},status=404)
    except (ValueError,TypeError,json.JSONDecodeError) as error:return JsonResponse({'error':str(error)},status=400)

def expire_due(limit=50):
    from django.db.models import Q
    query=AssessmentGuardState.objects.filter(submitted_at__isnull=True).filter(Q(deadline__lte=timezone.now())|~Q(pending_reason=''))
    for guard_id in list(query.order_by('pk').values_list('pk',flat=True)[:limit]):
        try:finalize(guard_id)
        except Exception:log.exception('Protected assessment finalization failed for guard %s',guard_id)

_worker_started=False
_worker_lock=threading.Lock()
def start_worker():
    import sys
    global _worker_started
    if 'test' in sys.argv or not getattr(settings,'ASSESSMENT_GUARD_WORKER_AUTOSTART',True):return
    with _worker_lock:
        if _worker_started:return
        _worker_started=True
        def loop():
            import time
            while True:
                close_old_connections()
                try:expire_due()
                except Exception:log.exception('Assessment protection worker unavailable; will retry.')
                finally:close_old_connections()
                time.sleep(5)
        threading.Thread(target=loop,daemon=True,name='assessment-protection').start()


def lock_for_write(item, kind, user):
    if not enabled(): return
    guard, _ = get_guard(item,kind,user)
    AssessmentGuardState.objects.select_for_update().get(pk=guard.pk)
    error=write_error(item,kind,user)
    if error: raise ValueError(error)
    return guard


def capture_progress(item,kind,user):
    if not enabled(): return
    guard,anchor=get_guard(item,kind,user)
    snapshot_answers(guard,anchor)


def confirm_existing(item,kind,user,guard_id=None):
    if not enabled(): return
    guard=AssessmentGuardState.objects.get(pk=guard_id,student=user) if guard_id else get_guard(item,kind,user)[0]
    guard.submitted_at=timezone.now();guard.submission_reason='manual';guard.pending_reason=''
    guard.result={'ok':True,'message':'Assessment submitted successfully.','reason':'manual'}
    guard.save(update_fields=['submitted_at','submission_reason','pending_reason','result'])


@login_required
@require_POST
@transaction.atomic
def paste_policy(request,kind,item_id):
    from django.shortcuts import redirect
    from .views import same_origin
    from .portal_views import _active_portal_role
    if not same_origin(request) or _active_portal_role(request) not in {'TEACHER','ADMIN'}:
        return JsonResponse({'error':'Teacher access is required.'},status=403)
    if kind not in {'test','daily_task'}:return JsonResponse({'error':'Unknown assessment type.'},status=400)
    model=SQLTest if kind=='test' else Assignment
    query=model.objects.select_for_update().filter(pk=item_id)
    if not request.user.is_superuser and _active_portal_role(request)!='ADMIN':query=query.filter(created_by=request.user)
    item=query.first()
    if item is None:return JsonResponse({'error':'Assessment not found.'},status=404)
    is_json=(request.content_type or '').startswith('application/json')
    if is_json:
        try:data=json.loads(request.body or '{}')
        except (ValueError,TypeError):return JsonResponse({'error':'Invalid request.'},status=400)
        value=data.get('restrictPaste') if isinstance(data,dict) else None
        if not isinstance(value,bool):return JsonResponse({'error':'Choose whether paste is restricted.'},status=400)
    else:
        if request.POST.get('paste_policy_present')!='1':return JsonResponse({'error':'Reload the paste setting form and try again.'},status=400)
        value=request.POST.get('restrict_paste')=='on'
    if kind=='daily_task':
        from .daily_task_workflow import daily_task_mappings
        daily_task_mappings(item).update(restrict_paste=value)
    else:
        item.restrict_paste=value;item.save(update_fields=['restrict_paste'])
    AuditEvent.objects.create(actor=request.user,action='assessment_paste_policy',target=f'{kind}:{item_id}',details={'restrictPaste':value})
    if is_json:return JsonResponse({'ok':True,'restrictPaste':value})
    return redirect('/portal/tests/?view=mappings' if kind=='test' else '/portal/daily-tasks/?view=tasks')
