import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
from workbench.schema_history import COLUMNS, CREATE_SQL, ensure_history_table, SchemaHistoryRecorder


def connection():
    conn=MagicMock()
    cursor=conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value=(1,)
    cursor.fetchall.return_value=[(name,) for name in COLUMNS]
    return conn,cursor


class SchemaHistoryTests(unittest.TestCase):
    def test_existing_table_is_not_recreated(self):
        conn,cursor=connection();ensure_history_table(conn)
        self.assertNotIn(CREATE_SQL,[call.args[0] for call in cursor.execute.call_args_list])

    def test_missing_table_is_created(self):
        conn,cursor=connection();cursor.fetchone.return_value=None;ensure_history_table(conn)
        self.assertIn(CREATE_SQL,[call.args[0] for call in cursor.execute.call_args_list])

    def test_concurrent_create_accepts_only_an_actual_table(self):
        conn,cursor=connection();cursor.fetchone.side_effect=[None,(1,)]
        def execute(sql,**kwargs):
            if sql==CREATE_SQL:raise Exception(SimpleNamespace(code=955))
        cursor.execute.side_effect=execute;ensure_history_table(conn)
        conn,cursor=connection();cursor.fetchone.side_effect=[None,None];cursor.execute.side_effect=execute
        with self.assertRaises(Exception):ensure_history_table(conn)

    def test_incompatible_table_is_preserved(self):
        conn,cursor=connection();cursor.fetchall.return_value=[('SOME_OTHER_COLUMN',)]
        with self.assertRaises(ValueError):ensure_history_table(conn)
        self.assertNotIn(CREATE_SQL,[call.args[0] for call in cursor.execute.call_args_list])

    def test_successful_sql_is_bound_as_clob_and_committed_independently(self):
        conn,cursor=connection();opener=MagicMock(return_value=conn)
        recorder=SchemaHistoryRecorder({'user':'HR','password':'private','connectString':'db/service'},'student-1','SQLCL',opener)
        sql="SELECT '"+'a'*5000+"' FROM dual;"
        recorder.record(sql,15,1)
        insert=cursor.execute.call_args
        self.assertIn('INSERT INTO PORTAL_SQL_HISTORY',insert.args[0])
        self.assertEqual(insert.kwargs['sql_text'],sql)
        self.assertEqual(insert.kwargs['portal_user'],'student-1')
        self.assertTrue(conn.autocommit);conn.commit.assert_not_called();conn.rollback.assert_not_called()
        recorder.record('SELECT 2 FROM dual;',4,1);opener.assert_called_once()
        recorder.close();conn.close.assert_called_once()

    def test_password_literals_are_redacted(self):
        conn,cursor=connection();recorder=SchemaHistoryRecorder({'user':'HR','password':'private','connectString':'db/service'},'u','SQLCL',lambda _:conn)
        recorder.record('ALTER USER somebody IDENTIFIED BY secret123;',1,0)
        self.assertNotIn('secret123',cursor.execute.call_args.kwargs['sql_text'])

    def test_history_failure_is_nonfatal_and_only_its_own_transaction_rolls_back(self):
        conn,cursor=connection();recorder=SchemaHistoryRecorder({'user':'HR','password':'private','connectString':'db/service'},'u','SQLCL',lambda _:conn)
        cursor.execute.side_effect=Exception('Permission denied')
        recorder.record('SELECT 1 FROM dual;',1,1)
        self.assertIn('could not be saved',recorder.warning)
        conn.rollback.assert_called_once();conn.commit.assert_not_called()
        recorder.close();conn.close.assert_called_once()

if __name__=='__main__':unittest.main()


