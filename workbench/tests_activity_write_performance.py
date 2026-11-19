from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase
from .views import _record_compiler_query


class AttendanceSnapshot(SimpleNamespace):
    @property
    def class_section(self):
        raise AssertionError('Activity logging must use the already loaded class ID.')
    @property
    def lab(self):
        raise AssertionError('Activity logging must use the already loaded lab ID.')


class ActivityWritePerformanceTests(SimpleTestCase):
    def record(self, current_slice=None, logged_out=False, estimated=False):
        attendance = AttendanceSnapshot(
            class_section_id=10, lab_id=11, logout_at='closed' if logged_out else None,
            logout_estimated=estimated, end_reason='timeout', save=MagicMock(), activity_slices=MagicMock())
        attendance.activity_slices.filter.return_value.order_by.return_value.first.return_value = current_slice
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True, pk=7),
                                  _compiler_session_role='STUDENT', session={'attendance_session_id':9})
        with patch('workbench.models.CompilerQueryHistory.objects.create') as history, \
             patch('workbench.models.AttendanceSession.objects.filter') as lookup, \
             patch('workbench.models.CompilerActivitySlice.objects.create') as slices, \
             patch('workbench.models.CompilerExecutionEvent.objects.create') as events, \
             patch('django.db.transaction.atomic', return_value=nullcontext()) as atomic:
            lookup.return_value.first.return_value = attendance
            _record_compiler_query(request, 'SELECT 1 FROM dual', 'sqlplus', 'success', 282, 1, edit_source={'typedChars':18})
        return attendance, history, slices, events, atomic

    def test_new_activity_uses_ids_and_one_transaction(self):
        attendance, history, slices, events, atomic = self.record()
        history.assert_called_once()
        atomic.assert_called_once()
        attendance.save.assert_called_once()
        slices.assert_called_once()
        self.assertEqual(slices.call_args.kwargs['class_section_id'], 10)
        self.assertEqual(slices.call_args.kwargs['lab_id'], 11)
        self.assertEqual(events.call_args.kwargs['class_section_id'], 10)
        self.assertEqual(events.call_args.kwargs['lab_id'], 11)
        self.assertEqual(events.call_args.kwargs['typed_chars'], 18)

    def test_existing_activity_is_updated_without_creating_another_slice(self):
        current = SimpleNamespace(save=MagicMock())
        attendance, history, slices, events, atomic = self.record(current)
        slices.assert_not_called()
        current.save.assert_called_once()
        events.assert_called_once()
        atomic.assert_called_once()

    def test_explicitly_ended_attendance_is_not_reopened(self):
        attendance, history, slices, events, atomic = self.record(logged_out=True)
        attendance.save.assert_not_called()
        slices.assert_not_called()
        events.assert_called_once()
        history.assert_called_once()

    def test_estimated_logout_is_restored_on_execution(self):
        attendance, history, slices, events, atomic = self.record(logged_out=True, estimated=True)
        self.assertIsNone(attendance.logout_at)
        self.assertFalse(attendance.logout_estimated)
        self.assertEqual(attendance.end_reason, '')
        attendance.save.assert_called_once()
        events.assert_called_once()
