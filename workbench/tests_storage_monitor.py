from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve
from .storage_monitor import storage_snapshot, storage_monitor


class StorageMonitorTests(SimpleTestCase):
    def cursor(self, quota=("USERS", 99, 100), unrestricted=False):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [("TEST",), ("UNLIMITED TABLESPACE",) if unrestricted else None]
        cursor.fetchall.side_effect = [[quota], [
            ("USERS", "T", "TABLE", 20, "T", None),
            ("USERS", "LOB", "LOBSEGMENT", 60, "T", "ANSWER"),
            ("USERS", "IDX", "INDEX", 19, "T", None)]]
        return cursor

    def test_usage_and_large_text_and_index_accounting(self):
        with patch("workbench.storage_monitor.connection") as db:
            cursor = self.cursor()
            db.cursor.return_value.__enter__.return_value = cursor
            data = storage_snapshot()
        self.assertEqual(data["quotas"][0]["status"], "Critical")
        self.assertEqual(data["quotas"][0]["remaining"], 1)
        self.assertEqual(data["tables"], [{"name": "T", "bytes": 99}])
        self.assertEqual(data["total_allocated"], 99)
        self.assertEqual(data["segments"][1]["column"], "ANSWER")
        self.assertTrue(all(call.args[0].lstrip().upper().startswith("SELECT") for call in cursor.execute.call_args_list))

    def test_unlimited_and_zero_quotas(self):
        for limit, privilege, expected in [(-1, False, "Unlimited"), (100, True, "Unlimited"), (0, False, "Critical")]:
            with patch("workbench.storage_monitor.connection") as db:
                db.cursor.return_value.__enter__.return_value = self.cursor(("USERS", 99, limit), privilege)
                quota = storage_snapshot()["quotas"][0]
            self.assertEqual(quota["status"], expected)
            if expected == "Unlimited": self.assertIsNone(quota["remaining"])

    def test_non_superusers_cannot_read_metadata(self):
        request = RequestFactory().get("/admin/storage-quota/")
        request.user = SimpleNamespace(is_active=True, is_staff=True, is_superuser=False)
        with patch("workbench.storage_monitor.storage_snapshot") as snapshot:
            self.assertEqual(storage_monitor(request).status_code, 403)
            snapshot.assert_not_called()

    def test_database_failure_provides_safe_page_and_post_is_rejected(self):
        request = RequestFactory().get("/admin/storage-quota/")
        request.user = SimpleNamespace(is_active=True, is_staff=True, is_superuser=True)
        with patch("workbench.storage_monitor.admin.site.each_context", return_value={}), patch("workbench.storage_monitor.storage_snapshot", side_effect=DatabaseError("private connection details")), self.assertLogs("workbench.storage_monitor", level="ERROR"):
            response = storage_monitor(request)
        self.assertIn("could not be loaded", response.context_data["storage_error"])
        self.assertNotIn("private", response.context_data["storage_error"])
        self.assertEqual(storage_monitor(RequestFactory().post("/admin/storage-quota/")).status_code, 405)

    def test_admin_route_is_registered(self):
        self.assertEqual(resolve("/admin/storage-quota/").url_name, "admin_storage_quota")
