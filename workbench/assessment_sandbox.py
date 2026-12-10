"""Tests and daily tasks share the file checker's isolated, resumable sandbox."""
import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.core.exceptions import ObjectDoesNotExist

from .models import (Assignment, DailyTaskAnswerDraft, ProjectExecution,
    ProjectRunnerConfiguration, SQLTest, Submission, TestAttempt, TestAnswer,
    CompilerQueryHistory)
from .project_runner import _payload, render_project_checker, PROJECT_CLIENT_COMMAND
from .project_schemas import finish_previous_checks, remove_schema
from .project_sqlplus import validate_project_command, close_project_session, project_session
from .sql_lexer import split_statements
from .views import same_origin


def assessment_for(request, kind, item_id):
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != 'STUDENT':
        raise PermissionError('Student access is required.')
    if kind == 'test':
        from .daily_tasks import _available_tests_for_student
        from .models import TestAttempt, SQLTest
        # Check if student was granted late access by teacher
        existing_attempt = TestAttempt.objects.filter(test_id=item_id, student=request.user).first()
        late_allowed = existing_attempt and existing_attempt.allow_late_access
        if late_allowed or (existing_attempt and existing_attempt.submitted_at):
            item = SQLTest.objects.filter(pk=item_id, published=True).prefetch_related('questions').first()
        else:
            item = next((test for test in _available_tests_for_student(request.user) if test.pk == item_id), None)
    elif kind == 'daily_task':
        from .daily_tasks import available_daily_tasks_for_student
        item = available_daily_tasks_for_student(request.user).filter(pk=item_id).first()
        if item:
            existing_submission = Submission.objects.filter(assignment=item, student=request.user).first()
            from .daily_task_workflow import submission_window_error
            if not existing_submission and submission_window_error(item, timezone.now()):
                raise PermissionError('This daily task is outside its submission window.')
    else:
        raise ValueError('Unknown assessment type.')
    if not item:
        raise PermissionError('This assessment is not currently available to you.')
    return item


def assessment_context(item, kind, run, user):
    from .daily_task_workflow import daily_task_started_at
    from .daily_tasks import ordered_test_questions
    from .models import TestAttempt, SQLTest
    from datetime import datetime, timedelta
    attempt = None
    saved_answers = {}
    is_submitted = False
    if kind == 'test':
        attempt = TestAttempt.objects.filter(test=item, student=user).first()
        if attempt:
            saved_answers = {str(answer.question_id): answer.answer for answer in attempt.answers.all()}
            is_submitted = bool(attempt.submitted_at)
    else:
        draft = DailyTaskAnswerDraft.objects.filter(assignment=item, student=user).first()
        submission = Submission.objects.filter(assignment=item, student=user).first()
        if draft and draft.answer:
            saved_answers[str(item.pk)] = draft.answer
        if not saved_answers:
            # Recover answers saved before durable daily-task drafts were introduced,
            # including when a newer sandbox run has replaced the original one.
            previous_runs = ProjectExecution.objects.filter(
                owner=user, activity_kind='daily_task', activity_id=item.pk,
            ).order_by('-pk').only('workspace_state')
            for previous_run in previous_runs:
                prior_answer = (previous_run.workspace_state or {}).get('answers', {}).get(str(item.pk))
                if prior_answer:
                    saved_answers[str(item.pk)] = prior_answer
                    DailyTaskAnswerDraft.objects.get_or_create(
                        assignment=item, student=user,
                        defaults={'answer': prior_answer},
                    )
                    break
        if submission and submission.answer:
            saved_answers[str(item.pk)] = submission.answer
        if submission:
            is_submitted = True
    duration = getattr(item, 'duration_minutes', None)
    
    # Calculate effective duration: if student logged in late, restrict to end time unless teacher allowed full duration
    if kind == 'test' and getattr(item, 'schedule_frequency', 'anytime') != SQLTest.ScheduleFrequency.ANYTIME and item.schedule_end_time:
        allow_full = attempt and getattr(attempt, 'allow_full_duration', False)
        if not allow_full:
            local_now = timezone.localtime(timezone.now())
            end_dt = timezone.make_aware(datetime.combine(local_now.date(), item.schedule_end_time))
            if end_dt < local_now and item.schedule_start_time > item.schedule_end_time:
                end_dt += timedelta(days=1)
            mins_until_end = max(1, int((end_dt - local_now).total_seconds() / 60))
            duration = min(duration, mins_until_end)

    total_marks = float(getattr(item, 'max_score', 1.0) if kind == 'daily_task' else getattr(item, 'total_marks', 0))
    started_at = attempt.started_at.isoformat() if attempt and attempt.started_at else (daily_task_started_at(item, user).isoformat() if kind == 'daily_task' and daily_task_started_at(item, user) else None)
    questions = []
    if kind == 'test':
        questions = [{'id':q.pk,'prompt':q.prompt,'position':index+1,'marks':float(q.marks) if hasattr(q,'marks') and q.marks else 1.0} for index,q in enumerate(ordered_test_questions(item,user))]
    elif kind == 'daily_task':
        questions = [{'id':item.pk,'prompt':(item.instructions or item.title),'position':1,'marks':float(getattr(item,'max_score',1.0) or 1.0)}]
    state = dict(run.workspace_state) if run and isinstance(run.workspace_state, dict) else {}
    state['answers'] = {**state.get('answers', {}), **saved_answers}
    state['submittedAnswers'] = dict(saved_answers) if (kind == 'test' and is_submitted) or (kind == 'daily_task' and Submission.objects.filter(assignment=item, student=user).exists()) else {}
    return {'kind':kind,'id':item.pk,'title':item.title,'instructions':(('Instructions\n' + item.general_instructions + '\n\nQuestion\n' + item.instructions) if kind == 'daily_task' and item.general_instructions else item.instructions),
        'state':state,
        'isSubmitted':is_submitted,
        'allowUnexecutedStatements':bool(getattr(item, 'allow_unexecuted_statements', False)),
        'questions':questions,
        'starterSql':getattr(item,'starter_sql',''),
        'durationMinutes':duration,
        'totalMarks':total_marks,
        'startedAt':started_at, 'security':__import__('workbench.assessment_guard',fromlist=['context_for']).context_for(item,kind,user)}


