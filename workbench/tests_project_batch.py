import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch
from django.test import SimpleTestCase, RequestFactory
from .project_runner import prepare_project_files, project_start, project_batch_summary


class ProjectBatchTests(SimpleTestCase):
    def files(self):
        return [{'fileName': 'first.sql', 'source': 'CREATE TABLE sample (id NUMBER);'},
                {'fileName': 'second.txt', 'source': 'SELECT 1 FROM dual;'}]

    def test_files_are_parsed_independently(self):
        prepared = prepare_project_files({'files': self.files()})
        self.assertEqual(len(prepared), 2)
        self.assertEqual(prepared[0]['statements'], ['CREATE TABLE sample (id NUMBER);'])
        self.assertEqual(prepared[1]['statements'], ['SELECT 1 FROM dual;'])
        self.assertIsNot(prepared[0]['state'], prepared[1]['state'])

    def test_legacy_single_file_still_works(self):
        self.assertEqual(len(prepare_project_files(self.files()[0])), 1)

    def test_invalid_uploads_are_rejected_before_replacing_checks(self):
        cases = [[], [self.files()[0]] * 21, ['not an object'],
                 [{'fileName': 'word.docx', 'source': 'SELECT 1 FROM dual;'}],
                 [self.files()[0], {'fileName': 'empty.sql', 'source': '-- comment'}],
                 [{'fileName': 'large.sql', 'source': 'x' * (1024 * 1024 + 1)}]]
        for files in cases:
            request = RequestFactory().post('/api/teacher/project-runs', {'files': files}, content_type='application/json')
            request.user = SimpleNamespace(is_authenticated=True, is_staff=True)
            with self.subTest(files=len(files)), patch('workbench.project_runner.same_origin', return_value=True), patch('workbench.project_runner.finish_previous_checks') as finish:
                response = project_start(request)
                self.assertEqual(response.status_code, 400)
                finish.assert_not_called()

    def test_batch_is_created_before_enqueue_and_old_checks_finish_only_once(self):
        request = RequestFactory().post('/api/teacher/project-runs', {'files': self.files()}, content_type='application/json')
        request.user = SimpleNamespace(is_authenticated=True, is_staff=True)
        callbacks, created = [], []
        def create(**kwargs):
            run = Mock(pk=len(created) + 1, **kwargs)
            created.append(run)
            return run
        with patch('workbench.project_runner.same_origin', return_value=True), patch('workbench.portal_views._active_portal_role', return_value='ADMIN'), patch('workbench.project_runner.ProjectRunnerConfiguration.objects') as config, patch('workbench.project_runner.ProjectExecution.objects') as manager, patch('workbench.project_runner.finish_previous_checks') as finish, patch('django.db.transaction.atomic', return_value=nullcontext()), patch('django.db.transaction.on_commit', side_effect=callbacks.append), patch('workbench.project_queue.enqueue') as enqueue, patch('workbench.project_runner._payload', return_value={'id': 1}):
            manager.create.side_effect = create
            response = project_start(request)
            self.assertEqual(response.status_code, 201)
            finish.assert_called_once_with(request.user)
            self.assertEqual(len(created), 2)
            self.assertEqual(len(callbacks), 2)
            enqueue.assert_not_called()
            for callback in callbacks:
                callback()
            self.assertEqual([call.args[0].pk for call in enqueue.call_args_list], [1, 2])
            for run in created:
                self.assertEqual(run.workspace_state['batchRunIds'], [1, 2])
                self.assertEqual(run.owner, request.user)
                self.assertEqual(run.student, None)
            self.assertNotEqual(created[0].source_text, created[1].source_text)

    def test_summary_is_scoped_to_owner_and_omits_deleted_reports(self):
        run = SimpleNamespace(owner_id=7, workspace_state={'batchRunIds': [1, 2]})
        visible = SimpleNamespace(pk=1, original_file_name='first.sql', status='paused', next_index=0, statements=['SELECT 1;'], workspace_state={})
        deleted = SimpleNamespace(workspace_state={'reportDeleted': True})
        with patch('workbench.project_runner.ProjectExecution.objects') as manager:
            manager.filter.return_value.order_by.return_value = [visible, deleted]
            summary = project_batch_summary(run)
            manager.filter.assert_called_once_with(pk__in=[1, 2], owner_id=7, activity_kind='file')
            self.assertEqual(summary, [{'id': 1, 'fileName': 'first.sql', 'status': 'paused', 'nextIndex': 0, 'totalStatements': 1}])

    def test_paused_batch_releases_capacity_without_closing_its_session(self):
        from .project_queue import _execute
        for state, releases in [({'batchRunIds': [1, 2]}, True), ({}, False)]:
            run = SimpleNamespace(pk=1, status='paused', activity_kind='file', schema_name='SCHEMA', schema_removed_at=None, workspace_state=state)
            with self.subTest(batch=bool(state)), patch('workbench.project_queue.close_old_connections'), patch('workbench.project_queue.ProjectExecution.objects') as manager, patch('workbench.project_runner.execute_project_run') as execute:
                manager.select_related.return_value.get.return_value = run
                manager.filter.return_value.first.return_value = run
                _execute(1, {})
                execute.assert_called_once_with(run, {})
                if releases:
                    manager.filter.return_value.update.assert_called_once_with(slot_reserved=False)
                else:
                    manager.filter.return_value.update.assert_not_called()


    def test_batch_waits_for_predecessor_and_schema_cleanup(self):
        from .project_queue import batch_predecessors_finished
        run = SimpleNamespace(pk=2, owner_id=7, workspace_state={'batchRunIds': [1, 2, 3]})
        for status, schema, removed, ready in [
            ('running', 'SCHEMA', None, False),
            ('paused', 'SCHEMA', None, False),
            ('completed', 'SCHEMA', None, False),
            ('completed', 'SCHEMA', True, True),
            ('cancelled', '', None, True),
        ]:
            with self.subTest(status=status, removed=removed), patch('workbench.project_queue.ProjectExecution.objects') as manager:
                manager.filter.return_value = [SimpleNamespace(status=status, schema_name=schema, schema_removed_at=removed)]
                self.assertEqual(batch_predecessors_finished(run), ready)
                manager.filter.assert_called_once_with(pk__in=[1], owner_id=7)

    def test_first_batch_file_and_single_upload_have_no_predecessors(self):
        from .project_queue import batch_predecessors_finished
        for state in [{}, {'batchRunIds': [1, 2]}]:
            run = SimpleNamespace(pk=1, owner_id=7, workspace_state=state)
            with patch('workbench.project_queue.ProjectExecution.objects') as manager:
                manager.filter.return_value = []
                self.assertTrue(batch_predecessors_finished(run))


    def test_queue_blocks_next_file_until_schema_ends_but_serves_other_batches(self):
        from .project_queue import reserve_next
        for status, removed, chosen in [('paused', None, 3), ('running', None, 3), ('completed', None, 3), ('completed', True, 2)]:
            first = SimpleNamespace(status=status, schema_name='SCHEMA', schema_removed_at=removed)
            second = SimpleNamespace(pk=2, owner_id=7, workspace_state={'batchRunIds': [1, 2]}, save=Mock())
            unrelated = SimpleNamespace(pk=3, owner_id=8, workspace_state={}, save=Mock())
            active = Mock()
            active.count.return_value = 0
            active.filter.return_value.count.return_value = 0
            candidates = Mock()
            candidates.order_by.return_value = [second, unrelated]
            def query(**kwargs):
                if 'slot_reserved' in kwargs and 'status' not in kwargs:
                    return active
                if kwargs.get('status') == 'queued':
                    return candidates
                return [first]
            with self.subTest(status=status, removed=removed), patch('django.db.transaction.atomic', return_value=nullcontext()), patch('workbench.project_queue.ProjectRunnerConfiguration.objects') as config, patch('workbench.project_queue.ProjectExecution.objects') as manager:
                config.select_for_update.return_value.get.return_value = SimpleNamespace(teacher_active_checks=1, student_active_checks=1)
                manager.filter.side_effect = query
                self.assertEqual(reserve_next(), chosen)
                if chosen == 3:
                    second.save.assert_not_called()
                else:
                    second.save.assert_called_once()


    def test_invalid_sandbox_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'sandbox'):
            prepare_project_files({'files': self.files(), 'sandboxMode': 'unsafe'})

    def test_shared_sandbox_transfers_lease_to_next_file(self):
        from .project_schemas import handoff_shared_sandbox
        state = {'sandboxMode': 'shared', 'batchRunIds': [1, 2], 'schemaBrokerRunId': 1}
        run = SimpleNamespace(pk=1, owner_id=7, workspace_state=state, schema_name='PCHK_'+'A'*24,
                              schema_password_encrypted='encrypted', schema_expires_at='expiry', schema_removed_at=None, save=Mock())
        following = SimpleNamespace(pk=2, status='queued', save=Mock())
        with patch('django.db.transaction.atomic', return_value=nullcontext()), patch('workbench.project_schemas.ProjectExecution.objects') as manager, patch('workbench.project_sqlplus.handoff_project_session') as transfer:
            manager.select_for_update.return_value.filter.return_value = [following]
            self.assertTrue(handoff_shared_sandbox(run))
            self.assertEqual(following.schema_name, 'PCHK_'+'A'*24)
            self.assertEqual(following.schema_password_encrypted, 'encrypted')
            self.assertEqual(following.schema_expires_at, 'expiry')
            self.assertIsNone(following.schema_removed_at)
            self.assertEqual(run.schema_name, '')
            self.assertEqual(run.workspace_state['schemaTransferredTo'], 2)
            transfer.assert_called_once_with(1, 2)
            manager.select_for_update.return_value.filter.assert_called_once_with(pk__in=[2], owner_id=7, activity_kind='file')

    def test_last_shared_file_and_separate_files_use_normal_cleanup(self):
        from .project_schemas import handoff_shared_sandbox
        for state in [{}, {'sandboxMode': 'separate', 'batchRunIds': [1, 2]}, {'sandboxMode': 'shared', 'batchRunIds': [1, 2]}]:
            run = SimpleNamespace(pk=2, workspace_state=state)
            with patch('workbench.project_schemas.ProjectExecution.objects') as manager:
                self.assertFalse(handoff_shared_sandbox(run))
                manager.select_for_update.assert_not_called()

    def test_session_transfer_preserves_bind_values_and_resets_file_cursor(self):
        from . import project_sqlplus
        session = SimpleNamespace(next_index=4, binds={'N': 42}, substitution_inputs={'NAME': 'Alice'})
        with patch.dict(project_sqlplus._sessions, {1: session}, clear=True):
            project_sqlplus.handoff_project_session(1, 2)
            self.assertNotIn(1, project_sqlplus._sessions)
            self.assertIs(project_sqlplus._sessions[2], session)
            self.assertEqual(session.next_index, 0)
            self.assertEqual(session.binds, {'N': 42})
            self.assertEqual(session.substitution_inputs, {'NAME': 'Alice'})

    def test_shared_schema_cleanup_uses_original_broker_identity(self):
        from unittest.mock import MagicMock
        from .project_schemas import remove_schema
        run = SimpleNamespace(pk=2, schema_name='PCHK_'+'A'*24, schema_removed_at=None, workspace_state={'schemaBrokerRunId': 1})
        connection = MagicMock()
        with patch('workbench.project_schemas.broker_connection', return_value=connection), patch('workbench.project_schemas.ProjectExecution.objects'):
            self.assertTrue(remove_schema(run))
            connection.cursor.return_value.__enter__.return_value.callproc.assert_called_once_with('PCHK_BROKER.SCHEMAS.REMOVE_SCHEMA', [1, 'PCHK_'+'A'*24])

    def test_shared_queue_waits_until_prior_worker_releases_session(self):
        from .project_queue import batch_predecessors_finished
        run = SimpleNamespace(pk=2, owner_id=7, workspace_state={'sandboxMode': 'shared', 'batchRunIds': [1, 2]})
        for reserved in [True, False]:
            prior = SimpleNamespace(status='completed', schema_name='', schema_removed_at=True, slot_reserved=reserved)
            with patch('workbench.project_queue.ProjectExecution.objects') as manager:
                manager.filter.return_value = [prior]
                self.assertEqual(batch_predecessors_finished(run), not reserved)


    def test_skip_retains_error_and_advances_without_executing_failed_sql(self):
        from .project_runner import skip_project_statement
        error = {'index': 0, 'status': 'error', 'error': 'ORA-00942'}
        run = SimpleNamespace(activity_kind='file', next_index=0, statements=['BAD SQL;', 'SELECT 1 FROM dual;'], results=[error], save=Mock())
        client = SimpleNamespace(next_index=0, pending_inputs=[{'name': 'ID'}])
        skip_project_statement(run, client, {'skipStatement': True, 'skipIndex': 0})
        self.assertIs(run.results[0], error)
        self.assertEqual(run.results[1]['status'], 'skipped')
        self.assertEqual(run.results[1]['statement'], 'BAD SQL;')
        self.assertEqual(run.next_index, 1)
        self.assertEqual(client.next_index, 1)
        self.assertEqual(client.pending_inputs, [])

    def test_skip_rejects_stale_requests_assessments_and_successes(self):
        from .project_runner import skip_project_statement
        for activity, status, index in [('test', 'error', 0), ('file', 'success', 0), ('file', 'error', 1)]:
            run = SimpleNamespace(activity_kind=activity, next_index=0, statements=['SELECT 1;'], results=[{'index': 0, 'status': status}], save=Mock())
            with self.subTest(activity=activity, status=status, index=index), self.assertRaises(ValueError):
                skip_project_statement(run, SimpleNamespace(), {'skipStatement': True, 'skipIndex': index})
            self.assertEqual(run.next_index, 0)
            run.save.assert_not_called()
