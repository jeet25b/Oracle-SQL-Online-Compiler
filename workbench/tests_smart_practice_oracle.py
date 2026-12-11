import json
from pathlib import Path
from unittest.mock import patch,MagicMock
from django.conf import settings
from django.test import SimpleTestCase
from .tests_smart_practice import SmartPracticeTests
from .smart_practice import QuestionForm,validate_tests
from .smart_practice_oracle import checked_sql,input_binds,expected_rows,rows_match,_execute_case,check_oracle
from .models import ProjectExecution,ProjectRunnerConfiguration,OracleConnectionProfile

class OraclePolicyTests(SimpleTestCase):
    def test_sql_and_block_boundaries(self):
        self.assertEqual(checked_sql('SELECT 1 FROM dual;','SQL'),['SELECT 1 FROM dual'])
        self.assertEqual(len(checked_sql('BEGIN DBMS_OUTPUT.PUT_LINE(1); END;'+chr(10)+'/','PLSQL')),1)
        for code,language in [('SELECT 1 FROM dual; SELECT 2 FROM dual;','SQL'),('DELETE FROM x','SQL'),('HOST dir','PLSQL')]:
            with self.assertRaises(ValueError):checked_sql(code,language)
    def test_external_admin_dynamic_and_cross_schema_operations_rejected(self):
        for code in ["BEGIN EXECUTE IMMEDIATE 'DROP USER x'; END;",'BEGIN UTL_HTTP.REQUEST(1); END;','BEGIN "UTL_HTTP".REQUEST(1); END;','BEGIN DBMS_LOCK.SLEEP(1); END;','BEGIN DBMS_OUTPUT.GET_LINE(1,2); END;','BEGIN COMMIT; END;','BEGIN apex_web_service.make_rest_request(1); END;']:
            with self.assertRaises(ValueError,msg=code):checked_sql(code,'PLSQL')
        for code in ['SELECT * FROM SYS.ALL_USERS','SELECT * FROM hr.students','SELECT * FROM a, hr.students','SELECT * FROM students@remote','SELECT * FROM user_tables','SELECT XMLTYPE(1) FROM dual']:
            with self.assertRaises(ValueError,msg=code):checked_sql(code,'SQL')
        self.assertEqual(len(checked_sql("SELECT 'DROP USER x' FROM dual",'SQL')),1)
        self.assertEqual(len(checked_sql('SELECT s.name FROM students s','SQL')),1)
    def test_teacher_setup_restrictions(self):
        self.assertEqual(len(checked_sql('CREATE TABLE a(n NUMBER); INSERT INTO a VALUES(1);','SQL',setup=True)),2)
        for code in ['DROP TABLE students;','BEGIN NULL; END;','CREATE USER x;','INSERT INTO students VALUES(:n);']:
            with self.assertRaises(ValueError):checked_sql(code,'SQL',setup=True)
    def test_bind_input_and_expected_rows(self):
        self.assertEqual(input_binds('{"n":3}'),{'n':3})
        for value in ['[]','{"n":{}}','{"n":NaN}','{"a":1,"A":2}']:
            with self.assertRaises(ValueError):input_binds(value)
        for value in ['15','{}','[[1],[1,2]]','[[NaN]]']:
            with self.assertRaises(ValueError):expected_rows(value)
        self.assertEqual(expected_rows('[["Asha",85], [null,0]]'),[['Asha',85],[None,0]])
    def test_row_comparison_preserves_duplicates_and_types(self):
        self.assertTrue(rows_match([[1],[2]],[[2],[1]],'rows'))
        self.assertFalse(rows_match([[1],[2]],[[2],[1]],'exact'))
        self.assertFalse(rows_match([[1],[1]],[[1]],'rows'))
        self.assertFalse(rows_match([['1']],[[1]],'rows'))
        self.assertTrue(rows_match([[1]],[[1.0]],'rows'))
    def test_query_row_limit(self):
        conn=MagicMock();cursor=conn.cursor.return_value.__enter__.return_value;cursor.description=[('N',)];cursor.fetchmany.return_value=[(1,)]*201
        with self.assertRaises(ValueError):_execute_case(conn,'SELECT n FROM a','SQL',{})
    def test_dbms_output_is_bounded(self):
        conn=MagicMock();cursor=conn.cursor.return_value.__enter__.return_value;line=MagicMock();status=MagicMock();cursor.var.side_effect=[line,status];line.getvalue.side_effect=['first','second'];status.getvalue.side_effect=[0,0,1]
        value,rows=_execute_case(conn,'BEGIN NULL; END;','PLSQL',{});self.assertEqual(value,'first'+chr(10)+'second'+chr(10));self.assertIsNone(rows)

