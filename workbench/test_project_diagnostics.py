import unittest
from unittest.mock import Mock
from .project_diagnostics import missing_parent_diagnostic, insert_rows
from .project_sqlplus import SQLPlusSession

ERROR = 'INSERT ALL\n*\nERROR at line 1:\nORA-02291: integrity constraint (LAB.FK_EMP_DEPT) violated - parent key not found'
SQL = """INSERT ALL
  INTO EMPLOYEE (EMP_ID, DEPT_ID, NAME) VALUES ('E1', 'D001', 'A, B')
  INTO EMPLOYEE (EMP_ID, DEPT_ID, NAME) VALUES ('E2', 'D004', 'O''Brien')
SELECT 1 FROM dual"""
META = [['EMPLOYEE', 'DEPT_ID', 'LAB', 'DEPARTMENT', 'DEPT_ID']]


class ParentKeyDiagnosticTests(unittest.TestCase):
    def test_missing_second_row_marks_department_value_and_retains_oracle(self):
        query = Mock(side_effect=[META, [[1]], [[0]]])
        result = missing_parent_diagnostic(SQL, ERROR, query)
        self.assertIn("DEPT_ID = 'D004'", result)
        lines = result.splitlines()
        self.assertEqual(lines[2].index('*'), lines[1].index("'D004'"))
        self.assertIn('(line 3)', result)
        self.assertTrue(result.endswith(ERROR))
        self.assertTrue(all(call.args[0].startswith('SELECT ') for call in query.call_args_list))
        self.assertIn('"LAB"."DEPARTMENT"', query.call_args_list[-1].args[0])

    def test_existing_parent_and_unavailable_metadata_do_not_invent_position(self):
        for replies in ([META, [[1]], [[1]]], [[]]):
            self.assertEqual(missing_parent_diagnostic(SQL, ERROR, Mock(side_effect=replies)), ERROR)
        self.assertEqual(missing_parent_diagnostic(SQL, ERROR, Mock(side_effect=RuntimeError('offline'))), ERROR)

    def test_composite_key_is_checked_as_a_pair(self):
        sql = "INSERT INTO CHILD (A, B) VALUES (7, 'X')"
        query = Mock(side_effect=[[
            ['CHILD', 'A', 'LAB', 'PARENT', 'PA'],
            ['CHILD', 'B', 'LAB', 'PARENT', 'PB'],
        ], [[0]]])
        result = missing_parent_diagnostic(sql, ERROR, query)
        self.assertIn('A, B = 7,', result)
        self.assertIn('"PA"=7 AND "PB"=\'X\'', query.call_args_list[1].args[0])

    def test_expressions_null_and_queries_are_not_executed(self):
        for sql in ["INSERT INTO EMPLOYEE (DEPT_ID) VALUES (danger())",
                    "INSERT INTO EMPLOYEE (DEPT_ID) VALUES (NULL)",
                    "INSERT INTO EMPLOYEE (DEPT_ID) SELECT 'D004' FROM dual",
                    "INSERT INTO EMPLOYEE (DEPT_ID) VALUES ('x\ny')"]:
            query = Mock(return_value=META)
            self.assertEqual(missing_parent_diagnostic(sql, ERROR, query), ERROR)
            self.assertLessEqual(query.call_count, 1)

    def test_quoted_literals_comments_and_multiple_values(self):
        sql = "INSERT INTO EMPLOYEE (EMP_ID, DEPT_ID) VALUES (1, 'D''4'), /* , */ (2, 'D5')"
        query = Mock(side_effect=[META, [[0]]])
        self.assertIn("'D''4'", missing_parent_diagnostic(sql, ERROR, query))
        self.assertEqual(len(insert_rows(sql)), 2)

    def test_other_errors_are_untouched(self):
        query = Mock()
        self.assertEqual(missing_parent_diagnostic(SQL, 'ORA-01861: date error', query), 'ORA-01861: date error')
        query.assert_not_called()

    def test_session_probe_uses_execute_not_select_buffer_and_restores_settings(self):
        import re
        session = SQLPlusSession.__new__(SQLPlusSession)
        session._expand = Mock(return_value=('', '&'))
        def exchange(command):
            if command == 'SHOW SERVEROUTPUT\n':
                return 'serveroutput OFF'
            if command.startswith('EXECUTE'):
                marker = re.search(r"'(PORTAL_FK_[a-f0-9]+)'", command)[1]
                return marker + '["EMPLOYEE",\n"DEPT_ID"]' + marker
            return ''
        session._exchange = Mock(side_effect=exchange)
        self.assertEqual(session._diagnostic_rows('SELECT JSON_ARRAY(1) AS payload FROM dual'), [['EMPLOYEE', 'DEPT_ID']])
        commands = [call.args[0] for call in session._exchange.call_args_list]
        self.assertTrue(any(c.startswith('EXECUTE BEGIN FOR') for c in commands))
        self.assertEqual(commands[-1], 'SET SERVEROUTPUT OFF\nSET DEFINE &\n')
        self.assertFalse(any(c.startswith(('INSERT', 'SELECT', 'COMMIT', 'ROLLBACK')) for c in commands))

    def test_session_probe_restores_settings_on_failure(self):
        session = SQLPlusSession.__new__(SQLPlusSession)
        session._expand = Mock(return_value=('', None))
        session._exchange = Mock(side_effect=['serveroutput OFF', '', RuntimeError('probe failed'), ''])
        with self.assertRaises(RuntimeError):
            session._diagnostic_rows('SELECT JSON_ARRAY(1) AS payload FROM dual')
        self.assertEqual(session._exchange.call_args_list[-1].args[0], 'SET SERVEROUTPUT OFF\nSET DEFINE OFF\n')


if __name__ == '__main__':
    unittest.main()