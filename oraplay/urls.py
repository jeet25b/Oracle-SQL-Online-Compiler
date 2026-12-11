from workbench.smart_practice_reports import progress_report as smart_practice_report
from workbench.smart_practice import home as smart_practice, action as smart_practice_action
from workbench.python_compiler import compiler_page as python_compiler_page
from workbench.question_import import preview_upload
from workbench.assessment_library import manage_mapping, delete_assessment
from .optional_native import native_component
native_compiler = native_component('native_compiler', ('compiler_page', 'compiler_status', 'compile_run'))
native_debugger = native_component('native_debugger', ('capability', 'debug_action'))
native_terminal = native_component('native_terminal', ('terminal_action',))
native_sharing = native_component('native_sharing', ('sharing',))
native_history = native_component('native_history', ('history',))
from workbench.paste_activity import compiler_client_activity_event, paste_activity
from workbench.contact_verification import contact_verification_api
from workbench.password_reset import password_reset_api
from workbench.storage_monitor import storage_monitor
from workbench.storage_cleanup import storage_cleanup
from django.contrib import admin
from django.urls import path, re_path
from workbench.health import health
from workbench import views
from workbench import portal_views
from workbench.daily_tasks import (
    daily_task_history, daily_tasks, student_daily_task_feed, student_test_feed,
    save_daily_task_group, submit_daily_task_answer, submit_daily_task_group, submit_latest_sqlcl_daily_task_answer,
    submit_latest_sqlcl_test_answer, submit_test_history_answer,
)
from workbench.class_management import class_management, class_student_search, choose_class
from workbench.timetable import timetable

from workbench import setup_guide
from workbench.c_practice import c_practice_exercise, c_practice_index, submit_c_practice
from workbench.project_runner import project_start, project_resume, project_run_detail, project_runner_page, project_runner_configure, project_reports, project_runner_capacity
from workbench.assessment_sandbox import assessment_page, assessment_action
_native_assignments = native_component('native_assignments', ('assignments', 'verify'))
native_assignments, native_verify = _native_assignments.assignments, _native_assignments.verify
_native_file_checker = native_component('native_file_checker', ('file_checker', 'console_page'))
native_file_checker, native_console_page = _native_file_checker.file_checker, _native_file_checker.console_page
from workbench.project_lab_files import project_lab_files, project_lab_file_download
from workbench.project_submissions import project_submissions, project_submission_download, project_student_sql_uploads, student_enrollment_prompt
from workbench.classwork import classwork_hub, classwork_attachment, classwork_submission_file, gradebook, classwork_calendar, notification_feed, notification_mark_read