@login_required
@never_cache
@require_http_methods(['GET'])
def assessment_page(request, kind, item_id):
    try:
        item = assessment_for(request,kind,item_id)
    except (ValueError,PermissionError) as exc:
        return JsonResponse({'error':str(exc)},status=403)
    if kind == 'test':
        TestAttempt.objects.get_or_create(test=item, student=request.user, defaults={'started_at': timezone.now(), 'status': 'in_progress'})
    else:
        from .daily_task_workflow import start_daily_task_timer
        start_daily_task_timer(item, request.user)
    run = ProjectExecution.objects.filter(owner=request.user,activity_kind=kind,activity_id=item_id).order_by('-pk').first()
    return render_project_checker(request,assessment_context(item,kind,run,request.user),run)


def checked_statements(source):
    if not isinstance(source,str) or len(source) > 200000:
        raise ValueError('SQL must be text up to 200,000 characters.')
    statements = split_statements(source, sqlplus=True, client_command=PROJECT_CLIENT_COMMAND, infer_block_end=True)
    for statement in statements:
        validate_project_command(statement)
    return statements


def save_answer(request,item,run,question_id,index,unexecuted_sql=''):
    from .daily_task_workflow import assessment_time_limit_error
    time_limit_error = assessment_time_limit_error(item, run.activity_kind, request.user)
    if time_limit_error:
        raise ValueError(time_limit_error)
    result = next((row for row in reversed(run.results) if isinstance(index, int) and row.get('index') == index and row.get('status') == 'success'),None)
    mapped_question_id = (run.workspace_state or {}).get('statementQuestionIds', {}).get(str(index)) if isinstance(index, int) else None
    expected_question_id = str(question_id if run.activity_kind == 'test' else item.pk)
    if mapped_question_id and str(mapped_question_id) != expected_question_id:
        raise ValueError('This SQL execution belongs to a different question. Run the current question before saving.')
    executed_sql = (result.get('statement') or run.statements[index]) if result and result.get('inputMethod') == 'typed' and index >= run.setup_statement_count else ''
    executed_matches = bool(executed_sql and (not unexecuted_sql or executed_sql.strip() == str(unexecuted_sql).strip()))
    if executed_matches:
        sql = executed_sql
    elif getattr(item, 'allow_unexecuted_statements', False):
        statements = checked_statements(unexecuted_sql)
        if len(statements) != 1:
            raise ValueError('Save one SQL statement at a time.')
        sql = statements[0]
    else:
        raise ValueError('Run this exact SQL statement successfully in the sandbox before saving the answer.')
    if run.activity_kind == 'test':
        question = item.questions.get(pk=question_id)
        attempt,_ = TestAttempt.objects.get_or_create(test=item,student=request.user)
        attempt = TestAttempt.objects.select_for_update().get(pk=attempt.pk)
        if attempt.submitted_at:
            raise ValueError('This test has already been submitted.')
        if TestAnswer.objects.filter(attempt=attempt, question=question).exists():
            raise ValueError('An answer has already been saved for this question. Resubmission is locked.')
        TestAnswer.objects.update_or_create(attempt=attempt,question=question,defaults={'answer':sql,'is_correct':None,'score':None,'feedback':''})
    else:
        DailyTaskAnswerDraft.objects.update_or_create(
            assignment=item, student=request.user,
            defaults={'answer':sql, 'is_executed':executed_matches, 'updated_at':timezone.now()},
        )
    state = dict(run.workspace_state)
    answers = dict(state.get('answers',{}))
    answers[str(question_id if run.activity_kind == 'test' else item.pk)] = sql
    state['answers'] = answers
    run.workspace_state = state
    run.save(update_fields=['workspace_state'])
    return sql


