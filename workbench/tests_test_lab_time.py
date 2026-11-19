from datetime import datetime, date, time
from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase
from django.utils import timezone
from .models import SQLTest, PortalUser
from .assessment_library import MappingForm
from .portal_views import _test_schedule_is_open, _test_schedule_label


class LabTimeTests(SimpleTestCase):
    def slot(self, **changes):
        return SimpleNamespace(start_date=date(2026, 1, 1), end_date=None,
            start_time=time(10), end_time=time(12), frequency="weekly",
            weekdays=[0], month_days=[], **changes)

    def test_lab_time_is_a_test_choice_and_requires_lab(self):
        self.assertIn(("lab_time", "Lab time"), SQLTest.ScheduleFrequency.choices)
        form = MappingForm({"frequency": "lab_time"}, user=PortalUser(pk=1), kind="test")
        self.assertFalse(form.is_valid())
        self.assertIn("lab", form.errors)
        self.assertNotIn("opens", form.errors)

    def test_timetable_boundaries_and_recurrence(self):
        test = SimpleNamespace(schedule_frequency="lab_time", lab_id=3, class_section_id=4,
            created_by_id=5, lab=SimpleNamespace(is_active=True))
        with patch("workbench.assessment_library.lab_time_entries", return_value=[self.slot()]) as slots:
            for day, hour, expected in [(2, 9, False), (2, 10, True), (2, 11, True), (2, 12, False), (3, 11, False)]:
                now = timezone.make_aware(datetime(2026, 11, day, hour))
                self.assertEqual(_test_schedule_is_open(test, now), expected)
            slots.assert_called_with(5, 4, 3)

    def test_missing_inactive_or_unscheduled_lab_is_closed(self):
        test = SimpleNamespace(schedule_frequency="lab_time", lab_id=None, class_section_id=4,
            created_by_id=5, lab=SimpleNamespace(is_active=False))
        self.assertFalse(_test_schedule_is_open(test))
        test.lab_id = 3
        self.assertFalse(_test_schedule_is_open(test))
        test.lab.is_active = True
        with patch("workbench.assessment_library.lab_time_entries", return_value=[]):
            self.assertFalse(_test_schedule_is_open(test))

    def test_expired_and_monthly_timetable(self):
        test = SimpleNamespace(schedule_frequency="lab_time", lab_id=3, class_section_id=4,
            created_by_id=5, lab=SimpleNamespace(is_active=True))
        slot = self.slot()
        slot.frequency = "monthly"
        slot.month_days = [2]
        with patch("workbench.assessment_library.lab_time_entries", return_value=[slot]):
            now = timezone.make_aware(datetime(2026, 11, 2, 11))
            self.assertTrue(_test_schedule_is_open(test, now))
            slot.end_date = date(2026, 10, 31)
            self.assertFalse(_test_schedule_is_open(test, now))

    def test_label_explains_timetable_availability(self):
        test = SimpleNamespace(schedule_frequency="lab_time", late_until=None, ends_at=None)
        self.assertIn("laboratory timetable", _test_schedule_label(test))
