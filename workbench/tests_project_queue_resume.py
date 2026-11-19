from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from .project_queue import enqueue, _execute
from .project_runner import skip_project_statement


class QueuedResumeTests(SimpleTestCase):
    def test_resume_actions_survive_capacity_readmission_and_are_consumed_once(self):
        actions = [
            {'skipStatement': True, 'skipIndex': 0},
            {'correction': 'SELECT 1 FROM dual;'},
            {'variables': [{'kind': 'bind', 'name': 'ID', 'value': '7'}]},
        ]
        for payload in actions:
            with self.subTest(payload=payload):
                original_state = {'batchRunIds': [1, 2], 'sandboxMode': 'shared'}
                run = SimpleNamespace(pk=1, status='paused', slot_reserved=False,
                    activity_kind='file', schema_name='SCHEMA', schema_removed_at=None,
                    workspace_state=dict(original_state), next_index=0,
                    statements=['CREATE TABLE department (id NUMBER);', 'SELECT 1 FROM dual;'],
                    results=[{'index': 0, 'status': 'error', 'error': 'ORA-00955'}], save=Mock())
                client = SimpleNamespace(next_index=0, pending_inputs=[])
                with patch('workbench.project_queue.start_scheduler'), \
                     patch('workbench.project_queue.transaction.atomic', return_value=nullcontext()), \
                     patch('workbench.project_queue.ProjectRunnerConfiguration.objects'), \
                     patch('workbench.project_queue.ProjectExecution.objects') as manager:
                    manager.select_for_update.return_value.get.return_value = run
                    enqueue(run, payload)
                self.assertEqual(run.status, 'queued')
                self.assertEqual(run.workspace_state['queuedResumePayload'], payload)
                self.assertIn('workspace_state', run.save.call_args.kwargs['update_fields'])
                run.status = 'running'

                def execute(current, action):
                    self.assertEqual(action, payload)
                    self.assertEqual(current.workspace_state, original_state)
                    skip_project_statement(current, client, action)

                with patch('workbench.project_queue.close_old_connections'), \
                     patch('workbench.project_queue.ProjectExecution.objects') as manager, \
                     patch('workbench.project_runner.execute_project_run', side_effect=execute) as worker:
                    manager.select_related.return_value.get.return_value = run
                    manager.filter.return_value.first.return_value = run
                    _execute(1, {})
                    worker.assert_called_once_with(run, payload)
                self.assertEqual(run.workspace_state, original_state)
                if payload.get('skipStatement'):
                    self.assertEqual(run.next_index, 1)
                    self.assertEqual(client.next_index, 1)
                    self.assertEqual(run.results[-1]['status'], 'skipped')
                    self.assertEqual(run.results[0]['error'], 'ORA-00955')

    def test_corrected_sql_replaces_failed_sql_before_remaining_statements(self):
        from contextlib import ExitStack
        from unittest.mock import MagicMock
        from .project_runner import execute_project_run

        old = 'CREATE TABLE department (id NUMBER);'
        corrected = 'SELECT 2 FROM dual;'
        following = 'SELECT 3 FROM dual;'
        for fails in (False, True):
            with self.subTest(corrected_statement_fails=fails), ExitStack() as stack:
                run = SimpleNamespace(pk=1, status='running', activity_kind='file',
                    next_index=0, schema_expires_at=None, sandbox_connection=SimpleNamespace(
                        connect_string='db/service', name='Sandbox'),
                    statements=[old, following], workspace_state={},
                    results=[{'index': 0, 'status': 'error', 'statement': old, 'error': 'ORA-00955'}],
                    save=Mock(), refresh_from_db=Mock())
                client = MagicMock(next_index=0, schema_username='SCHEMA', secret='test',
                                   last_statement=None, last_table=None, pending_inputs=[])
                client.lock.acquire.return_value = True
                if fails:
                    client.execute.side_effect = RuntimeError('Corrected SQL failed')
                else:
                    client.execute.return_value = ('Done', False)
                connection = MagicMock()
                connection.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                    'DB', 'SERVICE', 'PDB', 'SCHEMA', 'SCHEMA')
                for name in ('renew_schema', 'connect_info', 'close_project_session', 'remove_schema'):
                    stack.enter_context(patch('workbench.project_runner.' + name))
                stack.enter_context(patch('workbench.project_runner.project_session', return_value=client))
                stack.enter_context(patch('workbench.project_runner.open_oracle_connection', return_value=connection))
                stack.enter_context(patch('workbench.project_runner.correction_attempts_remaining', return_value=5))
                stack.enter_context(patch('workbench.project_runner.handoff_shared_sandbox', return_value=False))
                stack.enter_context(patch('workbench.project_runner._payload', return_value={}))
                manager = stack.enter_context(patch('workbench.project_runner.ProjectExecution.objects'))
                manager.filter.return_value.exists.return_value = False
                response = execute_project_run(run, {'correction': corrected})
                self.assertEqual(run.statements, [corrected, following])
                sent = [call.args[0] for call in client.execute.call_args_list]
                self.assertEqual(sent, [corrected] if fails else [corrected, following])
                self.assertNotIn(old, sent)
                self.assertEqual(response.status_code, 422 if fails else 200)
                self.assertEqual(run.results[-1]['statement'], corrected if fails else following)
                self.assertEqual(run.status, 'paused' if fails else 'completed')

    def test_skip_all_retains_errors_and_runs_remaining_valid_sql(self):
        from contextlib import ExitStack
        from unittest.mock import MagicMock
        from .project_runner import execute_project_run
        from .project_sqlplus import SQLPlusInputRequired

        old = 'CREATE TABLE department (id NUMBER);'
        corrected = 'SELECT 2 FROM dual;'
        following = 'SELECT 3 FROM dual;'
        for fails in (False, True):
            with self.subTest(corrected_statement_fails=fails), ExitStack() as stack:
                run = SimpleNamespace(pk=1, status='running', activity_kind='file',
                    next_index=0, schema_expires_at=None, sandbox_connection=SimpleNamespace(
                        connect_string='db/service', name='Sandbox'),
                    statements=[old, corrected, following], workspace_state={},
                    results=[{'index': 0, 'status': 'error', 'statement': old, 'error': 'ORA-00955'}],
                    save=Mock(), refresh_from_db=Mock())
                client = MagicMock(next_index=0, schema_username='SCHEMA', secret='test',
                                   last_statement=None, last_table=None, pending_inputs=[])
                client.lock.acquire.return_value = True
                if fails:
                    client.execute.side_effect = SQLPlusInputRequired([{'kind': 'bind', 'name': 'ID'}])
                else:
                    client.execute.side_effect = [RuntimeError('Incorrect SQL'), ('Done', False)]
                connection = MagicMock()
                connection.cursor.return_value.__enter__.return_value.fetchone.return_value = (
                    'DB', 'SERVICE', 'PDB', 'SCHEMA', 'SCHEMA')
                for name in ('renew_schema', 'connect_info', 'close_project_session', 'remove_schema'):
                    stack.enter_context(patch('workbench.project_runner.' + name))
                stack.enter_context(patch('workbench.project_runner.project_session', return_value=client))
                stack.enter_context(patch('workbench.project_runner.open_oracle_connection', return_value=connection))
                stack.enter_context(patch('workbench.project_runner.correction_attempts_remaining', return_value=5))
                stack.enter_context(patch('workbench.project_runner.handoff_shared_sandbox', return_value=False))
                stack.enter_context(patch('workbench.project_runner._payload', return_value={}))
                manager = stack.enter_context(patch('workbench.project_runner.ProjectExecution.objects'))
                manager.filter.return_value.exists.return_value = False
                response = execute_project_run(run, {'skipStatement': True, 'skipIndex': 0, 'skipIncorrectStatements': True})
                self.assertEqual(run.statements, [old, corrected, following])
                self.assertTrue(run.workspace_state['skipIncorrectStatements'])
                sent = [call.args[0] for call in client.execute.call_args_list]
                self.assertEqual(sent, [corrected] if fails else [corrected, following])
                self.assertNotIn(old, sent)
                self.assertEqual(response.status_code, 422 if fails else 200)
                self.assertEqual(sum(row['status'] == 'skipped' for row in run.results if 'status' in row), 1 if fails else 2)
                self.assertEqual(run.results[-1]['statement'], corrected if fails else following)
                self.assertEqual(run.status, 'paused' if fails else 'completed')
