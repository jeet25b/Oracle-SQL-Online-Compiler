import json
from unittest.mock import patch
from django.test import TestCase,RequestFactory
from django.utils import timezone
from datetime import timedelta
from .models import (PortalUser,Course,ClassSection,Enrollment,SQLTest,SQLTestQuestion,
    Assignment,OracleConnectionProfile,ProjectRunnerConfiguration,ProjectExecution,TestAnswer)
from .assessment_sandbox import assessment_action,assessment_page,executed_test_run


class AssessmentSandboxTests(TestCase):
    def setUp(self):
        self.teacher=PortalUser.objects.create_user(username='sandbox-teacher',role='TEACHER')
        self.student=PortalUser.objects.create_user(username='sandbox-student',role='STUDENT')
        self.other=PortalUser.objects.create_user(username='sandbox-other',role='STUDENT')
        course=Course.objects.create(code='SBX',name='Sandbox course')
        section=ClassSection.objects.create(course=course,name='A')
        Enrollment.objects.create(student=self.student,class_section=section)
        self.test=SQLTest.objects.create(course=course,class_section=section,created_by=self.teacher,
            title='Sandbox test',published=True,sample_schema='CREATE TABLE employee (id NUMBER);')
        self.question=SQLTestQuestion.objects.create(test=self.test,prompt='Select employees',expected_sql='SELECT * FROM employee;')
        self.task=Assignment.objects.create(class_section=section,created_by=self.teacher,title='Daily SQL',published=True)
        self.profile=OracleConnectionProfile.objects.create(owner=self.teacher,name='Sandbox',username='RUNNER',connect_string='host/pdb')
        ProjectRunnerConfiguration.objects.create(pk=1,sandbox_connection=self.profile)
        self.rf=RequestFactory()

    def request(self,data=None,user=None):
        request=self.rf.get('/portal/sandbox/test/') if data is None else self.rf.post('/api/portal/sandbox/test/',data,content_type='application/json')
        request.user=user or self.student
        request.session={'portal_active_role':'STUDENT'}
        return request

    def start(self,kind,item):
        with patch('workbench.assessment_sandbox.same_origin',return_value=True),patch('workbench.project_queue.enqueue'):
            with self.captureOnCommitCallbacks(execute=True):
                response=assessment_action(self.request({'action':'start'}),kind,item.pk)
        self.assertEqual(response.status_code,201,response.content)
        return ProjectExecution.objects.get(pk=json.loads(response.content)['id'])

    def test_sample_setup_executes_only_once_and_refresh_reuses_run(self):
        run=self.start('test',self.test)
        self.assertEqual(run.statements,['CREATE TABLE employee (id NUMBER);'])
        self.assertEqual(run.setup_statement_count,1)
        run.workspace_state={'editorSQL':'SELECT * FROM employee;','questionId':str(self.question.pk)}
        run.save(update_fields=['workspace_state'])
        for _ in range(2):
            response=assessment_page(self.request(),'test',self.test.pk)
            self.assertContains(response,'SELECT * FROM employee;')
        self.assertEqual(ProjectExecution.objects.filter(owner=self.student).count(),1)

    def test_new_daily_task_stops_previous_test_but_keeps_results(self):
        first=self.start('test',self.test)
        first.results=[{'index':0,'status':'success','statement':first.statements[0]}]
        first.status='ready';first.save(update_fields=['results','status'])
        second=self.start('daily_task',self.task)
        first.refresh_from_db()
        self.assertEqual(first.status,'cancelled')
        self.assertTrue(first.results)
        self.assertEqual(second.activity_kind,'daily_task')

    def test_only_enrolled_students_can_start(self):
        with patch('workbench.assessment_sandbox.same_origin',return_value=True):
            response=assessment_action(self.request({'action':'start'},self.other),'test',self.test.pk)
        self.assertEqual(response.status_code,403)

    def test_new_file_stops_existing_daily_task_workspace(self):
        from .project_runner import project_start
        run=self.start('daily_task',self.task)
        run.status='ready';run.save(update_fields=['status'])
        with patch('workbench.project_runner.same_origin',return_value=True),patch('workbench.project_queue.enqueue'):
            with self.captureOnCommitCallbacks(execute=True):
                response=project_start(self.request({'name':'new.sql','source':'SELECT 1 FROM dual;'}))
        self.assertEqual(response.status_code,201)
        run.refresh_from_db()
        self.assertEqual(run.status,'cancelled')

    def test_setup_cannot_be_submitted_as_an_answer(self):
        run=self.start('test',self.test)
        run.results=[{'index':0,'status':'success','statement':run.statements[0]}]
        run.save(update_fields=['results'])
        with patch('workbench.assessment_sandbox.same_origin',return_value=True):
            response=assessment_action(self.request({'action':'save_answer','runId':run.pk,'questionId':self.question.pk,'index':0}),'test',self.test.pk)
        self.assertEqual(response.status_code,400)
        self.assertFalse(TestAnswer.objects.exists())

    def test_submission_requires_actual_execution_in_active_test_schema(self):
        with self.assertRaises(ValueError):executed_test_run(self.student,self.test,['SELECT 1 FROM dual;'])
        run=self.start('test',self.test)
        run.status='ready';run.schema_expires_at=timezone.now()+timedelta(minutes=30)
        run.results=[{'index':1,'status':'success','inputMethod':'typed','statement':'SELECT * FROM employee;'}]
        run.save(update_fields=['status','schema_expires_at','results'])
        self.assertEqual(executed_test_run(self.student,self.test,['SELECT * FROM employee;']).pk,run.pk)
        with self.assertRaises(ValueError):executed_test_run(self.student,self.test,['DROP TABLE employee;'])

    def test_run_test_sql_queues_answers_in_question_order_without_repeating_setup(self):
        second = SQLTestQuestion.objects.create(test=self.test, position=2,
            prompt='Count employees', expected_sql='SELECT COUNT(*) FROM employee;')
        blank = SQLTestQuestion.objects.create(test=self.test, position=3,
            prompt='Unanswered', expected_sql='SELECT id FROM employee;')
        run = self.start('test', self.test)
        run.status = 'ready'
        run.next_index = run.setup_statement_count
        run.save(update_fields=['status', 'next_index'])
        payload = {'action': 'run', 'runId': run.pk, 'inputMethod': 'typed',
            'questionId': str(second.pk), 'questionAnswers': {
                str(second.pk): 'SELECT COUNT(*) FROM employee;',
                str(self.question.pk): 'SELECT * FROM employee;', str(blank.pk): ''}}
        with patch('workbench.assessment_sandbox.same_origin', return_value=True), patch('workbench.project_queue.enqueue') as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                response = assessment_action(self.request(payload), 'test', self.test.pk)
        self.assertEqual(response.status_code, 202, response.content)
        enqueue.assert_called_once()
        run.refresh_from_db()
        self.assertEqual(run.statements, ['CREATE TABLE employee (id NUMBER);',
            'SELECT * FROM employee;', 'SELECT COUNT(*) FROM employee;'])
        self.assertEqual(run.next_index, 1)
        self.assertEqual(run.workspace_state['statementQuestionIds'],
            {'1': str(self.question.pk), '2': str(second.pk)})
        self.assertEqual(run.workspace_state['drafts'][str(second.pk)], 'SELECT COUNT(*) FROM employee;')

    def test_run_test_sql_rejects_foreign_questions_without_queueing(self):
        run = self.start('test', self.test)
        run.status = 'ready'
        run.next_index = run.setup_statement_count
        run.save(update_fields=['status', 'next_index'])
        with patch('workbench.assessment_sandbox.same_origin', return_value=True), patch('workbench.project_queue.enqueue') as enqueue:
            response = assessment_action(self.request({'action': 'run', 'runId': run.pk,
                'inputMethod': 'typed', 'questionAnswers': {'999999': 'SELECT 1 FROM dual;'}}), 'test', self.test.pk)
        self.assertEqual(response.status_code, 400, response.content)
        enqueue.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(len(run.statements), 1)

    def test_repeat_successful_question_focuses_existing_result_without_queueing(self):
        run = self.start('test', self.test)
        sql = 'SELECT * FROM employee;'
        run.status = 'ready'
        run.statements += [sql]
        run.next_index = 2
        run.results = [{'index': 1, 'status': 'success', 'inputMethod': 'typed', 'statement': sql}]
        run.workspace_state = {'statementQuestionIds': {'1': str(self.question.pk)}}
        run.save()
        with patch('workbench.assessment_sandbox.same_origin', return_value=True), patch('workbench.project_queue.enqueue') as enqueue:
            response = assessment_action(self.request({'action': 'run', 'runId': run.pk,
                'inputMethod': 'typed', 'questionId': str(self.question.pk), 'sql': sql}), 'test', self.test.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(json.loads(response.content)['focusStatementIndex'], 1)
        enqueue.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(len(run.statements), 2)
        self.assertEqual(len(run.results), 1)

    def test_batch_skips_successful_question_and_queues_changed_sql(self):
        run = self.start('test', self.test)
        second = SQLTestQuestion.objects.create(test=self.test, position=2,
            prompt='Count employees', expected_sql='SELECT COUNT(*) FROM employee;')
        sql = 'SELECT * FROM employee;'
        run.status = 'ready'
        run.statements += [sql]
        run.next_index = 2
        run.results = [{'index': 1, 'status': 'success', 'inputMethod': 'typed', 'statement': sql}]
        run.workspace_state = {'statementQuestionIds': {'1': str(self.question.pk)}}
        run.save()
        with patch('workbench.assessment_sandbox.same_origin', return_value=True), patch('workbench.project_queue.enqueue') as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                response = assessment_action(self.request({'action': 'run', 'runId': run.pk,
                    'inputMethod': 'typed', 'questionAnswers': {str(self.question.pk): sql,
                    str(second.pk): 'SELECT COUNT(*) FROM employee;'}}), 'test', self.test.pk)
        self.assertEqual(response.status_code, 202, response.content)
        enqueue.assert_called_once()
        run.refresh_from_db()
        self.assertEqual(run.statements, ['CREATE TABLE employee (id NUMBER);', sql, 'SELECT COUNT(*) FROM employee;'])