class OraclePracticeTests(SmartPracticeTests):
    def samples(self):
        return json.loads((Path(settings.BASE_DIR)/'tests/fixtures/smart-practice-languages.json').read_text(encoding='utf-8'))
    def test_new_language_forms_and_templates(self):
        for language in ('CPP','SQL','PLSQL'):
            sample=self.samples()[language];data=self.form_data(**sample,language=language)
            form=QuestionForm(data,user=self.teacher)
            self.assertTrue(form.is_valid(),(language,form.errors))
            self.login(self.teacher);response=self.client.post('/portal/smart-practice/',data,secure=True,HTTP_ORIGIN='https://testserver');self.assertEqual(response.status_code,302)
    def test_sql_case_contract_and_comparison(self):
        for values in [dict(tests_json='[{"input":"bad","expected":"[]"}]',comparison='rows'),dict(tests_json='[{"input":"{}","expected":"15"}]',comparison='rows'),dict(tests_json='[{"input":"{}","expected":"[]"}]',comparison='tokens')]:
            self.assertFalse(QuestionForm(self.form_data(language='SQL',**values),user=self.teacher).is_valid())
        self.assertFalse(QuestionForm(self.form_data(setup_sql='CREATE TABLE x(n NUMBER);'),user=self.teacher).is_valid())
    def test_setup_is_readonly_and_not_accepted_from_student(self):
        self.question.language='SQL';self.question.setup_sql='CREATE TABLE sample(n NUMBER);';self.question.prefix_code='SELECT n FROM sample';self.question.starter_code='';self.question.suffix_code='';self.question.tests=[{'name':'Example','input':'{}','expected':'[]','hidden':False}];self.question.save()
        response=self.client.get(f'/portal/smart-practice/{self.question.pk}/');self.assertContains(response,'id="spSetup"');self.assertContains(response,'CREATE TABLE sample')
        self.assertEqual(self.post(setup_sql='DROP TABLE sample').status_code,400)
        self.assertEqual(self.post('check',editable_code='; DROP TABLE sample').status_code,400)
    @patch('workbench.smart_practice.checker_ready',return_value=True)
    @patch('workbench.smart_practice.check_oracle')
    def test_oracle_dispatch_uses_teacher_setup(self,checker,ready):
        self.question.language='SQL';self.question.prefix_code='SELECT';self.question.suffix_code='FROM dual';self.question.setup_sql='';self.question.tests=[{'name':'Example','input':'{}','expected':'[[1]]','hidden':False}];self.question.save()
        checker.return_value={'passed':1,'total':1,'tests':[],'verified':True}
        response=self.post('check',editable_code='1');self.assertEqual(response.status_code,200)
        args=checker.call_args.args;self.assertEqual(args[0].pk,self.question.pk);self.assertEqual(args[1],'SELECT'+chr(10)+'1'+chr(10)+'FROM dual');self.assertEqual(args[3],self.student)
    @patch('workbench.smart_practice_oracle.remove_schema',return_value=True)
    @patch('workbench.smart_practice_oracle.file_credentials',return_value=('PCHK_'+'A'*24,'temporary-password','sandbox'))
    @patch('workbench.smart_practice_oracle.open_oracle_connection')
    @patch('workbench.smart_practice_oracle.connect_info')
    @patch('workbench.smart_practice_oracle._execute_case',return_value=('[[1]]',[[1]]))
    def test_fresh_case_leases_and_cleanup(self,execute,info,connect,credentials,cleanup):
        profile=OracleConnectionProfile.objects.create(owner=self.teacher,name='Practice sandbox',username='sandbox',connect_string='sandbox')
        ProjectRunnerConfiguration.objects.create(pk=1,sandbox_connection=profile)
        self.question.language='SQL';self.question.setup_sql='CREATE TABLE a(n NUMBER);'
        tests=[{'name':'A','input':'{}','expected':'[[1]]','hidden':False},{'name':'B','input':'{}','expected':'[[1]]','hidden':True}]
        result=check_oracle(self.question,'SELECT n FROM a',tests,self.student)
        self.assertEqual(result['passed'],2);self.assertEqual(credentials.call_count,2);self.assertEqual(cleanup.call_count,2)
        self.assertEqual(ProjectExecution.objects.filter(activity_kind='practice',status='completed').count(),2)
        self.assertEqual(connect.return_value.close.call_count,2)
    @patch('workbench.smart_practice_oracle.remove_schema',return_value=True)
    @patch('workbench.smart_practice_oracle.file_credentials',side_effect=RuntimeError('Provision failed'))
    def test_cleanup_after_provisioning_failure(self,credentials,cleanup):
        profile=OracleConnectionProfile.objects.create(owner=self.teacher,name='Practice sandbox',username='sandbox',connect_string='sandbox')
        ProjectRunnerConfiguration.objects.create(pk=1,sandbox_connection=profile);self.question.language='SQL'
        with self.assertRaises(RuntimeError):check_oracle(self.question,'SELECT 1 FROM dual',[{'name':'A','input':'{}','expected':'[[1]]','hidden':False}],self.student)
        self.assertEqual(cleanup.call_count,1)

    @patch('workbench.smart_practice.checker_ready',return_value=True)
    def test_new_language_readonly_views(self,ready):
        import os
        directory=os.environ.get('SMART_PRACTICE_PREVIEW')
        for language in ('CPP','SQL','PLSQL'):
            sample=self.samples()[language]
            for name in ('title','topic','instructions','previous_concepts','setup_sql','prefix_code','starter_code','suffix_code','comparison'):setattr(self.question,name,sample[name])
            self.question.language=language;self.question.tests=json.loads(sample['tests_json']);self.question.hints=sample['hints_text'].splitlines();self.question.revision+=1;self.question.save()
            response=self.client.get(f'/portal/smart-practice/{self.question.pk}/');self.assertEqual(response.status_code,200)
            self.assertContains(response,'id="spPrefix"');self.assertContains(response,'id="spSuffix"')
            if language in {'SQL','PLSQL'}:self.assertContains(response,'id="spSetup"');self.assertContains(response,'prepared automatically for every check')
            if directory:Path(directory,language+'.html').write_bytes(response.content)
        self.login(self.teacher)
        response=self.client.get('/portal/smart-practice/')
        for language in ('CPP','SQL','PLSQL'):self.assertContains(response,'data-sp-template="'+language+'"')
        if directory:Path(directory,'teacher-languages.html').write_bytes(response.content)
