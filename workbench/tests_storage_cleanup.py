from datetime import timedelta
from unittest.mock import patch
from django.core import signing
from django.test import TestCase, SimpleTestCase, RequestFactory
from django.utils import timezone
from .storage_cleanup import CleanupForm, preview_cleanup, apply_cleanup, cleanup_candidates, storage_cleanup
from .models import (PortalUser, Course, ClassSection, Assignment, CompilerQueryHistory,
    CompilerPasteEvent, ProjectExecution, OracleConnectionProfile)


class CleanupFormTests(SimpleTestCase):
    def test_retention_bounds(self):
        for days, valid in [(89,False),(90,True),(180,True),(365,True),(366,False)]:
            self.assertEqual(CleanupForm({"days":days,"categories":["history"]}).is_valid(),valid)

    def test_non_admin_is_denied(self):
        from types import SimpleNamespace
        request=RequestFactory().get("/admin/storage-cleanup/")
        request.user=SimpleNamespace(is_active=True,is_staff=True,is_superuser=False)
        self.assertEqual(storage_cleanup(request).status_code,403)


class StorageCleanupTests(TestCase):
    def setUp(self):
        self.user=PortalUser.objects.create_user(username="cleanup-fixture",role="TEACHER")
        self.old=timezone.now()-timedelta(days=200)
        self.history=CompilerQueryHistory.objects.create(student=self.user,sql="select 1 from dual",executed_at=self.old)
        self.recent=CompilerQueryHistory.objects.create(student=self.user,sql="select 2 from dual")
        self.profile=OracleConnectionProfile.objects.create(owner=self.user,name="fixture",username="fixture",connect_string="fixture")
        course=Course.objects.create(code="CLEAN",name="Cleanup")
        section=ClassSection.objects.create(course=course,name="A")
        self.task=Assignment.objects.create(created_by=self.user,class_section=section,title="Retained task")

    def run_record(self, **kwargs):
        run=ProjectExecution.objects.create(owner=self.user,sandbox_connection=self.profile,name="fixture",source_text="SQL",status="completed",**kwargs)
        ProjectExecution.objects.filter(pk=run.pk).update(updated_at=self.old)
        return run

    def test_preview_is_read_only_and_cleanup_preserves_recent_records(self):
        preview=preview_cleanup(90,["history"],self.user.pk)
        self.assertEqual(preview["total"],1)
        self.assertTrue(CompilerQueryHistory.objects.filter(pk=self.history.pk).exists())
        self.assertEqual(apply_cleanup(preview["token"],self.user.pk),1)
        self.assertFalse(CompilerQueryHistory.objects.filter(pk=self.history.pk).exists())
        self.assertTrue(CompilerQueryHistory.objects.filter(pk=self.recent.pk).exists())

    def test_signature_user_and_expiry_are_required(self):
        token=preview_cleanup(90,["history"],self.user.pk)["token"]
        with self.assertRaises(signing.BadSignature):apply_cleanup(token+"bad",self.user.pk)
        with self.assertRaises(ValueError):apply_cleanup(token,self.user.pk+1)
        with patch("django.core.signing.time.time",return_value=__import__("time").time()+901):
            with self.assertRaises(signing.SignatureExpired):apply_cleanup(token,self.user.pk)
        self.assertTrue(CompilerQueryHistory.objects.filter(pk=self.history.pk).exists())

    def test_only_safe_finished_project_rows_are_eligible(self):
        standalone=self.run_record()
        orphan=self.run_record(activity_kind="daily_task",activity_id=999999)
        live=self.run_record(activity_kind="daily_task",activity_id=self.task.pk)
        lease=self.run_record(schema_name="PENDING_SCHEMA")
        reserved=self.run_record(slot_reserved=True)
        pending=self.run_record();ProjectExecution.objects.filter(pk=pending.pk).update(status="running")
        self.assertEqual(set(cleanup_candidates("projects",timezone.now()-timedelta(days=90)).values_list("pk",flat=True)),{standalone.pk})
        plan=preview_cleanup(90,["projects"],self.user.pk)
        self.assertEqual(apply_cleanup(plan["token"],self.user.pk),1)
        self.assertTrue(ProjectExecution.objects.filter(pk=orphan.pk).exists())
        self.assertEqual(ProjectExecution.objects.filter(pk__in=[live.pk,lease.pk,reserved.pk,pending.pk]).count(),4)

    def test_deleted_assessment_cleanup_includes_recent_orphans_only(self):
        from .models import SQLTest
        test = SQLTest.objects.create(created_by=self.user, course=self.task.class_section.course,
            class_section=self.task.class_section, title="Keep test", published=True)
        task_orphan = self.run_record(activity_kind="daily_task", activity_id=999999)
        test_orphan = self.run_record(activity_kind="test", activity_id=999999)
        deleted = self.run_record(activity_kind="deleted")
        live_task = self.run_record(activity_kind="daily_task", activity_id=self.task.pk)
        live_test = self.run_record(activity_kind="test", activity_id=test.pk)
        standalone = self.run_record()
        pending_schema = self.run_record(activity_kind="deleted", schema_name="PENDING_SCHEMA")
        running = self.run_record(activity_kind="test", activity_id=999999)
        reserved = self.run_record(activity_kind="deleted", slot_reserved=True)
        # These leftovers are recent: ordinary retention must not block their cleanup.
        ProjectExecution.objects.filter(pk__in=[task_orphan.pk, test_orphan.pk, deleted.pk]).update(updated_at=timezone.now())
        ProjectExecution.objects.filter(pk=running.pk).update(status="running")
        plan = preview_cleanup(365, ["deleted_assessments"], self.user.pk)
        self.assertEqual(plan["total"], 3)
        self.assertTrue(ProjectExecution.objects.filter(pk=task_orphan.pk).exists())
        self.assertEqual(apply_cleanup(plan["token"], self.user.pk), 3)
        self.assertEqual(ProjectExecution.objects.filter(pk__in=[live_task.pk, live_test.pk,
            standalone.pk, pending_schema.pk, running.pk, reserved.pk]).count(), 6)
        self.assertTrue(Assignment.objects.filter(pk=self.task.pk).exists())
        self.assertTrue(SQLTest.objects.filter(pk=test.pk).exists())

    def test_project_cleanup_categories_do_not_overlap(self):
        self.run_record()
        self.run_record(activity_kind="test", activity_id=999999)
        plan = preview_cleanup(90, ["projects", "deleted_assessments"], self.user.pk)
        self.assertEqual(plan["total"], 2)
        self.assertEqual(apply_cleanup(plan["token"], self.user.pk), 2)

    def test_changed_candidates_require_new_preview(self):
        token=preview_cleanup(90,["history"],self.user.pk)["token"]
        self.history.delete()
        with self.assertRaises(ValueError):apply_cleanup(token,self.user.pk)

    def test_deletion_removes_project_data_after_teardown(self):
        run=self.run_record(activity_kind="daily_task",activity_id=self.task.pk)
        with patch("workbench.project_sqlplus.close_project_session"),patch("workbench.project_schemas.remove_schema",return_value=True):
            with self.captureOnCommitCallbacks(execute=True):self.task.delete()
        self.assertFalse(ProjectExecution.objects.filter(pk=run.pk).exists())

    def test_failed_teardown_keeps_only_scrubbed_retry_lease(self):
        run=self.run_record(activity_kind="daily_task",activity_id=self.task.pk,schema_name="PENDING_SCHEMA")
        with patch("workbench.project_sqlplus.close_project_session"),patch("workbench.project_schemas.remove_schema",return_value=False):
            with self.captureOnCommitCallbacks(execute=True):self.task.delete()
        run.refresh_from_db()
        self.assertEqual(run.activity_kind,"deleted")
        self.assertIsNone(run.activity_id)
        self.assertEqual(run.source_text,"")
        self.assertEqual(run.results,[])
        self.assertFalse(run.slot_reserved)

    def test_delete_requires_confirmation_and_valid_preview(self):
        request=RequestFactory().post("/admin/storage-cleanup/",{"action":"delete"})
        self.user.is_staff=True;self.user.is_superuser=True;request.user=self.user
        with patch("workbench.storage_cleanup.admin.site.each_context",return_value={}):response=storage_cleanup(request)
        self.assertTrue(response.context_data["cleanup_error"])
        self.assertTrue(CompilerQueryHistory.objects.filter(pk=self.history.pk).exists())
