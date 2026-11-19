from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from django.utils import timezone

from .project_sqlplus import project_session, SQLPlusError


class AssessmentSessionRecoveryTests(SimpleTestCase):
    def run_record(self, **changes):
        values = dict(pk=42, activity_kind='test', next_index=3, setup_statement_count=2,
            schema_name='PCHK_EXISTING', schema_removed_at=None,
            schema_expires_at=timezone.now() + timedelta(minutes=20))
        values.update(changes)
        return SimpleNamespace(**values)

    def test_reconnects_existing_test_schema_without_replaying_sql(self):
        session = MagicMock()
        with patch('workbench.project_sqlplus._sessions', {}), \
             patch('workbench.project_sqlplus.active_file_limit', return_value=30), \
             patch('workbench.project_schemas.file_credentials', return_value=('PCHK_EXISTING', 'secret', 'dsn')) as credentials, \
             patch('workbench.project_sqlplus.SQLPlusSession', return_value=session):
            run = self.run_record()
            self.assertIs(project_session(run), session)
            credentials.assert_called_once_with(run)
            session.connect.assert_called_once_with('PCHK_EXISTING', 'secret', 'dsn')
            self.assertEqual(session.next_index, 3)
            session.execute.assert_not_called()

    def test_does_not_reconnect_file_checks_or_invalid_assessment_leases(self):
        for changes in [dict(activity_kind='file'), dict(next_index=1),
                        dict(schema_name=''), dict(schema_removed_at=timezone.now()),
                        dict(schema_expires_at=timezone.now()-timedelta(seconds=1))]:
            with self.subTest(changes=changes), patch('workbench.project_sqlplus._sessions', {}), \
                 patch('workbench.project_sqlplus.SQLPlusSession') as session:
                with self.assertRaises(SQLPlusError):
                    project_session(self.run_record(**changes))
                session.assert_not_called()