from workbench.assessment_guard import guard_action,paste_policy
urlpatterns = [
    path('portal/smart-practice/report/', smart_practice_report, name='smart_practice_report'),
    path('portal/smart-practice/', smart_practice, name='smart_practice'),
    path('portal/smart-practice/<int:question_id>/', smart_practice, name='smart_practice_question'),
    path('api/portal/smart-practice/<int:question_id>/', smart_practice_action, name='smart_practice_action'),
    path('portal/compiler/PYTHON/', python_compiler_page, name='python_compiler'),
    path('api/portal/assessment-paste-policy/<str:kind>/<int:item_id>',paste_policy,name='assessment_paste_policy'),
    path('api/portal/assessment-guard/<str:kind>/<int:item_id>',guard_action,name='assessment_guard'),
    path("portal/compiler/console/", native_console_page, name="native_console_page"),
    path("portal/native-assignments/", native_assignments, name="native_programming_assignments"),
    path("portal/native-assignments/<int:assignment_id>/", native_assignments, name="native_programming_assignment"),
    path("api/compiler/native/<str:language>/verify", native_verify, name="native_verify"),
    path("api/compiler/native/<str:language>/assignments/<int:assignment_id>/submit", native_verify, name="native_assignment_submit"),
    path("portal/compiler/<str:language>/file-check/", native_file_checker, name="native_file_checker"),
    path("health/",health,name="process_health"),
    path("portal/assessment-library/<int:assessment_id>/delete/", delete_assessment, name="assessment_delete"),
    path("api/portal/questions/parse", preview_upload, name="question_import_preview"),
    path("portal/assessment-library/<int:assessment_id>/map/", manage_mapping, name="assessment_mapping"),
    path("portal/compiler/<str:language>/", native_compiler.compiler_page, name="native_compiler"),
    path("portal/c-practice/", c_practice_index, name="c_practice_index"),
    path("portal/c-practice/<slug:slug>/", c_practice_exercise, name="c_practice_exercise"),
    path("api/portal/c-practice/submit", submit_c_practice, name="submit_c_practice"),
    path("api/compiler/native/status", native_compiler.compiler_status, name="native_compiler_status"),
    path("api/compiler/native/<str:language>/history", native_history.history, name="native_history"),
    path("api/compiler/native/<str:language>/sharing", native_sharing.sharing, name="native_sharing"),
    path("api/compiler/native/terminal", native_terminal.terminal_action, name="native_terminal_action"),
    path("api/compiler/native/run", native_compiler.compile_run, name="native_compiler_run"),
    path("api/compiler/native/debug/status", native_debugger.capability, name="native_debug_status"),
    path("api/compiler/native/debug", native_debugger.debug_action, name="native_debug_action"),
    path("api/compiler/onboarding", setup_guide.compiler_onboarding, name="compiler_onboarding"),
    path("api/portal/setup-guide", setup_guide.guide_state, name="setup_guide_state"),
    path("api/teacher/setup-guide", setup_guide.teacher_settings, name="setup_guide_settings"),
    path("api/compiler/paste-events", paste_activity, name="compiler_paste_events"),
    path("api/compiler/activity-events", compiler_client_activity_event, name="compiler_client_activity_event"),
    path("api/portal/profile/contact-verification", contact_verification_api, name="contact_verification"),
    path("api/portal/password-reset/<str:action>", password_reset_api, name="portal_password_reset"),
    path("admin/storage-cleanup/", admin.site.admin_view(storage_cleanup), name="admin_storage_cleanup"),
    path("admin/storage-quota/", admin.site.admin_view(storage_monitor), name="admin_storage_quota"),
    path("admin/", admin.site.urls),
    path("portal/", portal_views.portal_home, name="portal_home"),
    path("portal/classes/", class_management, name="class_management"),
    path("portal/student-management/", class_management, name="student_management"),
    path("portal/classes/students/search/", class_student_search, name="class_student_search"),
    path("portal/timetable/", timetable, name="timetable"),
    path("portal/choose-class/", choose_class, name="choose_class"),
    path("portal/choose-role/", portal_views.portal_choose_role, name="portal_choose_role"),
    path("portal/profile/", portal_views.portal_profile_page, name="portal_profile_page"),
    path("portal/profile/edit/", portal_views.portal_profile_edit_page, name="portal_profile_edit_page"),
    path("api/portal/select-role", portal_views.portal_select_role, name="portal_select_role"),
    path("portal/assets/<str:asset>", portal_views.portal_asset, name="portal_asset"),
    path("portal/teacher/", portal_views.teacher_dashboard, name="teacher_dashboard"),
    path("teacher", portal_views.teacher_dashboard, name="teacher_dashboard_short"),
    path("teacher/", portal_views.teacher_dashboard, name="teacher_dashboard_short_slash"),
    path("api/portal/registrations/<int:user_id>/approve", portal_views.teacher_approve_registration, name="teacher_approve_registration"),
    path("api/compiler/history", views.compiler_history, name="compiler_history"),
    path("api/compiler/settings", views.compiler_settings, name="compiler_settings"),
    path("api/compiler/shared-code", views.compiler_shared_code, name="compiler_shared_code"),
    path("api/compiler/shared-code", views.compiler_shared_code, name="compiler_shared_code"),
    path("api/compiler/history/clear", views.compiler_history_clear_scope, name="compiler_history_clear_scope"),
    path("api/compiler/history/<int:history_id>", views.compiler_history_item, name="compiler_history_item"),
    path("api/compiler/history/student/<int:student_id>", views.compiler_history_clear_student, name="compiler_history_clear_student"),
    path("api/compiler/editor-share", views.compiler_editor_share, name="compiler_editor_share"),
    path("api/compiler/editor-share/<int:student_id>", views.compiler_editor_share, name="compiler_editor_share_student"),
    path("api/compiler/remote-terminal/pending", views.compiler_remote_terminal_pending, name="compiler_remote_terminal_pending"),
    path("api/compiler/remote-terminal/<int:student_id>", views.compiler_remote_terminal, name="compiler_remote_terminal"),
    path("api/compiler/remote-terminal/<uuid:command_id>/complete", views.compiler_remote_terminal_complete, name="compiler_remote_terminal_complete"),
    path("portal/student/", portal_views.student_dashboard, name="student_dashboard"),
    path("portal/student/project-check/", project_runner_page, name="student_project_check"),
    path("portal/student/enrollment-number/", student_enrollment_prompt, name="student_enrollment_prompt"),
    path("portal/project-submissions/", project_submissions, name="project_submissions"),
    path("api/teacher/project-submissions/student/<int:student_id>/", project_student_sql_uploads),
    path("portal/project-submissions/<int:submission_id>/<str:kind>/", project_submission_download, name="project_submission_download"),
    path("portal/project-lab-files/", project_lab_files, name="project_lab_files"),
    path("portal/project-lab-files/<int:file_id>/file/", project_lab_file_download, name="project_lab_file_download"),
    path("portal/classwork/", classwork_hub, name="classwork_hub"),
    path("portal/classwork/calendar/", classwork_calendar, name="classwork_calendar"),
    path("portal/classwork/<int:item_id>/attachment/", classwork_attachment, name="classwork_attachment"),
    path("portal/classwork/submissions/<int:submission_id>/attachment/", classwork_submission_file, name="classwork_submission_file"),
    path("portal/gradebook/", gradebook, name="gradebook"),
    path("api/portal/notifications", notification_feed, name="notification_feed"),
    path("api/portal/notifications/<int:notification_id>/read", notification_mark_read, name="notification_mark_read"),
    path("portal/tests/", portal_views.portal_tests, name="portal_tests"),
    path('portal/sandbox/<str:kind>/<int:item_id>/',assessment_page,name='assessment_sandbox'),
    path('api/portal/sandbox/<str:kind>/<int:item_id>',assessment_action,name='assessment_sandbox_action'),
    path("portal/daily-tasks/", daily_tasks, name="daily_tasks"),
    path("api/portal/daily-tasks/available", student_daily_task_feed, name="student_daily_task_feed"),
    path("api/portal/daily-tasks/submit-latest-sqlcl", submit_latest_sqlcl_daily_task_answer, name="submit_latest_sqlcl_daily_task_answer"),
    path("api/portal/daily-tasks/submit-answer", submit_daily_task_answer, name="submit_daily_task_answer"),
    path("api/portal/daily-tasks/submit-group/<int:task_id>", submit_daily_task_group, name="submit_daily_task_group"),
    path("api/portal/daily-tasks/save-group/<int:task_id>", save_daily_task_group, name="save_daily_task_group"),
    path("api/portal/daily-tasks/history", daily_task_history, name="daily_task_history"),
    path("api/teacher/project-runs", project_start, name="project_start"),
    path("api/teacher/project-runs/config", project_runner_configure, name="project_runner_configure"),
    path('api/teacher/project-runs/capacity', project_runner_capacity, name='project_runner_capacity'),
    path('api/teacher/project-reports', project_reports, name='project_reports'),
    path("api/teacher/project-runs/<int:run_id>/resume", project_resume, name="project_resume"),
    path("api/teacher/project-runs/<int:run_id>", project_run_detail, name="project_run_detail"),
    path("api/portal/tests/available", student_test_feed, name="student_test_feed"),
    path("api/portal/tests/submit-history", submit_test_history_answer, name="submit_test_history_answer"),
    path("api/portal/tests/submit-latest-sqlcl", submit_latest_sqlcl_test_answer, name="submit_latest_sqlcl_test_answer"),
    path("api/portal/login", portal_views.portal_login_api, name="portal_login"),
    path('api/teacher/session-limits', portal_views.teacher_session_limits),
    path('api/portal/session-status', portal_views.student_session_status),
    path("api/portal/register", portal_views.portal_register_api, name="portal_register"),
    path("api/portal/registration/verify", portal_views.portal_verify_registration_api, name="portal_registration_verify"),
    path("api/portal/registration/resend", portal_views.portal_resend_registration_api, name="portal_registration_resend"),
    path("api/portal/registration/cancel", portal_views.portal_cancel_registration_api, name="portal_registration_cancel"),
    path("api/portal/registration-config", portal_views.portal_registration_config, name="portal_registration_config"),
    path("api/portal/preferences", portal_views.portal_preferences, name="portal_preferences"),
    path("api/portal/preferences/default-accent", portal_views.set_portal_default_accent, name="portal_default_accent"),
    path("api/portal/profile", portal_views.portal_profile_api, name="portal_profile"),
    path("api/portal/profile/update", portal_views.portal_profile_update_api, name="portal_profile_update"),
    path("api/portal/profile/verify", portal_views.portal_profile_verify_api, name="portal_profile_verify"),
    path("api/portal/profile/verification/cancel", portal_views.portal_profile_verification_cancel_api, name="portal_profile_verification_cancel"),
    path("api/portal/avatar", portal_views.portal_avatar_api, name="portal_avatar"),
    path("api/portal/avatar/update", portal_views.portal_avatar_update_api, name="portal_avatar_update"),
    path("api/portal/password/update", portal_views.portal_password_update_api, name="portal_password_update"),
    path("api/portal/logout", portal_views.portal_logout_api, name="portal_logout"),
    path("api/portal/activity/heartbeat", portal_views.compiler_activity_heartbeat, name="compiler_activity_heartbeat"),
    path("api/teacher/compiler-activity", portal_views.teacher_compiler_activity, name="teacher_compiler_activity"),
    path("api/teacher/presence-timeout", portal_views.teacher_presence_timeout, name="teacher_presence_timeout"),
    path("api/teacher/attendance-report", portal_views.teacher_attendance_report, name="teacher_attendance_report"),
    path("api/teacher/attendance-schedule", portal_views.teacher_attendance_schedule, name="teacher_attendance_schedule"),
    path("api/teacher/compiler-activity/student/<int:student_id>", portal_views.teacher_compiler_activity_student, name="teacher_compiler_activity_student"),
    path("portal/teacher/activity/", portal_views.teacher_activity_dashboard, name="teacher_activity_dashboard"),
    path("portal/teacher/attendance/", portal_views.teacher_attendance_dashboard, name="teacher_attendance_dashboard"),
    path("portal/attendance/", portal_views.teacher_attendance_dashboard, name="attendance_dashboard_alias"),
    path("portal/teacher/history/", portal_views.teacher_history_dashboard, name="teacher_history_dashboard"),
    path("portal/teacher/project-runs/", project_runner_page, name="project_runner_page"),
    path("portal/teacher/attendance/project-runs/", project_runner_page, name="teacher_project_runner_legacy"),
    path("portal/teacher/announcements/", portal_views.teacher_announcements, name="teacher_announcements"),
    path("portal/teacher/remote-code/", portal_views.teacher_remote_code_dashboard, name="teacher_remote_code_dashboard"),
    path("", portal_views.portal_home, name="home"),
    path("online-compiler", views.compiler_selection, name="online_compiler"),
    path("online-compiler/", views.compiler_selection, name="online_compiler_slash"),
    path("oraclesql/", views.compiler_selection, name="workbench"),
    path("oraclesql/workspace/", views.oracle_sql_workspace, name="compiler_workspace"),
    path("oracle-sql/", views.oracle_sql_workspace, name="oracle_sql_workspace"),
    path("api/connect", views.connect_oracle),
    path("api/legacy/connect", views.legacy_connect_oracle),
    path("api/connect-saved", views.connect_saved_oracle),
    path("api/disconnect", views.disconnect_oracle),
    path("api/status", views.oracle_status),
    path("api/execute", views.execute_sql),
    path("api/explain", views.explain_sql),
    path("api/objects", views.list_objects),
    re_path(r"^api/objects/(?P<owner>[^/]+)/(?P<name>[^/]+)$", views.object_details),
    path("api/files", views.sql_files),
    re_path(r"^api/files/(?P<name>[^/]+)$", views.sql_file),
    re_path(r"^(?P<asset>app\.js|styles\.css|output\.css|global-controls\.js|global-controls\.css)$", views.frontend_asset),
]