def executed_test_run(user,test,answers):
    return typed_assessment_run(user,'test',test.pk,answers)


def typed_assessment_run(user,kind,item_id,answers):
    run = ProjectExecution.objects.filter(owner=user,activity_kind=kind,activity_id=item_id,
        status='ready',schema_removed_at__isnull=True,schema_expires_at__gt=timezone.now()).order_by('-pk').first()
    if run is None:
        raise ValueError('Open the test sandbox and run your answers before submitting.')
    executed = {row.get('statement','').strip() for row in run.results
        if row.get('status') == 'success' and row.get('inputMethod') == 'typed' and row.get('index',-1) >= run.setup_statement_count}
    if any(not answer.strip() or answer.strip() not in executed for answer in answers):
        raise ValueError('Each test answer must be executed successfully in the test sandbox.')
    return run


def submit_assessment(request,item,run):
    if run.status != 'ready':
        raise ValueError('Finish the running SQL and supply any missing variables before submitting.')
    client = project_session(run)
    if not client.lock.acquire(blocking=False):
        raise ValueError('The sandbox is busy. Try submitting again shortly.')
    try:
        client.execute('COMMIT;')
        request._assessment_run = run
        if run.activity_kind == 'test':
            from .portal_views import _grade_sql_test_answers
            attempt,_ = TestAttempt.objects.get_or_create(test=item,student=request.user)
            if attempt.submitted_at:
                raise ValueError('This test has already been submitted.')
            questions = list(item.questions.all())
            answers = {answer.question_id:answer.answer for answer in attempt.answers.all()}

            # A task-wide run maps each successful statement back to its question.
            # This lets students execute a whole test in one batch and submit later.
            statement_question_ids = (run.workspace_state or {}).get('statementQuestionIds', {})
            valid_question_ids = {question.pk for question in questions}
            for result in run.results:
                question_id = statement_question_ids.get(str(result.get('index')))
                try:
                    question_id = int(question_id)
                except (TypeError, ValueError):
                    continue
                if question_id not in valid_question_ids or result.get('status') != 'success' or result.get('inputMethod') != 'typed':
                    continue
                if answers.get(question_id, '').strip():
                    continue
                executed_answer = str(result.get('statement') or '').strip()
                if not executed_answer:
                    continue
                answers[question_id] = executed_answer
                question = next(question for question in questions if question.pk == question_id)
                TestAnswer.objects.update_or_create(
                    attempt=attempt, question=question,
                    defaults={'answer': executed_answer, 'is_correct': None, 'score': None, 'feedback': ''},
                )
            
            # Check if this is an automatic submission on time completion
            payload = getattr(request, '_sandbox_payload', {})
            now = timezone.now()
            is_time_up = False
            if not is_time_up and attempt.started_at and item.duration_minutes:
                is_time_up = (now - attempt.started_at).total_seconds() >= (item.duration_minutes * 60)

            if not is_time_up:
                if getattr(item, 'allow_unexecuted_statements', False):
                    payload_question_id = str(payload.get('questionId', ''))
                    current_sql = str(payload.get('sql', '')).strip()
                    current_question = next((question for question in questions if str(question.pk) == payload_question_id), None)
                    if current_question and current_sql and not answers.get(current_question.pk, '').strip():
                        statements = checked_statements(current_sql)
                        if len(statements) != 1:
                            raise ValueError('Submit one SQL statement per test question.')
                        answers[current_question.pk] = statements[0]
                        TestAnswer.objects.update_or_create(
                            attempt=attempt, question=current_question,
                            defaults={'answer': statements[0], 'is_correct': None, 'score': None, 'feedback': ''},
                        )
                    # Reload answers saved from previous questions, including drafts.
                    for question in questions:
                        if answers.get(question.pk, '').strip():
                            continue
                        draft = run.workspace_state.get('drafts', {}).get(str(question.pk), '').strip()
                        if draft:
                            statements = checked_statements(draft)
                            if len(statements) == 1:
                                answers[question.pk] = statements[0]
                                TestAnswer.objects.update_or_create(
                                    attempt=attempt, question=question,
                                    defaults={'answer': statements[0], 'is_correct': None, 'score': None, 'feedback': ''},
                                )
                if not getattr(item, 'allow_unexecuted_statements', False):
                    executed_test_run(request.user,item,[answer for answer in answers.values() if answer.strip()])
            else:
                pass

            # Both a manual submit and a timer expiry finalize the whole test.
            # Keep unanswered questions visible in the review report and score them as zero.
            for question in questions:
                if not answers.get(question.pk, '').strip():
                    TestAnswer.objects.update_or_create(
                        attempt=attempt, question=question,
                        defaults={'answer': '', 'is_correct': False, 'score': Decimal('0'),
                                  'feedback': 'Time expired before answer was saved.' if is_time_up else 'No answer submitted.'},
                    )

            answered_subset = [q for q in questions if answers.get(q.pk, '').strip()]
            background_grading = item.grading_mode == SQLTest.GradingMode.RESULT_MATCH
            grades = _grade_sql_test_answers(request, item, answered_subset, answers) if answered_subset and not background_grading else {}
            with transaction.atomic():
                attempt = TestAttempt.objects.select_for_update().get(pk=attempt.pk)
                if attempt.submitted_at:
                    raise ValueError('This test has already been submitted.')
                for question in questions:
                    grade = grades.get(question.pk)
                    if grade:
                        TestAnswer.objects.filter(attempt=attempt,question=question).update(
                            is_correct=grade['is_correct'],score=grade['score'],feedback=grade['feedback'])
                attempt.status,attempt.submitted_at = 'submitted',timezone.now()
                attempt.score = (sum((grade['score'] for grade in grades.values()),Decimal('0'))
                                 if item.grading_mode != SQLTest.GradingMode.MANUAL and not background_grading else None)
                attempt.save(update_fields=['status','submitted_at','score'])
                if background_grading:
                    from .test_reevaluation import queue_reevaluation
                    queue_reevaluation(item, request.user, attempt, None, "submission_test")
                if getattr(item, 'email_results_on_submit', False):
                    try:
                        from .portal_views import send_test_result_email
                        send_test_result_email(request.user, item, attempt, request)
                    except Exception as e:
                        pass
            response = {
                'ok': True,
                'message': 'Test submitted. Your result will appear after your teacher reviews and publishes it.',
                'isGraded': False
            }
        else:
            from django.test import RequestFactory
            from .daily_tasks import submit_daily_task_group
            sql = run.workspace_state.get('answers',{}).get(str(item.pk), '')
            if getattr(item, 'allow_unexecuted_statements', False):
                raw_sql = str(getattr(request, '_sandbox_payload', {}).get('sql', '')).strip()
                if raw_sql:
                    statements = checked_statements(raw_sql)
                    if len(statements) != 1:
                        raise ValueError('Submit one SQL statement at a time.')
                    sql = statements[0]
            internal = RequestFactory().post(
                f'/api/portal/daily-tasks/submit-group/{item.pk}',
                json.dumps({'answers': {str(item.pk): sql} if sql else {}}),
                content_type='application/json',
            )
            internal.user,internal.session,internal._assessment_run = request.user,request.session,run
            result = submit_daily_task_group(internal, item.pk)
            raw_response = json.loads(result.content)
            if result.status_code != 200:
                raise ValueError(raw_response.get('error','Unable to submit this task.'))
            current_result = next((row for row in raw_response.get('questions', []) if row.get('taskId') == item.pk), {})
            total_marks = float(getattr(item, 'max_score', 1.0) or 1.0)
            score = float(current_result.get('score', 0.0) or 0.0)
            is_graded = current_result.get('isCorrect') is not None
            response = {
                'ok': True,
                'message': raw_response.get('message', 'Daily task submitted successfully!'),
                'score': score,
                'totalMarks': total_marks,
                'isGraded': is_graded,
                'isCorrect': current_result.get('isCorrect'),
                'feedback': current_result.get('feedback', '')
            }
        run.status = 'completed'
        run.save(update_fields=['status','updated_at'])
    finally:
        client.lock.release()
    close_project_session(run.pk)
    remove_schema(run)
    return response


