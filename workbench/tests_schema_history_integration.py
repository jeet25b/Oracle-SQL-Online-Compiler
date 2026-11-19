import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, RequestFactory
from .views import _execute_sql_request


class SchemaHistoryIntegrationTests(SimpleTestCase):
    def run_batch(self, sqlplus, results):
        request=RequestFactory().post('/api/execute',data=json.dumps({'sql':'SELECT 1 FROM dual;\nSELECT 2 FROM dual;\nSELECT 3 FROM dual;', 'sqlplus':sqlplus}),content_type='application/json')
        request.user=SimpleNamespace(is_authenticated=True,get_username=lambda:'student-1')
        connection=MagicMock();connection.is_healthy.return_value=True
        session={'settings':{'user':'TEST_USER','password':'mock-only','connectString':'test/service'},'sqlplus':connection,'editor':connection}
        recorder=MagicMock(warning='', unavailable=False)
        with patch('workbench.views.same_origin',return_value=True), patch('workbench.views.current_oracle_session',return_value=session), patch('workbench.views.SchemaHistoryRecorder',return_value=recorder), patch('workbench.views.execute_one',side_effect=results), patch('workbench.views._record_compiler_query'), patch('workbench.views._oracle_transaction_pending',return_value=False):
            response=_execute_sql_request(request)
        return response,recorder

    def test_sqlcl_records_successful_statements_and_skips_failed_statement(self):
        success=([{'name':'N'}],[[1]],None,[],[])
        response,recorder=self.run_batch(True,[success,ValueError('test SQL error'),success])
        self.assertEqual(response.status_code,200,response.content)
        self.assertIn('Server-Timing', response)
        self.assertIn('schemaHistoryMs', json.loads(response.content)['requestTimings'])
        self.assertEqual([c.args[0] for c in recorder.record.call_args_list],['SELECT 1 FROM dual;','SELECT 3 FROM dual;'])
        recorder.close.assert_not_called()

    def test_worksheet_does_not_record_failed_or_unexecuted_statement(self):
        response,recorder=self.run_batch(False,[([{'name':'N'}],[[1]],None,[],[]),ValueError('test SQL error')])
        self.assertEqual(response.status_code,400,response.content)
        self.assertEqual(recorder.record.call_count,1)
        self.assertEqual(recorder.record.call_args.args[0],'SELECT 1 FROM dual;')
        recorder.close.assert_not_called()
