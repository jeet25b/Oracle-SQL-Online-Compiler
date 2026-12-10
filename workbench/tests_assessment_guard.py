from datetime import timedelta
from unittest.mock import patch
import json
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone
from workbench.models import (PortalUser,Course,ClassSection,Enrollment,SQLTest,SQLTestQuestion,
    TestAttempt,TestAnswer,Assignment,DailyTaskAnswerDraft,Submission,AssessmentGuardState,AuditEvent)
from workbench.assessment_guard import get_guard,guard_action,write_error,expire_due,context_for,confirm_existing

@override_settings(ASSESSMENT_GUARD_ENABLED=True,ASSESSMENT_GUARD_WORKER_AUTOSTART=False,ASSESSMENT_WORKER_AUTOSTART=False)
class AssessmentGuardTests(TestCase):
    def setUp(self):
        self.teacher=PortalUser.objects.create_user(username='guard-teacher',role='TEACHER')
        self.student=PortalUser.objects.create_user(username='guard-student',role='STUDENT')
        self.other=PortalUser.objects.create_user(username='guard-other',role='STUDENT')
        course=Course.objects.create(code='GUARD',name='Guard course')
        self.section=ClassSection.objects.create(course=course,name='A')
        Enrollment.objects.create(student=self.student,class_section=self.section)
        self.test=SQLTest.objects.create(course=course,class_section=self.section,created_by=self.teacher,title='Protected test',published=True,duration_minutes=60,grading_mode=SQLTest.GradingMode.MANUAL)
        self.question=SQLTestQuestion.objects.create(test=self.test,prompt='Select one',expected_sql='SELECT 1 FROM dual;')
        self.second=SQLTestQuestion.objects.create(test=self.test,prompt='Select two',expected_sql='SELECT 2 FROM dual;')
        self.guard,_=get_guard(self.test,'test',self.student)
        self.factory=RequestFactory()
    def request(self,guard=None,action='status',events=None,user=None,**extra):
        guard=guard or self.guard
        request=self.factory.post(f'/api/portal/assessment-guard/{guard.kind}/{guard.activity_id}',json.dumps({'guardId':guard.pk,'action':action,'events':events or [],**extra}),content_type='application/json')
        request.user=user or self.student;request.session={'portal_active_role':'STUDENT'}
        with patch('workbench.views.same_origin',return_value=True):return guard_action(request,guard.kind,guard.activity_id)
    def event(self,n,reason='tab_hidden'):return {'id':f'event_{n:020d}','reason':reason}
    def start(self,guard=None):
        response=self.request(guard,action='start');self.assertEqual(response.status_code,200,response.content)
    def test_start_required_and_deadline_is_server_anchored(self):
        original=self.guard.deadline
        self.assertIn('fullscreen',write_error(self.test,'test',self.student))
        response=self.request(action='start',deadline='2099-01-01',maxViolations=999)
        self.guard.refresh_from_db();self.assertEqual(self.guard.deadline,original);self.assertEqual(self.guard.max_violations,3)
        self.assertEqual(write_error(self.test,'test',self.student),'')
    def test_duplicate_events_do_not_count_twice_and_limit_finalizes(self):
        self.start();attempt=TestAttempt.objects.get(test=self.test,student=self.student)
        TestAnswer.objects.create(attempt=attempt,question=self.question,answer='SELECT 1 FROM dual;')
        for _ in range(2):self.assertEqual(self.request(action='events',events=[self.event(1)]).status_code,200)
        self.guard.refresh_from_db();self.assertEqual(self.guard.violation_count,1)
        response=self.request(action='events',events=[self.event(2),self.event(3)])
        self.assertTrue(json.loads(response.content)['submitted']);attempt.refresh_from_db();self.assertEqual(attempt.status,'submitted')
        self.assertEqual(attempt.answers.count(),2);self.assertEqual(attempt.answers.get(question=self.question).answer,'SELECT 1 FROM dual;')
        self.assertIn('locked',write_error(self.test,'test',self.student))
        self.request(action='submit');self.assertEqual(AuditEvent.objects.filter(action='assessment_protected_submit').count(),1)
    def test_expiry_worker_submits_without_browser_or_sandbox(self):
        self.guard.answers={str(self.question.pk):'SELECT 1 FROM dual;'};self.guard.deadline=timezone.now()-timedelta(seconds=2);self.guard.save()
        expire_due();self.guard.refresh_from_db();self.assertIsNotNone(self.guard.submitted_at)
        self.assertEqual(self.guard.submission_reason,'time_expired')
        self.assertEqual(TestAnswer.objects.get(question=self.question).answer,'SELECT 1 FROM dual;')
        expire_due();self.assertEqual(AuditEvent.objects.filter(action='assessment_protected_submit').count(),1)
    def test_failed_finalization_keeps_events_and_pending_reason_for_retry(self):
        self.start()
        with patch('workbench.assessment_guard._finish',side_effect=ValueError('Temporary failure')):
            response=self.request(action='events',events=[self.event(1),self.event(2),self.event(3)])
        self.assertEqual(response.status_code,400)
        self.guard.refresh_from_db();self.assertEqual(self.guard.violation_count,3);self.assertEqual(self.guard.pending_reason,'violation_limit');self.assertIsNone(self.guard.submitted_at)
        expire_due();self.guard.refresh_from_db();self.assertIsNotNone(self.guard.submitted_at)
    def test_client_cannot_force_early_timeout_or_add_answers_at_expiry(self):
        self.start();response=self.request(action='submit',reason='time_expired')
        self.assertEqual(response.status_code,400);self.assertFalse(TestAttempt.objects.get(test=self.test,student=self.student).submitted_at)
        self.guard.deadline=timezone.now()-timedelta(seconds=1);self.guard.save()
        response=self.request(action='submit',answers={str(self.question.pk):'SELECT secret FROM accounts;'})
        self.assertTrue(json.loads(response.content)['submitted']);self.assertEqual(TestAnswer.objects.get(question=self.question).answer,'')
    def test_another_student_cannot_use_guard_id(self):
        response=self.request(user=self.other);self.assertEqual(response.status_code,403)
        self.guard.refresh_from_db();self.assertEqual(self.guard.violation_count,0)
    def test_replaced_attempt_is_not_submitted_by_old_guard(self):
        TestAttempt.objects.filter(test=self.test,student=self.student).delete()
        new=TestAttempt.objects.create(test=self.test,student=self.student)
        self.guard.deadline=timezone.now()-timedelta(seconds=1);self.guard.save();expire_due();new.refresh_from_db()
        self.assertIsNone(new.submitted_at);self.guard.refresh_from_db();self.assertEqual(self.guard.submission_reason,'superseded')
    def test_daily_task_timeout_uses_eligible_draft_and_is_idempotent(self):
        task=Assignment.objects.create(class_section=self.section,created_by=self.teacher,title='Protected daily',published=True,duration_minutes=5,grading_mode=Assignment.GradingMode.MANUAL)
        guard,_=get_guard(task,'daily_task',self.student);self.start(guard)
        DailyTaskAnswerDraft.objects.filter(student=self.student,assignment=task).update(answer='SELECT 1 FROM dual;',is_executed=True,updated_at=timezone.now()-timedelta(minutes=2))
        guard.deadline=timezone.now()-timedelta(seconds=1);guard.save();expire_due();expire_due()
        self.assertEqual(Submission.objects.filter(assignment=task,student=self.student).count(),1)
        self.assertEqual(Submission.objects.get(assignment=task,student=self.student).answer,'SELECT 1 FROM dual;')
    def test_late_daily_draft_is_not_accepted(self):
        task=Assignment.objects.create(class_section=self.section,created_by=self.teacher,title='Late daily',published=True,duration_minutes=5,grading_mode=Assignment.GradingMode.MANUAL)
        guard,_=get_guard(task,'daily_task',self.student)
        guard.deadline=timezone.now()-timedelta(minutes=1);guard.save()
        DailyTaskAnswerDraft.objects.filter(assignment=task,student=self.student).update(answer='SELECT 999 FROM dual;',is_executed=True,updated_at=timezone.now())
        expire_due();self.assertEqual(Submission.objects.get(assignment=task,student=self.student).answer,'')
    def test_manual_confirmation_and_review_context_are_closed(self):
        self.start();guard_id=self.guard.pk
        attempt=TestAttempt.objects.get(test=self.test,student=self.student);attempt.submitted_at=timezone.now();attempt.status='submitted';attempt.save()
        confirm_existing(self.test,'test',self.student,guard_id=guard_id)
        self.assertTrue(context_for(self.test,'test',self.student)['submitted'])

    def make_run(self,kind=None,item=None):
        from workbench.models import OracleConnectionProfile,ProjectExecution
        profile=OracleConnectionProfile.objects.create(owner=self.teacher,name='Guard sandbox',username='RUNNER',connect_string='db.invalid/service')
        return ProjectExecution.objects.create(owner=self.student,student=self.student,sandbox_connection=profile,name='Guard sandbox',activity_kind=kind or 'test',activity_id=(item or self.test).pk,status='ready',schema_expires_at=timezone.now()+timedelta(minutes=30),workspace_state={},statements=[],results=[])
    def sandbox_request(self,payload,kind='test',item=None):
        from workbench.assessment_sandbox import assessment_action
        item=item or self.test
        request=self.factory.post('/api/portal/sandbox/',json.dumps(payload),content_type='application/json')
        request.user=self.student;request.session={'portal_active_role':'STUDENT'}
        with patch('workbench.assessment_sandbox.same_origin',return_value=True):return assessment_action(request,kind,item.pk)
    def test_sandbox_writes_reject_missing_start_and_expired_guard(self):
        run=self.make_run()
        payload={'action':'draft','runId':run.pk,'questionId':self.question.pk,'sql':'SELECT 1 FROM dual;','inputMethod':'typed'}
        self.assertEqual(self.sandbox_request(payload).status_code,400)
        self.start();self.assertEqual(self.sandbox_request(payload).status_code,200)
        self.guard.deadline=timezone.now()-timedelta(seconds=1);self.guard.save()
        payload['sql']='SELECT 999 FROM dual;'
        self.assertEqual(self.sandbox_request(payload).status_code,400)
        run.refresh_from_db();self.assertNotIn('999',str(run.workspace_state))
    def test_forged_auto_submit_flag_does_not_skip_answer_validation(self):
        import threading
        from types import SimpleNamespace
        self.start();run=self.make_run()
        client=SimpleNamespace(lock=threading.Lock(),execute=lambda sql:None)
        with patch('workbench.assessment_sandbox.project_session',return_value=client):
            response=self.sandbox_request({'action':'submit','runId':run.pk,'autoSubmit':True,'questionId':self.question.pk,'sql':'SELECT 1 FROM dual; SELECT 2 FROM dual;'})
        self.assertEqual(response.status_code,400)
        self.assertIsNone(TestAttempt.objects.get(test=self.test,student=self.student).submitted_at)
    def test_daily_manual_submission_confirms_original_guard(self):
        import threading
        from types import SimpleNamespace
        task=Assignment.objects.create(class_section=self.section,created_by=self.teacher,title='Manual daily',published=True,duration_minutes=5,grading_mode=Assignment.GradingMode.MANUAL,allow_unexecuted_statements=True)
        guard,_=get_guard(task,'daily_task',self.student);self.start(guard);run=self.make_run('daily_task',task)
        client=SimpleNamespace(lock=threading.Lock(),execute=lambda sql:None)
        with patch('workbench.assessment_sandbox.project_session',return_value=client),patch('workbench.assessment_sandbox.close_project_session'),patch('workbench.assessment_sandbox.remove_schema'):
            response=self.sandbox_request({'action':'submit','runId':run.pk,'sql':'SELECT 1 FROM dual;'},'daily_task',task)
        self.assertEqual(response.status_code,200,response.content)
        guard.refresh_from_db();self.assertIsNotNone(guard.submitted_at)
        self.assertEqual(context_for(task,'daily_task',self.student)['guardId'],guard.pk)
    def test_page_wires_guard_in_executable_inline_script(self):
        import re
        from workbench.assessment_sandbox import assessment_page
        request=self.factory.get('/portal/sandbox/test/')
        request.user=self.student;request.session={'portal_active_role':'STUDENT'}
        response=assessment_page(request,'test',self.test.pk)
        self.assertEqual(response.status_code,200)
        html=response.content.decode()
        self.assertIn('assessment-guard.js',html)
        scripts=re.findall(r'<script([^>]*)>(.*?)</script>',html,re.S)
        self.assertTrue(any('new ProtectedAssessment' in code and 'src=' not in attrs for attrs,code in scripts))
        import os
        directory=os.environ.get('GUARD_PREVIEW_DIR')
        if directory:
            from pathlib import Path
            Path(directory,'assessment-protected-preview.html').write_text(html,encoding='utf-8')

    def teacher_policy(self,kind,item,user=None,value=False):
        from workbench.assessment_guard import paste_policy
        request=self.factory.post('/api/portal/assessment-paste-policy/',json.dumps({'restrictPaste':value}),content_type='application/json')
        request.user=user or self.teacher;request.session={'portal_active_role':request.user.role}
        with patch('workbench.views.same_origin',return_value=True):return paste_policy(request,kind,item.pk)
    def test_teacher_paste_policy_defaults_on_and_reaches_active_attempt(self):
        self.assertTrue(self.test.restrict_paste);self.start()
        self.request(action='events',events=[self.event(1)])
        response=self.teacher_policy('test',self.test,value=False);self.assertEqual(response.status_code,200)
        response=self.request();state=json.loads(response.content)
        self.assertFalse(state['restrictPaste']);self.assertEqual(state['violations'],1);self.assertEqual(state['maxViolations'],3)
        self.teacher_policy('test',self.test,value=True)
        self.assertTrue(json.loads(self.request().content)['restrictPaste'])
    def test_student_or_other_teacher_cannot_change_paste_policy(self):
        self.assertEqual(self.teacher_policy('test',self.test,user=self.student).status_code,403)
        teacher=PortalUser.objects.create_user(username='another-guard-teacher',role='TEACHER')
        self.assertEqual(self.teacher_policy('test',self.test,user=teacher).status_code,404)
        self.test.refresh_from_db();self.assertTrue(self.test.restrict_paste)
        self.assertEqual(self.teacher_policy('test',self.test,value='false').status_code,400)
    def test_paste_policy_updates_only_same_daily_mapping_group(self):
        from workbench.models import AssessmentDefinition
        entry=AssessmentDefinition.objects.create(kind='daily',created_by=self.teacher,title='Grouped task',payload={})
        first=Assignment.objects.create(assessment=entry,class_section=self.section,created_by=self.teacher,title='Q1',published=True)
        second=Assignment.objects.create(assessment=entry,class_section=self.section,created_by=self.teacher,title='Q2',published=True)
        other_section=ClassSection.objects.create(course=self.section.course,name='B')
        separate=Assignment.objects.create(assessment=entry,class_section=other_section,created_by=self.teacher,title='Other mapping',published=True)
        self.assertTrue(first.restrict_paste)
        self.assertEqual(self.teacher_policy('daily_task',first,value=False).status_code,200)
        first.refresh_from_db();second.refresh_from_db();separate.refresh_from_db()
        self.assertFalse(first.restrict_paste);self.assertFalse(second.restrict_paste);self.assertTrue(separate.restrict_paste)
    def test_teacher_policy_post_requires_csrf(self):
        from django.test import Client,override_settings
        from django.conf import settings
        middleware=['django.contrib.sessions.middleware.SessionMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware']
        with override_settings(MIDDLEWARE=middleware, TLS_ENABLED=False):
            client=Client(enforce_csrf_checks=True);client.force_login(self.teacher)
            session=client.session;session['portal_active_role']='TEACHER';session.save()
            url=f'/api/portal/assessment-paste-policy/test/{self.test.pk}'
            response=client.post(url,json.dumps({'restrictPaste':False}),content_type='application/json',HTTP_ORIGIN='http://testserver')
            self.assertEqual(response.status_code,403)
            client.cookies[settings.CSRF_COOKIE_NAME]='b'*32
            response=client.post(url,json.dumps({'restrictPaste':False}),content_type='application/json',HTTP_ORIGIN='http://testserver',HTTP_X_CSRFTOKEN='b'*32)
            self.assertEqual(response.status_code,200)

    def test_teacher_forms_show_default_enabled_paste_controls(self):
        from workbench.models import TeacherAssignment
        from workbench.portal_views import portal_tests
        from workbench.daily_tasks import daily_tasks
        TeacherAssignment.objects.create(teacher=self.teacher,class_section=self.section)
        task=Assignment.objects.create(class_section=self.section,created_by=self.teacher,title='Default paste policy',published=True)
        for url,view,needle in [('/portal/tests/?view=mappings',portal_tests,'/assessment-paste-policy/test/'),('/portal/daily-tasks/?view=tasks',daily_tasks,'/assessment-paste-policy/daily_task/')]:
            request=self.factory.get(url);request.user=self.teacher;request.session={'portal_active_role':'TEACHER'}
            response=view(request)
            self.assertEqual(response.status_code,200)
            self.assertContains(response,needle)
            self.assertContains(response,'name="restrict_paste" checked')
            import os
            directory=os.environ.get('GUARD_PREVIEW_DIR')
            if directory:
                from pathlib import Path
                Path(directory,('teacher-test-paste.html' if '/tests/' in url else 'teacher-daily-paste.html')).write_bytes(response.content)

    def test_mapping_form_keeps_paste_restricted_unless_explicitly_disabled(self):
        from workbench.models import TeacherAssignment
        from workbench.assessment_library import MappingForm
        TeacherAssignment.objects.create(teacher=self.teacher,class_section=self.section)
        data={'class_sections':[str(self.section.pk)],'late_policy':'allow'}
        form=MappingForm(data,user=self.teacher,kind='daily')
        self.assertTrue(form.is_valid(),form.errors);self.assertTrue(form.cleaned_data['restrict_paste'])
        form=MappingForm({**data,'paste_policy_present':'1'},user=self.teacher,kind='daily')
        self.assertTrue(form.is_valid(),form.errors);self.assertFalse(form.cleaned_data['restrict_paste'])
