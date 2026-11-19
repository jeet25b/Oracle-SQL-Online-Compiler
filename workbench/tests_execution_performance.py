import unittest
from unittest.mock import MagicMock, patch
from .schema_history import SchemaHistoryRecorder


class ExecutionPerformanceTests(unittest.TestCase):
    def recorder(self):
        connection = MagicMock()
        connection.is_healthy.return_value = True
        opener = MagicMock(return_value=connection)
        recorder = SchemaHistoryRecorder({'user':'TEST', 'password':'mock', 'connectString':'db/service'}, '', '', opener)
        return recorder, connection, opener

    def test_separate_execution_requests_reuse_history_connection(self):
        recorder, connection, opener = self.recorder()
        with patch('workbench.schema_history.ensure_history_table') as ensure:
            recorder.begin_request('learner', 'SQLCL')
            recorder.record('SELECT 1 FROM dual', 1, 1)
            recorder.begin_request('learner', 'SQL WorkSheet')
            recorder.record('SELECT 2 FROM dual', 1, 1)
        opener.assert_called_once()
        ensure.assert_called_once()
        self.assertTrue(connection.autocommit)
        connection.commit.assert_not_called()
        connection.close.assert_not_called()
        self.assertEqual(recorder.source, 'SQL WorkSheet')
        recorder.close()
        connection.close.assert_called_once()

    def test_failed_history_connection_is_replaced_on_next_request(self):
        recorder, connection, opener = self.recorder()
        with patch('workbench.schema_history.ensure_history_table', side_effect=[RuntimeError('unavailable'), None]):
            recorder.begin_request('learner', 'SQLCL')
            recorder.record('SELECT 1 FROM dual', 1, 1)
            self.assertTrue(recorder.warning)
            recorder.begin_request('learner', 'SQLCL')
            recorder.record('SELECT 2 FROM dual', 1, 1)
        self.assertEqual(opener.call_count, 2)
        connection.close.assert_called_once()
        self.assertFalse(recorder.warning)
        self.assertFalse(recorder.unavailable)

    def test_unhealthy_history_connection_is_not_reused(self):
        recorder, connection, opener = self.recorder()
        with patch('workbench.schema_history.ensure_history_table'):
            recorder.begin_request('learner', 'SQLCL')
            recorder.record('SELECT 1 FROM dual', 1, 1)
            connection.is_healthy.return_value = False
            recorder.begin_request('learner', 'SQLCL')
            self.assertIsNone(recorder.connection)
            recorder.record('SELECT 2 FROM dual', 1, 1)
        self.assertEqual(opener.call_count, 2)