@login_required
@never_cache
@require_http_methods(['POST'])
@transaction.atomic
def assessment_action(request,kind,item_id):
    if not same_origin(request):
        return JsonResponse({'error':'Cross-origin request blocked.'},status=403)
    try:
        item = assessment_for(request,kind,item_id)
        if kind == 'test' and TestAttempt.objects.filter(test=item, student=request.user, submitted_at__isnull=False).exists():
            raise ValueError('This test has already been submitted. Your saved answers are available for review.')
        if kind == 'daily_task':
            saved_submission = Submission.objects.filter(assignment=item, student=request.user).first()
            if saved_submission:
                raise ValueError('This daily task has already been submitted and is locked. Your answer is available for review.')
        payload = json.loads(request.body or '{}')
        action = payload.get('action')
        from .assessment_guard import lock_for_write
        protected_guard=lock_for_write(item,kind,request.user)
        if action == 'start':
            if kind == 'test' and TestAttempt.objects.filter(test=item,student=request.user,submitted_at__isnull=False).exists():
                raise ValueError('This test has already been submitted.')
            setup = checked_statements(item.sample_schema or 'BEGIN NULL; END;')
            config = ProjectRunnerConfiguration.objects.get(pk=1)
            workspace_state = {}
            if kind == 'test':
                raw_drafts = payload.get('drafts', {})
                if not isinstance(raw_drafts, dict) or len(raw_drafts) > 200:
                    raise ValueError('Invalid saved test progress.')
                valid_question_ids = {str(value) for value in item.questions.values_list('pk', flat=True)}
                if any(str(key) not in valid_question_ids for key in raw_drafts):
                    raise ValueError('Saved progress contains a question outside this test.')
                workspace_state['drafts'] = {str(key): str(value or '')[:200000] for key, value in raw_drafts.items()}
            with transaction.atomic():
                finish_previous_checks(request.user)
                run = ProjectExecution.objects.create(owner=request.user,student=request.user,
                    name=item.title,activity_kind=kind,activity_id=item_id,queue_role='STUDENT',
                    sandbox_connection=config.sandbox_connection,source_text=item.sample_schema,workspace_state=workspace_state,
                    statements=setup,setup_statement_count=len(setup))
                if kind == 'test':
                    attempt, created = TestAttempt.objects.get_or_create(test=item, student=request.user, defaults={'started_at': timezone.now(), 'status': 'in_progress'})
                    if not created and not attempt.started_at:
                        attempt.started_at = timezone.now()
                    if attempt.status == 'suspended':
                        attempt.status = 'in_progress'
                    attempt.save(update_fields=['status', 'started_at'])
                else:
                    from .daily_task_workflow import start_daily_task_timer
                    start_daily_task_timer(item, request.user)
                from .project_queue import enqueue
                transaction.on_commit(lambda:enqueue(run,{}))
            run.refresh_from_db()
            response = _payload(run)
            if kind == 'daily_task':
                from .daily_task_workflow import daily_task_started_at
                started_at = daily_task_started_at(item, request.user)
                response.update({'durationMinutes': item.duration_minutes, 'assessmentStartedAt': started_at.isoformat() if started_at else None})
            return JsonResponse(response,status=201)
        run = ProjectExecution.objects.get(pk=payload.get('runId'),owner=request.user,activity_kind=kind,activity_id=item_id)
        if run.status in {'cancelled','completed'}:
            raise ValueError('This sandbox was ended or replaced by another activity. Start a new sandbox to continue.')
        if run.schema_expires_at and run.schema_expires_at <= timezone.now():
            raise ValueError('This sandbox has expired. Start a new sandbox to continue.')
        if action in {'draft', 'save_progress', 'run', 'save_answer'}:
            from .daily_task_workflow import assessment_time_limit_error
            time_limit_error = assessment_time_limit_error(item, kind, request.user)
            if time_limit_error:
                raise ValueError(time_limit_error)
        if action == 'draft':
            qid=str(payload.get('questionId',''))
            if (kind=='test' and qid not in {str(pk) for pk in item.questions.values_list('pk',flat=True)}) or (kind=='daily_task' and qid!=str(item.pk)):
                raise ValueError('The draft does not belong to this assessment question.')
            if payload.get('inputMethod') != 'typed':
                raise ValueError('Assessment answers must be typed in the sandbox.')
            with transaction.atomic():
                run = ProjectExecution.objects.select_for_update().get(pk=run.pk)
                state = dict(run.workspace_state)
                state['editorSQL'] = str(payload.get('sql',''))[:200000]
                state['questionId'] = str(payload.get('questionId',''))
                drafts = dict(state.get('drafts',{}))
                drafts[state['questionId']] = state['editorSQL']
                state['drafts'] = drafts
                ProjectExecution.objects.filter(pk=run.pk).update(workspace_state=state)
            from .assessment_guard import capture_progress
            capture_progress(item,kind,request.user)
            return JsonResponse({'saved':True})
        if action == 'save_progress':
            if kind != 'test':
                raise ValueError('Use Save task for daily-task progress.')
            raw_drafts = payload.get('drafts', {})
            if not isinstance(raw_drafts, dict) or len(raw_drafts) > 200:
                raise ValueError('Invalid saved test progress.')
            valid_question_ids = {str(value) for value in item.questions.values_list('pk', flat=True)}
            if any(str(key) not in valid_question_ids for key in raw_drafts):
                raise ValueError('Saved progress contains a question outside this test.')
            drafts = {str(key): str(value or '')[:200000] for key, value in raw_drafts.items()}
            question_id = str(payload.get('questionId', ''))
            sql = str(payload.get('sql', ''))[:200000]
            if question_id in valid_question_ids:
                drafts[question_id] = sql
            with transaction.atomic():
                run = ProjectExecution.objects.select_for_update().get(pk=run.pk)
                state = dict(run.workspace_state or {})
                state['drafts'] = drafts
                if question_id in valid_question_ids:
                    state['questionId'] = question_id
                    state['editorSQL'] = sql
                run.workspace_state = state
                run.save(update_fields=['workspace_state', 'updated_at'])
            from .assessment_guard import capture_progress
            capture_progress(item,kind,request.user)
            return JsonResponse({'saved': True, 'message': 'Test progress saved. It has not been submitted.'})
        if action == 'run':
            if payload.get('inputMethod') != 'typed':
                raise ValueError('Assessment answers must be typed in the sandbox. History and file imports are not allowed.')
            question_answers = payload.get('questionAnswers')
            statement_question_ids = []
            statement_question_positions = []
            if question_answers is not None:
                if not isinstance(question_answers, dict) or len(question_answers) > 200:
                    raise ValueError('Invalid question SQL batch.')
                if sum(len(str(value or '')) for value in question_answers.values()) > 200000:
                    raise ValueError('Keep the complete task/test SQL batch under 200,000 characters.')
                if kind == 'test':
                    scoped_items = list(item.questions.order_by('position', 'pk'))
                    prompt_by_id = {str(question.pk): f'Question {question.position}' for question in scoped_items}
                else:
                    from .daily_task_workflow import daily_task_mappings
                    from .daily_tasks import available_daily_tasks_for_student
                    scoped_items = list(available_daily_tasks_for_student(request.user).filter(
                        pk__in=daily_task_mappings(item).values('pk'),
                    ).order_by('pk'))
                    prompt_by_id = {str(task.pk): task.title for task in scoped_items}
                if any(str(key) not in prompt_by_id for key in question_answers):
                    raise ValueError('The SQL batch contains a question outside this task/test.')
                statements = []
                for question in scoped_items:
                    raw = str(question_answers.get(str(question.pk), '') or '').strip()
                    if not raw:
                        continue
                    parsed = checked_statements(raw)
                    if len(parsed) != 1:
                        raise ValueError(f'{prompt_by_id[str(question.pk)]}: enter exactly one SQL statement before running the batch.')
                    statements.extend(parsed)
                    statement_question_ids.append(str(question.pk))
                    statement_question_positions.append(int(getattr(question, 'position', len(statement_question_positions) + 1)))
            else:
                statements = checked_statements(payload.get('sql',''))
                question_id = str(payload.get('questionId', ''))
                if kind == 'test':
                    question = item.questions.filter(pk=question_id).first() if question_id.isdigit() else None
                    if question:
                        statement_question_ids = [str(question.pk)] * len(statements)
                        statement_question_positions = [int(question.position)] * len(statements)
                elif question_id == str(item.pk):
                    statement_question_ids = [question_id] * len(statements)
                    statement_question_positions = [1] * len(statements)
            if not statements:
                raise ValueError('Enter SQL to execute.')
            with transaction.atomic():
                run = ProjectExecution.objects.select_for_update().get(pk=run.pk)
                if run.status not in {'ready','paused'}:
                    raise ValueError('Wait for the current execution to finish.')
                if run.next_index < run.setup_statement_count:
                    raise ValueError('Correct the failed sample setup statement first.')
                state = dict(run.workspace_state or {})
                statement_map = dict(state.get('statementQuestionIds', {}))
                position_map = dict(state.get('statementQuestionPositions', {}))
                reused_indices = []
                if kind == 'test' and len(statement_question_ids) == len(statements):
                    pending = []
                    for sql, qid, position in zip(statements, statement_question_ids, statement_question_positions):
                        match = next((row for row in reversed(run.results) if
                            row.get('status') == 'success' and row.get('inputMethod') == 'typed'
                            and isinstance(row.get('index'), int) and row['index'] >= run.setup_statement_count
                            and str(statement_map.get(str(row['index']), '')) == str(qid)
                            and str(row.get('statement') or run.statements[row['index']]).strip() == sql.strip()), None)
                        if match:
                            reused_indices.append(match['index'])
                        else:
                            pending.append((sql, qid, position))
                    if not pending:
                        response = _payload(run)
                        response.update({'focusStatementIndex': reused_indices[0],
                            'message': 'Already executed. Showing the saved execution result.'})
                        return JsonResponse(response)
                    statements = [entry[0] for entry in pending]
                    statement_question_ids = [entry[1] for entry in pending]
                    statement_question_positions = [entry[2] for entry in pending]
                for offset, question_id in enumerate(statement_question_ids):
                    statement_map[str(run.next_index + offset)] = question_id
                    position_map[str(run.next_index + offset)] = statement_question_positions[offset]
                state.update({'editorSQL':payload.get('sql',''),'questionId':str(payload.get('questionId',''))})
                if statement_question_ids:
                    state['statementQuestionIds'] = statement_map
                    state['statementQuestionPositions'] = position_map
                    if question_answers is not None:
                        drafts = dict(state.get('drafts', {}))
                        for question_id, sql in question_answers.items():
                            drafts[str(question_id)] = str(sql or '')[:200000]
                        state['drafts'] = drafts
                run.statements = run.statements[:run.next_index] + statements
                run.workspace_state = state
                run.save(update_fields=['statements','workspace_state'])
                from .project_queue import enqueue
                transaction.on_commit(lambda:enqueue(run,{}))
            run.refresh_from_db()
            return JsonResponse(_payload(run),status=202)
        if action == 'save_answer':
            with transaction.atomic():
                run = ProjectExecution.objects.select_for_update().get(pk=run.pk)
                save_answer(request,item,run,payload.get('questionId'),payload.get('index'),payload.get('sql', ''))
            from .assessment_guard import capture_progress
            capture_progress(item,kind,request.user)
            return JsonResponse({'message':'Executed answer saved.'})
        if action == 'submit':
            request._sandbox_payload = payload
            result=submit_assessment(request,item,run)
            from .assessment_guard import confirm_existing
            confirm_existing(item,kind,request.user,guard_id=protected_guard.pk if protected_guard else None)
            return JsonResponse(result)
        raise ValueError('Unknown sandbox action.')
    except PermissionError as exc:
        return JsonResponse({'error':str(exc)},status=403)
    except ObjectDoesNotExist:
        return JsonResponse({'error':'Sandbox not found.'},status=404)
    except (ValueError,TypeError,AttributeError) as exc:
        return JsonResponse({'error':str(exc)},status=400)