class HistoryBindPerformanceTests(unittest.TestCase):
    def recorder(self):
        conn, cursor = connection()
        recorder = SchemaHistoryRecorder({'user':'HR','password':'private','connectString':'db/service'},'student','SQLCL',lambda _:conn)
        return recorder, conn, cursor

    def test_short_sql_uses_string_bind_not_temporary_lob(self):
        recorder, conn, cursor = self.recorder()
        recorder.record('SELECT * FROM EMPLOYEE',282,6)
        cursor.setinputsizes.assert_called_with(sql_text=4000)
        self.assertEqual(cursor.execute.call_args.kwargs['sql_text'],'SELECT * FROM EMPLOYEE')
        self.assertFalse(recorder.warning)

    def test_large_and_multibyte_sql_preserve_clob_binding_without_truncation(self):
        import oracledb
        for sql in ['SELECT '+('x'*5000), 'SELECT '+('界'*1400)]:
            recorder, conn, cursor = self.recorder()
            recorder.record(sql,1,0)
            cursor.setinputsizes.assert_called_with(sql_text=oracledb.DB_TYPE_CLOB)
            self.assertEqual(cursor.execute.call_args.kwargs['sql_text'],sql)

    def test_login_verified_table_does_not_repeat_dictionary_queries(self):
        recorder, conn, cursor = self.recorder()
        recorder.table_verified = True
        recorder.record('SELECT 1 FROM dual',1,1)
        self.assertEqual(cursor.execute.call_count,1)
        self.assertIn('INSERT INTO PORTAL_SQL_HISTORY',cursor.execute.call_args.args[0])

    def test_failed_insert_requires_verification_on_retry(self):
        recorder, conn, cursor = self.recorder()
        recorder.table_verified = True
        cursor.execute.side_effect = RuntimeError('table unavailable')
        recorder.record('SELECT 1 FROM dual',1,1)
        self.assertTrue(recorder.unavailable)
        self.assertFalse(recorder.table_verified)


class HistoryWarmupTests(unittest.TestCase):
    def recorder(self, opener=None):
        conn, cursor = connection()
        recorder = SchemaHistoryRecorder({'user':'HR','password':'private','connectString':'db/service'},'student','SQLCL',opener or MagicMock(return_value=conn))
        recorder.table_verified = True
        return recorder, conn, cursor

    def test_warmup_opens_connection_but_does_not_record_fake_sql(self):
        recorder, conn, cursor = self.recorder()
        recorder.warm()
        recorder.opener.assert_called_once()
        cursor.execute.assert_not_called()
        recorder.begin_request('student','SQLCL')
        recorder.record('SELECT 1 FROM dual',1,1)
        recorder.opener.assert_called_once()
        self.assertIn('INSERT INTO PORTAL_SQL_HISTORY',cursor.execute.call_args.args[0])

    def test_queued_warmup_after_disconnect_does_not_open_connection(self):
        recorder, conn, cursor = self.recorder()
        recorder.close()
        recorder.warm()
        recorder.opener.assert_not_called()

    def test_failed_warmup_retries_normally_when_first_statement_is_recorded(self):
        from unittest.mock import patch
        recorder, conn, cursor = self.recorder()
        recorder.opener.side_effect = [RuntimeError('temporary connection problem'), conn]
        recorder.warm()
        self.assertIsNone(recorder.connection)
        with patch('workbench.schema_history.ensure_history_table'):
            recorder.begin_request('student','SQLCL')
            recorder.record('SELECT 1 FROM dual',1,1)
        self.assertEqual(recorder.opener.call_count,2)
        self.assertFalse(recorder.warning)

    def test_warmup_and_first_record_do_not_open_duplicate_connections(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        entered, release = Event(), Event()
        recorder, conn, cursor = self.recorder()
        def open_connection(settings):
            entered.set()
            if not release.wait(3):
                raise RuntimeError('test release timed out')
            return conn
        recorder.opener.side_effect = open_connection
        with ThreadPoolExecutor(max_workers=2) as executor:
            warm = executor.submit(recorder.warm)
            self.assertTrue(entered.wait(3))
            record = executor.submit(recorder.record,'SELECT 1 FROM dual',1,1)
            release.set()
            warm.result(timeout=3)
            record.result(timeout=3)
        recorder.opener.assert_called_once()
        self.assertFalse(recorder.warning)
        self.assertEqual(cursor.execute.call_count,1)

    def test_login_schedules_warmup_without_waiting_for_database(self):
        from unittest.mock import patch
        from workbench.schema_history import start_history_warmup
        session={'settings':{'user':'HR','password':'private','connectString':'db/service'},'status':{'schemaHistoryTable':'PORTAL_SQL_HISTORY'}}
        opener=MagicMock()
        with patch('workbench.schema_history._warmup_executor.submit') as submit:
            recorder=start_history_warmup(session,opener)
        self.assertIs(session['schema_history_recorder'],recorder)
        self.assertTrue(recorder.table_verified)
        submit.assert_called_once_with(recorder.warm)
        opener.assert_not_called()
