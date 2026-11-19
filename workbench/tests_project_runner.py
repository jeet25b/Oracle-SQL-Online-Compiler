import shutil
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, patch

from django.test import SimpleTestCase, RequestFactory

from .project_runner import project_resume, execute_project_run, strip_project_citations
from .project_sqlplus import CLIENT_COMMAND, SQLPlusError, SQLPlusInputRequired, SQLPlusSession, wire_statement, validate_project_command, validate_sandbox
from .sql_lexer import split_statements


class ProjectRunnerStatementTests(SimpleTestCase):
    def test_trailing_pasted_citations_do_not_become_commands(self):
        source = "-- lab\nCREATE TABLE employee (id NUMBER);[cite: 12]\nSELECT '[cite: 13]' AS note FROM dual;[cite: 13, 14]\n"
        cleaned = strip_project_citations(source)
        self.assertIn("'[cite: 13]'", cleaned)
        self.assertNotIn(';[cite:', cleaned)
        statements = split_statements(cleaned, sqlplus=True, client_command=CLIENT_COMMAND)
        self.assertEqual(len(statements), 2)
        for statement in statements:
            validate_project_command(statement)

    def test_roman_section_labels_are_not_executable_commands(self):
        from .project_runner import project_file_content
        for newline in ('\n', '\r\n', '\r\r\n'):
            with self.subTest(newline=repr(newline)):
                positions = []
                statements, ignored = project_file_content(newline.join([
                    'I.', 'CREATE TABLE demo (id NUMBER);',
                    'II.', "INSERT INTO demo VALUES (1);", 'V.', 'L.'
                ]), positions)
                self.assertEqual(statements, ['CREATE TABLE demo (id NUMBER);', 'INSERT INTO demo VALUES (1);'])
                self.assertEqual(ignored, ['I.', 'II.', 'V.', 'L.'])
                self.assertEqual([entry['beforeStatement'] for entry in positions], [0, 1, 2, 2])

    def test_section_label_text_inside_sql_remains_unchanged(self):
        from .project_runner import project_file_content
        sql = "SELECT 'I.' AS label FROM dual;"
        statements, ignored = project_file_content(sql)
        self.assertEqual(statements, [sql])
        self.assertEqual(ignored, [])
        statements, ignored = project_file_content('LIST')
        self.assertEqual(statements, ['LIST'])
        self.assertEqual(ignored, [])

    def test_three_corrections_per_statement_excluding_initial_failure(self):
        from .project_runner import correction_attempts_remaining
        run = SimpleNamespace(next_index=0, results=[{'index': 0, 'status': 'error'}])
        self.assertEqual(correction_attempts_remaining(run), 3)
        for remaining in (2, 1, 0):
            run.results.append({'type': 'correction_attempt', 'index': 0})
            self.assertEqual(correction_attempts_remaining(run), remaining)
        run.next_index = 1
        self.assertEqual(correction_attempts_remaining(run), 3)

    def test_admin_policy_matches_compiler(self):
        from .views import blocked_admin_command
        for statement in ['GRANT CONNECT TO someone', 'REVOKE RESOURCE FROM someone',
                          'SET ROLE ALL', 'CREATE USER someone IDENTIFIED BY secret',
                          '-- note\nALTER SYSTEM SET processes=100', 'DROP USER someone',
                          "BEGIN EXECUTE IMMEDIATE 'ALTER USER someone ACCOUNT UNLOCK'; END;"]:
            with self.subTest(statement=statement):
                blocked = blocked_admin_command(statement)
                self.assertIsNotNone(blocked)
                with self.assertRaisesRegex(SQLPlusError, blocked + ' is disabled'):
                    validate_project_command(statement)
        validate_project_command('-- note\nCREATE TABLE employee (id NUMBER);')

    def test_privileged_logins_rejected_before_driver_connect(self):
        for username in ['SYS', 'SYSTEM', 'SYS AS SYSDBA', '"SYS"']:
            with self.subTest(username=username), patch('workbench.views.open_oracle_connection') as connect:
                with self.assertRaises(ValueError):
                    validate_sandbox(username, 'secret', 'db/service')
                connect.assert_not_called()

    def test_effective_privileges_checked_and_connection_closed(self):
        connection = Mock()
        with patch('workbench.views.open_oracle_connection', return_value=connection), patch('workbench.views.connect_info', side_effect=ValueError('elevated system privileges')) as check:
            with self.assertRaisesRegex(SQLPlusError, 'elevated system privileges'):
                validate_sandbox('PROJECT_USER', 'secret', 'db/service')
        check.assert_called_once_with(connection, 'db/service', 'PROJECT_USER')
        connection.close.assert_called_once()

    def test_client_commands_split_without_semicolons(self):
        source = "SET SERVEROUTPUT ON\nCREATE TABLE employee (id NUMBER);\nDESC EMPLOYEE\nVARIABLE n NUMBER\nEXEC :n := 42\nPRINT n\nSELECT * FROM employee;\n/"
        parts = split_statements(source, sqlplus=True, client_command=CLIENT_COMMAND)
        self.assertEqual(len(parts), 8)
        self.assertEqual(parts[-1], '/')

    def test_multiline_sql_and_plsql_are_not_split_at_client_keywords(self):
        source = 'UPDATE employee\nSET id=2;\nBEGIN\n NULL;\nEND;\n/\nSHOW USER'
        parts = split_statements(source, sqlplus=True, client_command=CLIENT_COMMAND)
        self.assertEqual(len(parts), 3)
        self.assertIn('SET id=2;', parts[0])
        self.assertEqual(wire_statement(parts[1]), 'BEGIN\n NULL;\nEND;\n/\n')

    def test_sql_terminators_do_not_repeat_statements(self):
        self.assertEqual(wire_statement('SELECT 1 FROM dual; -- note'), 'SELECT 1 FROM dual; -- note\n')
        self.assertEqual(wire_statement('SELECT 1 FROM dual -- note'), 'SELECT 1 FROM dual -- note\n;\n')
        self.assertEqual(wire_statement('EXEC p()'), 'EXEC p()\n')

    def test_connection_and_protocol_changes_are_rejected_before_execution(self):
        session = SQLPlusSession.__new__(SQLPlusSession)
        for text in ['CONNECT / AS SYSDBA', 'SELECT 1\n#CONNECT / AS SYSDBA', 'SET CMDSEP +', '&command', 'ACCEPT name', 'WHENEVER SQLERROR CONTINUE']:
            with self.subTest(text=text), self.assertRaises(SQLPlusError):
                session.execute(text)

    def run_request(self, execute, pending_inputs=None, last_statement=None):
        run = Mock(pk=123, next_index=0, statements=['PROMPT ready', 'SELECT 1 FROM dual;'], results=[], status='pending')
        run.workspace_state = {}
        run.name = 'Test project'
        run.original_file_name = 'test.sql'
        run.activity_kind = 'file'
        run.setup_statement_count = 0
        run.schema_name = ''
        run.schema_expires_at = None
        run.sandbox_connection.name = 'Shared sandbox'
        run.sandbox_connection.username = 'PROJECT_USER'
        client = Mock(next_index=0)
        client.last_statement = last_statement
        client.pending_inputs = pending_inputs or []
        client.lock.acquire.return_value = True
        client.execute.side_effect = execute
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = ('DB', 'SERVICE', 'PDB', 'USER', 'SCHEMA')
        request = RequestFactory().post('/api/teacher/project-runs/123/resume', '{}', content_type='application/json')
        request.user = SimpleNamespace(is_authenticated=True, is_staff=True)
        with patch('workbench.project_runner.renew_schema'), patch('workbench.project_runner.remove_schema'), patch('workbench.project_runner.same_origin', return_value=True), patch('workbench.project_runner.connect_info'), patch('workbench.project_runner.ProjectExecution.objects') as manager, patch('workbench.project_runner.project_session', return_value=client), patch('workbench.project_runner.close_project_session') as close, patch('workbench.project_runner.open_oracle_connection', return_value=connection):
            manager.select_related.return_value.get.return_value = run
            manager.filter.return_value.exists.return_value = False
            response = execute_project_run(run, {})
        return response, run, client, close

    def test_error_pauses_before_following_statement(self):
        response, run, client, close = self.run_request([SQLPlusError('SP2-0734: unknown command')])
        self.assertEqual(response.status_code, 422)
        self.assertEqual(run.next_index, 0)
        self.assertEqual(run.status, 'paused')
        self.assertEqual(client.execute.call_count, 1)
        close.assert_not_called()
        client.lock.release.assert_called_once()

    def test_session_loss_does_not_restore_obsolete_input_requests(self):
        from .project_runner import _payload
        run = SimpleNamespace(pk=1, name='File', original_file_name='file.sql', status='paused', next_index=0,
            workspace_state={}, statements=['SELECT &id FROM dual;'],
            results=[{'index': 0, 'status': 'input', 'inputs': [{'kind': 'substitution', 'name': 'ID'}]},
                     {'index': 0, 'status': 'error', 'error': 'Session lost', 'inputs': []}],
            setup_statement_count=0, activity_kind='file', schema_name='', schema_removed_at=None)
        result = _payload(run)['results'][-1]
        self.assertEqual(result['inputs'], [])
        self.assertEqual(result['error'], 'Session lost')

    def test_failed_variable_statement_offers_inputs_again(self):
        for kinds in [('substitution', 'substitution'), ('bind', 'bind'), ('substitution', 'bind')]:
            with self.subTest(kinds=kinds):
                inputs = [{'kind': kinds[0], 'name': 'EMP_ID'},
                          {'kind': kinds[1], 'name': 'EMP_NAME'}]
                response, run, client, close = self.run_request(
                    [SQLPlusError('ORA-12899: value too large')], pending_inputs=inputs)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(run.results[-1]['inputs'], inputs)
                self.assertEqual(run.next_index, 0)
                self.assertEqual(run.status, 'paused')
                self.assertIn('ORA-12899', run.results[-1]['error'])
                close.assert_not_called()

    def test_native_output_is_saved_and_session_closed_after_success(self):
        response, run, client, close = self.run_request([('ready', False), ('1', False)])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run.next_index, 2)
        self.assertEqual(run.results[1]['output'], 'ready')
        self.assertEqual(run.status, 'completed')
        close.assert_called_once_with(123)

    def test_success_displays_substitutions_and_preserves_bind_placeholders(self):
        original = "INSERT INTO employee VALUES ('&emp_name', :salary);"
        expanded = "INSERT INTO employee VALUES ('Alice', :salary);"
        session = SQLPlusSession.__new__(SQLPlusSession)
        session._missing_binds = Mock(return_value=[])
        session._expand = Mock(return_value=(expanded, '&'))
        session._exchange = Mock(return_value='1 row created.')
        self.assertEqual(session.execute(original), ('1 row created.', False))
        self.assertEqual(session.last_statement, expanded)
        self.assertIn(':salary', session.last_statement)
        response, run, client, close = self.run_request(
            [('1 row created.', True)], last_statement=session.last_statement)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run.results[-1]['statement'], expanded)

    def test_connection_enables_serveroutput_for_plsql(self):
        session = SQLPlusSession.__new__(SQLPlusSession)
        session._exchange = Mock(return_value='Connected.')
        with patch('workbench.project_sqlplus.validate_sandbox'):
            session.connect('PROJECT_USER', 'secret', 'db/service')
        source = session._exchange.call_args.args[0]
        self.assertIn('set serveroutput on size unlimited format wrapped\n', source)
        self.assertLess(source.index('connect '), source.index('set serveroutput on'))

    def test_exit_stops_remaining_commands(self):
        response, run, client, close = self.run_request([('exit', True)])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(client.execute.call_count, 1)
        self.assertEqual(run.next_index, 1)


class NativeSQLPlusTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not shutil.which('sqlplus'):
            import unittest
            raise unittest.SkipTest('SQL*Plus is not installed')

    def setUp(self):
        self.session = SQLPlusSession()
        self.addCleanup(self.session.close)

    def test_variables_persist_across_commands(self):
        self.session.execute('DEFINE portal_value = hello')
        self.assertEqual(self.session.execute('PROMPT &portal_value'), ('hello', False))
        self.session.execute('SET HEADING OFF')
        output, _ = self.session.execute('SHOW HEADING')
        self.assertIn('OFF', output.upper())

    def test_substitution_cannot_bypass_admin_policy(self):
        self.session.execute('DEFINE target = SYSTEM')
        with self.assertRaisesRegex(SQLPlusError, 'ALTER SYSTEM is disabled'):
            self.session.execute('ALTER &target SET processes=100;')
        self.session.execute('SET DEFINE ^')
        with self.assertRaisesRegex(SQLPlusError, 'ALTER SYSTEM is disabled'):
            self.session.execute('ALTER ^target SET processes=100;')
        self.session.execute('SET MARKUP HTML ON')
        with self.assertRaisesRegex(SQLPlusError, 'ALTER SYSTEM is disabled'):
            self.session.execute('ALTER ^target SET processes=100;')

    def test_buffer_edits_cannot_bypass_admin_policy(self):
        with self.assertRaises(SQLPlusError):
            self.session.execute('SELECT 1 FROM dual;')  # /nolog, but buffer is retained
        self.session.execute('CHANGE /SELECT 1 FROM dual/ALTER SYSTEM SET processes=100/')
        for command in ['/', 'RUN']:
            with self.subTest(command=command), self.assertRaisesRegex(SQLPlusError, 'ALTER SYSTEM is disabled'):
                self.session.execute(command)

    def test_undefined_substitution_fails_without_prompting(self):
        with self.assertRaises(SQLPlusError):
            self.session.execute('PROMPT &portal_undefined_value')
        self.assertEqual(self.session.execute('PROMPT recovered'), ('recovered', False))

    def test_missing_substitutions_can_be_supplied_together(self):
        with self.assertRaises(SQLPlusInputRequired) as raised:
            self.session.execute('PROMPT &emp_id &emp_name')
        self.assertEqual({item['name'] for item in raised.exception.requests}, {'EMP_ID', 'EMP_NAME'})
        self.session.provide_inputs([{'kind': 'substitution', 'name': 'EMP_ID', 'value': 'E01'},
                                    {'kind': 'substitution', 'name': 'EMP_NAME', 'value': 'Alice'}])
        self.assertEqual(self.session.execute('PROMPT &emp_id &emp_name'), ('E01 Alice', False))
        self.session.substitution_inputs['EMP_NAME'] = 'R&D'
        self.assertEqual(self.session.execute('PROMPT &emp_name'), ('R&D', False))

    def test_supplied_substitution_keeps_admin_check(self):
        with self.assertRaises(SQLPlusInputRequired):
            self.session.execute('ALTER &target SET processes=100;')
        self.session.provide_inputs([{'kind': 'substitution', 'name': 'TARGET', 'value': 'SYSTEM'}])
        with self.assertRaisesRegex(SQLPlusError, 'ALTER SYSTEM is disabled'):
            self.session.execute('ALTER &target SET processes=100;')

    def test_undeclared_binds_request_values_and_types(self):
        with self.assertRaises(SQLPlusInputRequired) as raised:
            self.session.execute('SELECT :employee_id, :salary FROM dual;')
        self.assertEqual(raised.exception.requests, [{'kind': 'bind', 'name': 'EMPLOYEE_ID'}, {'kind': 'bind', 'name': 'SALARY'}])

    def test_semicolon_on_bind_declaration_is_removed(self):
        self.session.execute('VARIABLE employee_id NUMBER;')
        self.assertIn('employee_id', self.session._exchange('VARIABLE\n'))

    def test_variable_values_cannot_add_native_commands(self):
        self.session.pending_inputs = [{'kind': 'substitution', 'name': 'NAME'}]
        with self.assertRaises(SQLPlusError):
            self.session.provide_inputs([{'kind': 'substitution', 'name': 'NAME', 'value': 'Alice\nCONNECT / AS SYSDBA'}])

    def test_native_error_does_not_destroy_session(self):
        with self.assertRaises(SQLPlusError):
            self.session.execute('UNKNOWN_PORTAL_COMMAND')
        self.assertEqual(self.session.execute('PROMPT recovered'), ('recovered', False))

    def test_restricted_mode_blocks_host_and_server_files(self):
        for text in ['HOST echo forbidden', 'SPOOL forbidden.txt', '@missing.sql', 'GET missing.sql']:
            with self.subTest(text=text), self.assertRaises(SQLPlusError):
                self.session.execute(text)

    def test_exit_ends_native_process(self):
        output, exited = self.session.execute('EXIT')
        self.assertTrue(exited)
