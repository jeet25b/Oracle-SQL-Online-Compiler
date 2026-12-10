import json
import re
import time
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required
from django.views.decorators.cache import never_cache
from .models import OracleConnectionProfile, ProjectExecution, ProjectRunnerConfiguration
from .sql_lexer import split_statements, tokens
from .views import open_oracle_connection, same_origin, connect_options, connect_info
from .project_sqlplus import CLIENT_COMMAND as PROJECT_CLIENT_COMMAND, project_session, close_project_session, validate_sandbox, validate_project_command, SQLPlusInputRequired
from .project_schemas import renew_schema, remove_schema, finish_previous_checks, handoff_shared_sandbox
from .project_output import csv_table, describe_table
from .project_sqlplus import command_text


_TRAILING_CITATION = re.compile(r'(?m)(?<=;)[ \t]*\[cite:[ \t]*\d+(?:[ \t]*,[ \t]*\d+)*[ \t]*\][ \t]*(?=\r?$)', re.I)


def strip_project_citations(source):
    """Ignore pasted reference tags after a SQL terminator, never SQL content."""
    return _TRAILING_CITATION.sub('', source)


_PROJECT_SQL_STARTS = {
    'SELECT', 'WITH', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'CREATE', 'ALTER',
    'DROP', 'TRUNCATE', 'RENAME', 'COMMENT', 'GRANT', 'REVOKE', 'BEGIN',
    'DECLARE', 'CALL', 'EXPLAIN', 'COMMIT', 'ROLLBACK', 'SAVEPOINT', 'LOCK',
    'ANALYZE', 'FLASHBACK', 'PURGE', 'AUDIT', 'NOAUDIT', 'ASSOCIATE',
    'DISASSOCIATE', 'ADMINISTER',
}


def project_file_content(source, ignored_positions=None, missing_slashes=None):
    """Return executable commands and a preview of ignored, unsupported text."""
    source = strip_project_citations(source)
    # SQL*Plus REM/REMARK lines are comments too; preserve line breaks for parsing.
    source = re.sub(r'(?im)^\s*REM(?:ARK)?\b[^\r\n]*', lambda match: re.sub(r'[^\r\n]', ' ', match.group(0)), source)
    statements, ignored = [], []

    def record_ignored(text):
        if len(ignored) >= 100:
            return
        ignored.append(text[:1000])
        if ignored_positions is not None:
            ignored_positions.append({"text": text[:1000], "beforeStatement": len(statements)})

    slash_terminated = set()
    raw_statements = split_statements(source, sqlplus=True, client_command=PROJECT_CLIENT_COMMAND,
                                     infer_block_end=True, slash_terminated=slash_terminated,
                                     statement_starts=_PROJECT_SQL_STARTS)
    for position, raw_statement in enumerate(raw_statements):
        # Remove SQL comments without changing quoted strings or Oracle optimizer hints.
        parts, cursor = [], 0
        for token in tokens(raw_statement):
            if token['kind'] != 'comment' or token['text'].startswith('/*+'):
                continue
            parts.append(raw_statement[cursor:token['start']])
            parts.append(''.join('\n' if char == '\n' else ' ' for char in token['text']))
            cursor = token['end']
        parts.append(raw_statement[cursor:])
        statement = ''.join(parts).strip()
        # A standalone Roman section label is prose, even when its first letter
        # is also a valid SQL*Plus abbreviation (I = INPUT, L = LIST).
        while True:
            heading = re.match(r'^([IVXLCDM]+\.)[ \t]*(?:\r\n|[\r\n]|$)', statement, re.I)
            if not heading:
                break
            record_ignored(heading[1])
            statement = statement[heading.end():].strip()
        statement_tokens = [token for token in tokens(statement) if token['kind'] != 'comment']
        if not statement_tokens:
            continue
        first = statement_tokens[0]['text'].upper()
        second = statement_tokens[1]['text'].upper() if len(statement_tokens) > 1 else ''
        is_sql = first in _PROJECT_SQL_STARTS or (first == 'SET' and second in {'TRANSACTION', 'ROLE', 'CONSTRAINTS'})
        is_sqlplus = bool(PROJECT_CLIENT_COMMAND.match(statement)) or statement == '/'
        if not is_sql and not is_sqlplus:
            # If a bare heading precedes SQL without a blank/semicolon line,
            # discard the heading and retain the first recognized command.
            for line in re.finditer(r'(?m)^[ \t]*\S', statement):
                candidate = statement[line.start():].strip()
                candidate_tokens = [token for token in tokens(candidate) if token['kind'] != 'comment']
                if not candidate_tokens:
                    continue
                candidate_first = candidate_tokens[0]['text'].upper()
                candidate_second = candidate_tokens[1]['text'].upper() if len(candidate_tokens) > 1 else ''
                candidate_is_sql = candidate_first in _PROJECT_SQL_STARTS or (candidate_first == 'SET' and candidate_second in {'TRANSACTION', 'ROLE', 'CONSTRAINTS'})
                candidate_is_sqlplus = bool(PROJECT_CLIENT_COMMAND.match(candidate))
                if candidate_is_sql or candidate_is_sqlplus:
                    prefix = statement[:line.start()].strip()
                    if prefix:
                        record_ignored(prefix)
                    statement, statement_tokens = candidate, candidate_tokens
                    is_sql, is_sqlplus = candidate_is_sql, candidate_is_sqlplus
                    break
        if not is_sql and not is_sqlplus:
            # Ignore prose, markdown, and other unsupported file content.
            record_ignored(statement)
            continue
        validate_project_command(statement)
        if missing_slashes is not None and position not in slash_terminated:
            header = ' '.join(token['text'].upper() for token in statement_tokens if token['kind'] == 'word')
            if (re.match(r'^CREATE (?:OR REPLACE )?(?:(?:NON)?EDITIONABLE )?TRIGGER\b', header)
                    or first in {'DECLARE', 'BEGIN'} and re.search(r'\bCURSOR\s+\w+\s+IS\b', header)):
                missing_slashes.append(len(statements))
        statements.append(statement)
    return statements, ignored[:100]


def project_file_statements(source):
    """Compatibility helper for callers that only need executable statements."""
    return project_file_content(source)[0]


def _teacher(request):
    return request.user.is_authenticated and (request.user.is_staff or request.user.has_portal_role("TEACHER"))

def _can_run(request):
    return request.user.is_authenticated and (request.user.is_staff or request.user.has_portal_role("TEACHER") or request.user.has_portal_role("STUDENT"))


DEFAULT_CORRECTION_ATTEMPTS = 3


def correction_attempts_remaining(run):
    used = sum(row.get('type') == 'correction_attempt' and row.get('index') == run.next_index for row in run.results)
    return max(0, DEFAULT_CORRECTION_ATTEMPTS - used)


def prepare_project_files(body):
    """Validate the whole upload before replacing any existing check."""
    if not isinstance(body, dict):
        raise ValueError('Provide a file-check request object.')
    if body.get('sandboxMode', 'separate') not in {'separate', 'shared'}:
        raise ValueError('Choose a fresh sandbox per file or one shared sandbox.')
    files = body.get('files') if 'files' in body else [body]
    if not isinstance(files, list) or not 1 <= len(files) <= 20:
        raise ValueError('Choose between 1 and 20 SQL/TXT files.')
    prepared, total = [], 0
    for item in files:
        if not isinstance(item, dict):
            raise ValueError('Each file must contain a file name and SQL text.')
        name = str(item.get('fileName') or '')
        if name and not name.lower().endswith(('.sql', '.txt')):
            raise ValueError(f'{name}: Choose a .sql or .txt file.')
        source = item.get('source') or ''
        if not isinstance(source, str):
            raise ValueError(f'{name}: File content must be text.')
        total += len(source.encode('utf-8'))
        if total > 1024 * 1024:
            raise ValueError('Selected files must total no more than 1 MB.')
        ignored_entries = []
        try:
            missing_slashes = []
            statements, ignored_text = project_file_content(source, ignored_entries, missing_slashes)
            if not statements:
                raise ValueError('No executable statements found.')
        except ValueError as exc:
            raise ValueError(f'{name or "File"}: {exc}') from exc
        prepared.append(dict(name=name[:255], source=source, statements=statements,
                             state={'ignoredText': ignored_text, 'ignoredEntries': ignored_entries, 'missingSlashes': missing_slashes}))
    return prepared


def project_batch_summary(run):
    ids = (run.workspace_state or {}).get('batchRunIds', [])
    if not ids:
        return []
    # Scope every lookup to the original owner; do not query Oracle JSON keys.
    siblings = ProjectExecution.objects.filter(pk__in=ids, owner_id=run.owner_id, activity_kind='file').order_by('pk')
    return [{'id': item.pk, 'fileName': item.original_file_name or item.name,
             'status': item.status, 'nextIndex': item.next_index, 'totalStatements': len(item.statements)}
            for item in siblings if not (item.workspace_state or {}).get('reportDeleted')]


def _payload(run):
    state = run.workspace_state or {}
    ignored_entries = state.get('ignoredEntries', [])
    if 'ignoredEntries' not in state and state.get('ignoredText') and run.source_text:
        # Older reports predate stored display positions; recover them from the file.
        try:
            project_file_content(run.source_text, ignored_entries)
        except ValueError:
            ignored_entries = []
    results = []
    statement_question_ids = (run.workspace_state or {}).get('statementQuestionIds', {})
    statement_question_positions = (run.workspace_state or {}).get('statementQuestionPositions', {})
    for result in run.results:
        if result.get('type') in {'connection', 'disconnection', 'disconnect', 'correction_attempt'}:
            continue
        item = dict(result)
        index = item.get('index')
        if 'statement' not in item and isinstance(index, int) and 0 <= index < len(run.statements):
            item['statement'] = run.statements[index]
        if isinstance(index, int) and str(index) in statement_question_ids:
            item['questionId'] = statement_question_ids[str(index)]
            item['questionPosition'] = statement_question_positions.get(str(index))
        if not item.get('table') and item.get('output'):
            statement = command_text(item.get('statement', ''))
            if re.match(r'^(?:SELECT|WITH|PRINT)\b', statement, re.I):
                table = csv_table(item['output'])
            elif re.match(r'^DESC\w*\b', statement, re.I):
                table = describe_table(item['output'])
            else:
                table = None
            if table:
                item['table'] = table
        if item.get('inputs') and item.get('statement'):
            from .sql_lexer import trigger_correlation_names
            correlations = trigger_correlation_names(item['statement'])
            item['inputs'] = [value for value in item['inputs'] if not (value.get('kind') == 'bind' and value.get('name', '').upper() in correlations)]
            if correlations and not item['inputs'] and item.get('status') == 'input':
                item['status'] = 'ready'
        results.append(item)
    correction_statement = None
    if run.activity_kind == 'file' and run.status == 'paused' and run.next_index < len(run.statements):
        blocks = split_statements(run.statements[run.next_index], sqlplus=True,
                                  client_command=PROJECT_CLIENT_COMMAND, infer_block_end=True)
        if len(blocks) > 1:
            correction_statement = blocks[0]
    return {"correctionStatement": correction_statement, "id": run.pk, "name": run.name, "fileName": run.original_file_name, "sandboxMode": state.get("sandboxMode", "separate"), "sandboxTransferred": bool(state.get("schemaTransferredTo")), "batchRuns": project_batch_summary(run), "status": run.status, "nextIndex": run.next_index,
            "correctionAttemptsRemaining": correction_attempts_remaining(run), "correctionAttemptLimit": DEFAULT_CORRECTION_ATTEMPTS,
            "statements": run.statements, "results": results,
            "ignoredText": (run.workspace_state or {}).get('ignoredText', []),
            "ignoredEntries": ignored_entries,
            'setupStatementCount':run.setup_statement_count,'activityKind':run.activity_kind,
            'sandboxActive': bool(run.schema_name and not run.schema_removed_at and run.status not in {'completed','cancelled'}),
            'sandboxEnded': bool(run.schema_removed_at or run.status in {'completed','cancelled'})}


def _report_scope(request):
    from .portal_views import _active_portal_role
    from .views import _teacher_student_ids
    from django.db.models import Q
    # Keep the soft-delete flag out of the Oracle JSON WHERE clause. A missing
    # JSON key is SQL NULL there, and excluding `reportDeleted=True` can hide
    # every live run whose workspace state simply has no such key.
    visible = ProjectExecution.objects.exclude(activity_kind="grading")
    if request.user.is_staff:
        return visible
    role = _active_portal_role(request)
    if role == 'STUDENT':
        return visible.filter(Q(owner=request.user) | Q(student=request.user))
    if role != 'TEACHER':
        return None
    student_ids = _teacher_student_ids(request.user)
    return visible.filter(Q(owner=request.user) | Q(owner_id__in=student_ids) | Q(student_id__in=student_ids))


@login_required
@never_cache
@require_http_methods(['GET', 'POST', 'DELETE'])
def project_reports(request):
    scope = _report_scope(request)
    if scope is None:
        return JsonResponse({'error': 'Only teachers can view file-checking reports.'}, status=403)
    if request.method in {'POST', 'DELETE'}:
        if not same_origin(request):
            return JsonResponse({'error': 'Cross-origin request blocked.'}, status=403)
        from .portal_views import _active_portal_role
        if not request.user.is_staff and _active_portal_role(request) != 'TEACHER':
            return JsonResponse({'error': 'Only teachers can delete file-checking reports.'}, status=403)
        try:
            body = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid report deletion request.'}, status=400)
        if not isinstance(body, dict):
            return JsonResponse({'error': 'Invalid report deletion request.'}, status=400)
        if request.method == 'POST' and body.get('action') != 'delete':
            return JsonResponse({'error': 'Invalid report action.'}, status=400)
        file_scope = scope.filter(activity_kind='file')
        if body.get('all') is True:
            runs = list(file_scope.select_related('sandbox_connection').order_by('pk'))
        else:
            ids = body.get('ids')
            if not isinstance(ids, list) or not ids or len(ids) > 500:
                return JsonResponse({'error': 'Select at least one report to delete.'}, status=400)
            try:
                ids = {int(value) for value in ids}
            except (TypeError, ValueError):
                return JsonResponse({'error': 'Invalid report selection.'}, status=400)
            runs = list(file_scope.filter(pk__in=ids).select_related('sandbox_connection').order_by('pk'))
            if len(runs) != len(ids):
                return JsonResponse({'error': 'One or more reports are outside your teaching scope or no longer exist.'}, status=404)
        if not runs:
            return JsonResponse({'deleted': 0})
        from django.utils import timezone
        hidden_count = cleanup_pending = 0
        for run in runs:
            ProjectExecution.objects.filter(pk=run.pk).update(status='cancelled', slot_reserved=False)
            cleanup_ok = True
            try:
                close_project_session(run.pk)
            except Exception:
                cleanup_ok = False
            try:
                if remove_schema(run) is False:
                    cleanup_ok = False
            except Exception:
                cleanup_ok = False
            if cleanup_ok:
                file_scope.filter(pk=run.pk).delete()
            else:
                # Hide the report immediately while keeping the cancelled lease
                # for cleanup_expired_schemas() to retry safely.
                state = dict(run.workspace_state or {})
                state['reportDeleted'] = True
                ProjectExecution.objects.filter(pk=run.pk).update(
                    source_text='', statements=[], results=[], workspace_state=state,
                    status='cancelled', slot_reserved=False, schema_expires_at=timezone.now(),
                )
                cleanup_pending += 1
            hidden_count += 1
        return JsonResponse({'deleted': hidden_count, 'cleanupPending': cleanup_pending})
    from datetime import date
    from django.core.paginator import Paginator
    from django.utils import timezone
    file_runs = [run for run in scope.filter(activity_kind='file').select_related('owner', 'student')
                 if (run.workspace_state or {}).get('reportDeleted') is not True]
    student_users = {user.pk: user for run in file_runs for user in [run.student or run.owner]}
    student_options = [{'id': user.pk, 'name': user.get_full_name() or user.username}
                       for user in sorted(student_users.values(), key=lambda user: (user.get_full_name() or user.username).casefold())]
    filtered = file_runs
    student_filter = request.GET.get('student', '').strip()
    if student_filter:
        try:
            student_id = int(student_filter)
        except ValueError:
            return JsonResponse({'error': 'Invalid student filter.'}, status=400)
        filtered = [run for run in filtered if (run.student or run.owner).pk == student_id]
    status_filter = request.GET.get('status', '').strip()
    if status_filter:
        filtered = [run for run in filtered if run.status == status_filter]
    checked_from = request.GET.get('checkedFrom', '').strip()
    checked_to = request.GET.get('checkedTo', '').strip()
    try:
        checked_from = date.fromisoformat(checked_from) if checked_from else None
        checked_to = date.fromisoformat(checked_to) if checked_to else None
    except ValueError:
        return JsonResponse({'error': 'Invalid checked date filter.'}, status=400)
    filtered = [run for run in filtered if (not checked_from or timezone.localtime(run.created_at).date() >= checked_from)
                and (not checked_to or timezone.localtime(run.created_at).date() <= checked_to)]
    sort_by = request.GET.get('sortBy', 'checked')
    if sort_by not in {'student', 'status', 'checked'}:
        sort_by = 'checked'
    direction = request.GET.get('sortDirection', 'desc').lower()
    reverse = direction != 'asc'
    if sort_by == 'student':
        sort_key = lambda run: ((run.student or run.owner).get_full_name() or (run.student or run.owner).username).casefold()
    elif sort_by == 'status':
        sort_key = lambda run: run.status.casefold()
    else:
        sort_key = lambda run: run.created_at
    filtered.sort(key=sort_key, reverse=reverse)
    page = Paginator(filtered, 25).get_page(request.GET.get('page', 1))
    return JsonResponse({'reports': [{'id': run.pk, 'name': run.name,
        'student': ((run.student or run.owner).get_full_name() or (run.student or run.owner).username), 'status': run.status,
        'completedStatements': run.next_index, 'totalStatements': len(run.statements),
        'errorCount': sum(result.get('status') == 'error' for result in run.results),
        'createdAt': run.created_at.isoformat()} for run in page],
        'page': page.number, 'pages': page.paginator.num_pages,
        'students': student_options, 'statuses': sorted({run.status for run in file_runs}),
        'sortBy': sort_by, 'sortDirection': 'desc' if reverse else 'asc'})

@login_required
@never_cache
def project_runner_page(request):
    if not _can_run(request): return JsonResponse({"error": "Sign in to check a project."}, status=403)
    from .portal_views import _active_portal_role
    role = _active_portal_role(request) or request.user.role
    if role == "STUDENT" and request.path != "/portal/student/project-check/":
        from django.shortcuts import redirect
        return redirect("/portal/student/project-check/")
    if role == "TEACHER" and request.path == "/portal/student/project-check/":
        from django.shortcuts import redirect
        return redirect("/portal/teacher/project-runs/")
    return render_project_checker(request)


def render_project_checker(request, assessment=None, latest=None):
    from .portal_views import _active_portal_role
    role = _active_portal_role(request) or request.user.role
    configuration = ProjectRunnerConfiguration.objects.select_related("sandbox_connection").filter(pk=1).first()
    students = []
    shared_project_files = []
    if assessment is None:
        from django.db.models import Q
        if role == 'STUDENT':
            from .models import Enrollment, ProjectLabFile
            from .project_lab_files import _file_class_scope
            enrolled_classes = Enrollment.objects.filter(student=request.user, active=True).values('class_section_id')
            shared_project_files = list(ProjectLabFile.objects.filter(_file_class_scope(enrolled_classes)).order_by('-created_at', '-pk'))
            latest = next((run for run in ProjectExecution.objects.filter(Q(owner=request.user) | Q(student=request.user), activity_kind='file').order_by('-created_at', '-pk') if (run.workspace_state or {}).get('reportDeleted') is not True), None)
        else:
            latest = next((run for run in ProjectExecution.objects.filter(owner=request.user, activity_kind='file').order_by('-created_at', '-pk') if (run.workspace_state or {}).get('reportDeleted') is not True), None)
        if role == 'TEACHER':
            from .views import _teacher_student_ids
            from .models import PortalUser
            students = PortalUser.objects.filter(pk__in=_teacher_student_ids(request.user), role=PortalUser.Role.STUDENT).order_by('first_name', 'last_name', 'username')
    initial = _payload(latest) if latest else None
    if initial:
        initial.update({'source': latest.source_text, 'fileName': latest.original_file_name or latest.name})
        initial['readOnlyReport'] = latest.owner_id != request.user.pk
    can_configure = request.user.is_staff or role == "ADMIN"
    return render(request, "teacher-project-runner.html", {"sandbox_configuration": configuration, "can_configure_sandbox": can_configure, "is_project_check_page": True, "portal_role": role,
        "profile_role": request.user.get_role_display(), "has_multiple_roles": len(request.user.portal_roles) > 1,
        "global_default_accent": "violet", "can_view_project_reports": request.user.is_staff or role == 'TEACHER',
        'can_manage_teacher_capacity': request.user.is_staff or request.user.has_portal_role('ADMIN'),
        'initial_project_check': initial, 'assessment': assessment, 'project_check_students': students,
        'project_shared_files': shared_project_files})


@login_required
@require_http_methods(["POST"])
def project_runner_capacity(request):
    if not same_origin(request):
        return JsonResponse({'error': 'Cross-origin request blocked.'}, status=403)
    role = request.session.get('active_portal_role', request.user.role)
    if not (request.user.is_staff or role == 'ADMIN' or (role == 'TEACHER' and request.user.has_portal_role('TEACHER'))):
        return JsonResponse({'error': 'Only teachers and administrators can change file-check limits.'}, status=403)
    try:
        data = json.loads(request.body or '{}')
        teacher = data.get('teacherActiveChecks')
        student = data.get('studentActiveChecks')
        if any(type(value) is not int or not 0 <= value <= 35 for value in [teacher, student]) or not 1 <= teacher + student <= 35:
            raise ValueError('Choose whole numbers from 0 to 35 with a combined total from 1 to 35.')
    except (ValueError, TypeError, AttributeError) as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    from django.db import transaction
    with transaction.atomic():
        try:
            config = ProjectRunnerConfiguration.objects.select_for_update().get(pk=1)
        except ProjectRunnerConfiguration.DoesNotExist:
            config = None
        if config:
            if teacher != config.teacher_active_checks and not (request.user.is_staff or request.user.has_portal_role('ADMIN')):
                return JsonResponse({'error': 'Administrator rights are required to change the teacher file-check limit.'}, status=403)
            config.teacher_active_checks, config.student_active_checks = teacher, student
            config.max_active_checks = teacher + student
            config.save(update_fields=['teacher_active_checks', 'student_active_checks', 'max_active_checks'])
    if config is None:
        return JsonResponse({'error': 'Configure the sandbox before changing its capacity.'}, status=409)
    from .project_queue import start_scheduler, _wake
    start_scheduler()
    _wake.set()
    return JsonResponse({'teacherActiveChecks': teacher, 'studentActiveChecks': student, 'maxActiveChecks': teacher + student})


@login_required
@require_http_methods(["POST"])
def project_runner_configure(request):
    if not same_origin(request): return JsonResponse({"error": "Cross-origin request blocked."}, status=403)
    role = request.session.get("active_portal_role", request.user.role)
    if not (request.user.is_staff or role == "ADMIN"):
        return JsonResponse({"error": "Only a portal administrator can configure the shared project sandbox."}, status=403)
    try:
        payload = json.loads(request.body or "{}")
        name = "Shared project sandbox"
        username = str(payload.get("username") or "").strip()
        password = str(payload.get("password") or "")
        connect_string = str(payload.get("connectString") or "").strip()
        current = ProjectRunnerConfiguration.objects.select_related("sandbox_connection").filter(pk=1).first()
        if not username or not connect_string or (not password and not current):
            return JsonResponse({"error": "Enter the sandbox username, password, and Oracle connection string."}, status=400)
        validate_sandbox(username, password or current.sandbox_connection.get_oracle_password(), connect_string)
        profile, _ = OracleConnectionProfile.objects.get_or_create(owner=request.user, name=name,
            defaults={"username": username, "connect_string": connect_string, "password_encrypted": ""})
        profile.username, profile.connect_string = username, connect_string
        changed = ["username", "connect_string"]
        if password:
            profile.set_oracle_password(password)
            changed.append("password_encrypted")
        elif current:
            profile.password_encrypted = current.sandbox_connection.password_encrypted
            changed.append("password_encrypted")
        profile.save(update_fields=changed)
        ProjectRunnerConfiguration.objects.update_or_create(pk=1, defaults={"sandbox_connection": profile})
        return JsonResponse({"configured": True, "username": username, "connectString": connect_string})
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        return JsonResponse({"error": str(exc) or "Invalid sandbox settings."}, status=400)


@login_required
@require_http_methods(["POST"])
def project_start(request):
    if not same_origin(request): return JsonResponse({"error": "Cross-origin request blocked. Refresh the portal page and try again."}, status=403)
    if not _can_run(request): return JsonResponse({"error": "Sign in to check a project."}, status=403)
    try:
        body = json.loads(request.body or "{}")
        prepared = prepare_project_files(body)
    except (ValueError, TypeError) as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    try:
        configuration = ProjectRunnerConfiguration.objects.select_related("sandbox_connection").get(pk=1)
        profile = configuration.sandbox_connection
    except ProjectRunnerConfiguration.DoesNotExist:
        return JsonResponse({"error": "The shared project sandbox has not been configured by a portal administrator yet."}, status=503)
    from .portal_views import _active_portal_role
    role = _active_portal_role(request)
    student = request.user if role == 'STUDENT' else None
    student_id = body.get('studentId')
    if role == 'TEACHER' and student_id:
        from .views import _teacher_student_ids
        from .models import PortalUser
        if str(student_id) not in {str(value) for value in _teacher_student_ids(request.user)}:
            return JsonResponse({"error": "You can only associate a check with a student in your teaching scope."}, status=403)
        student = PortalUser.objects.filter(pk=student_id, role=PortalUser.Role.STUDENT).first()
        if student is None:
            return JsonResponse({"error": "Select a valid student."}, status=400)
    from django.db import transaction
    with transaction.atomic():
        finish_previous_checks(request.user)
        runs = []
        for item in prepared:
            run = ProjectExecution.objects.create(owner=request.user, student=student,
                name=(item['name'] if len(prepared) > 1 else str(body.get('name') or item['name'] or 'Project file'))[:180],
                original_file_name=item['name'],
                queue_role='TEACHER' if request.user.is_staff or role in {'TEACHER','ADMIN'} else 'STUDENT',
                sandbox_connection=profile, source_text=item['source'], statements=item['statements'],
                workspace_state={**item['state'], 'sandboxMode': body.get('sandboxMode', 'separate')})
            runs.append(run)
        if len(runs) > 1:
            ids = [run.pk for run in runs]
            for run in runs:
                run.workspace_state['batchRunIds'] = ids
                if body.get('sandboxMode') == 'shared':
                    run.workspace_state['schemaBrokerRunId'] = ids[0]
                run.save(update_fields=['workspace_state'])
        from .project_queue import enqueue
        for run in runs:
            transaction.on_commit(lambda run=run: enqueue(run, {}))
    run = runs[0]
    run.refresh_from_db()
    return JsonResponse(_payload(run), status=201)



@login_required
@require_http_methods(["POST"])
def project_resume(request, run_id):
    if not same_origin(request): return JsonResponse({"error": "Cross-origin request blocked. Refresh the portal page and try again."}, status=403)
    if not _can_run(request): return JsonResponse({"error": "Sign in to check a project."}, status=403)
    try: run = ProjectExecution.objects.select_related("sandbox_connection").exclude(activity_kind="grading").get(pk=run_id, owner=request.user)
    except ProjectExecution.DoesNotExist: return JsonResponse({"error": "Project run not found."}, status=404)
    if (run.workspace_state or {}).get('reportDeleted') is True:
        return JsonResponse({"error": "Project run not found."}, status=404)
    if run.activity_kind != 'file':
        from .assessment_sandbox import assessment_for
        try:
            assessment_item=assessment_for(request,run.activity_kind,run.activity_id)
            from .assessment_guard import write_error
            protection_error=write_error(assessment_item,run.activity_kind,request.user)
            if protection_error:return JsonResponse({'error':protection_error},status=403)
        except (ValueError,PermissionError) as exc:
            return JsonResponse({'error':str(exc)},status=403)
    if run.status == ProjectExecution.Status.COMPLETED: return JsonResponse(_payload(run))
    if run.status == ProjectExecution.Status.CANCELLED: return JsonResponse({"error": "Project run was cancelled."}, status=409)
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        return JsonResponse({'error': 'Provide an object containing correction or variable values.'}, status=400)
    if payload.get('skipStatement') is True:
        if run.activity_kind != 'file':
            return JsonResponse({'error': 'Skipping statements is available only for file checks.'}, status=403)
        if (run.status != ProjectExecution.Status.PAUSED or type(payload.get('skipIndex')) is not int
                or payload['skipIndex'] != run.next_index):
            return JsonResponse({'error': 'The statement has changed. Refresh its progress before skipping.'}, status=409)
        payload = {'skipStatement': True, 'skipIndex': run.next_index,
                   'skipIncorrectStatements': payload.get('skipIncorrectStatements') is True}
    current_result = next((row for row in reversed(run.results or [])
                           if row.get('index') == run.next_index), {})
    if (run.status == ProjectExecution.Status.PAUSED
            and payload.get('skipStatement') is not True
            and current_result.get('status') == 'error'
            and not current_result.get('inputs')
            and not str(payload.get('correction') or '').strip()):
        return JsonResponse({'error': 'Enter at least one SQL statement to replace the failed statement.'}, status=400)
    if run.activity_kind == 'file' and str(payload.get('correction') or '').strip():
        try:
            corrections = project_file_statements(payload['correction'])
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        if not corrections:
            return JsonResponse({'error': 'Enter at least one SQL statement to replace the failed statement.'}, status=400)
    elif run.activity_kind != 'file' and str(payload.get('correction') or '').strip():
        corrections = split_statements(payload['correction'], sqlplus=True, client_command=PROJECT_CLIENT_COMMAND, infer_block_end=True)
        if len(corrections) != 1:
            return JsonResponse({'error': 'Assessment corrections must contain exactly one SQL statement.'}, status=400)
        payload['correction'] = corrections[0]
    from .project_queue import enqueue
    enqueue(run, payload)
    run.refresh_from_db()
    return JsonResponse(_payload(run), status=202)


def skip_project_statement(run, client, payload):
    if payload.get('skipStatement') is not True:
        return
    index = run.next_index
    current = next((row for row in reversed(run.results or []) if row.get('index') == index), {})
    if (run.activity_kind != 'file' or type(payload.get('skipIndex')) is not int
            or payload['skipIndex'] != index or index >= len(run.statements)
            or current.get('status') not in {'error', 'input'}):
        raise ValueError('Only the current failed or input-waiting file statement can be skipped.')
    if payload.get('skipIncorrectStatements') is True:
        run.workspace_state = {**(run.workspace_state or {}), 'skipIncorrectStatements': True}
    run.results.append({'index': index, 'status': 'skipped', 'statement': run.statements[index],
                        'output': 'Skipped by user; this statement was not retried.'})
    run.next_index += 1
    client.next_index = run.next_index
    client.pending_inputs = []
    run.save(update_fields=['results', 'next_index', 'workspace_state', 'updated_at'])


def execute_project_run(run, payload):
    correction = str(payload.get("correction") or "").strip()
    if run.activity_kind != 'file' and correction and payload.get('inputMethod') != 'typed':
        return JsonResponse({'error':'Assessment corrections must be typed in the sandbox.'},status=400)
    connection = None
    client = None
    locked = False
    try:
        client = project_session(run)
        locked = client.lock.acquire(blocking=False)
        if not locked:
            return JsonResponse({"error": "This project check is already running."}, status=409)
        run.refresh_from_db()
        if run.status == ProjectExecution.Status.CANCELLED:
            return JsonResponse({"error": "This file check was replaced by a newer check."}, status=409)
        if run.status == ProjectExecution.Status.COMPLETED:
            return JsonResponse(_payload(run))
        if client.next_index != run.next_index:
            raise ValueError('Project session progress differs from saved progress. Start a new project check.')
        from django.utils import timezone
        if run.schema_expires_at and run.schema_expires_at <= timezone.now():
            raise ValueError('This file schema has expired. Start a new file check.')
        renew_schema(run)
        if run.activity_kind == 'file' and run.next_index < len(run.statements):
            # Older runs may have saved several PL/SQL blocks at a single index.
            blocks = split_statements(run.statements[run.next_index], sqlplus=True,
                                      client_command=PROJECT_CLIENT_COMMAND, infer_block_end=True)
            if len(blocks) > 1:
                run.statements[run.next_index:run.next_index + 1] = blocks
                state = dict(run.workspace_state or {})
                for entry in state.get('ignoredEntries', []):
                    if entry['beforeStatement'] > run.next_index:
                        entry['beforeStatement'] += len(blocks) - 1
                run.workspace_state = state
                run.save(update_fields=('statements', 'workspace_state', 'updated_at'))
        skip_project_statement(run, client, payload)
        failed_before = any(row.get('index') == run.next_index and row.get('status') == 'error' for row in run.results)
        if run.activity_kind == 'file' and failed_before:
            if correction_attempts_remaining(run) == 0:
                run.status = ProjectExecution.Status.PAUSED
                run.save(update_fields=('status', 'updated_at'))
                return JsonResponse(_payload(run), status=422)
        if correction:
            if run.next_index >= len(run.statements): return JsonResponse({"error": "There is no failed statement to correct."}, status=400)
            missing_slashes = []
            if run.activity_kind == 'file':
                replacements, _ = project_file_content(correction, missing_slashes=missing_slashes)
            else:
                replacements = split_statements(correction, sqlplus=True, client_command=PROJECT_CLIENT_COMMAND, infer_block_end=True)
            if not replacements or (run.activity_kind != 'file' and len(replacements) != 1):
                return JsonResponse({"error": "Enter one or more SQL statements for this file-check correction."}, status=400)
            run.statements[run.next_index:run.next_index + 1] = replacements
            state = dict(run.workspace_state or {})
            state['missingSlashes'] = [
                index if index < run.next_index else index + len(replacements) - 1
                for index in state.get('missingSlashes', []) if index != run.next_index
            ] + [run.next_index + offset for offset in missing_slashes]
            for entry in state.get("ignoredEntries", []):
                if entry["beforeStatement"] > run.next_index:
                    entry["beforeStatement"] += len(replacements) - 1
            run.workspace_state = state
            run.save(update_fields=("statements", "workspace_state", "updated_at"))
        connection = open_oracle_connection(connect_options({"user": client.schema_username,
            "password": client.secret, "connectString": run.sandbox_connection.connect_string}))
        # Recheck effective privileges on resume as well as at initial login.
        try:
            connect_info(connection, run.sandbox_connection.connect_string, client.schema_username)
        except Exception:
            close_project_session(run.pk)
            raise
        with connection.cursor() as cursor:
            cursor.execute("SELECT SYS_CONTEXT('USERENV','DB_NAME'), SYS_CONTEXT('USERENV','SERVICE_NAME'), SYS_CONTEXT('USERENV','CON_NAME'), SYS_CONTEXT('USERENV','SESSION_USER'), SYS_CONTEXT('USERENV','CURRENT_SCHEMA') FROM dual")
            target = cursor.fetchone()
        connection.close()
        connection = None
        run.results.append({"type": "connection", "profile": run.sandbox_connection.name,
            "database": target[0], "service": target[1], "container": target[2],
            "sessionUser": target[3], "schema": target[4]})
        run.save(update_fields=("results", "updated_at"))
        if not ProjectExecution.objects.filter(pk=run.pk).exclude(status='cancelled').update(status='running'):
            return JsonResponse({'error': 'This file check was replaced by a newer check.'}, status=409)
        run.status = ProjectExecution.Status.RUNNING
        if run.activity_kind == 'file' and failed_before:
            run.results.append({'type': 'correction_attempt', 'index': run.next_index})
            run.save(update_fields=('results', 'updated_at'))
        if payload.get('variables'):
            client.provide_inputs(payload['variables'])
        for index in range(run.next_index, len(run.statements)):
            if run.activity_kind in {'test','daily_task'}:
                from .models import SQLTest,Assignment
                from .assessment_guard import write_error
                assessment_item=(SQLTest if run.activity_kind=='test' else Assignment).objects.get(pk=run.activity_id)
                if write_error(assessment_item,run.activity_kind,run.owner):
                    ProjectExecution.objects.filter(pk=run.pk).update(status='cancelled',slot_reserved=False)
                    return JsonResponse({'error':'Assessment is locked for submission.'},status=409)
            if ProjectExecution.objects.filter(pk=run.pk, status=ProjectExecution.Status.CANCELLED).exists():
                return JsonResponse({"error": "This file check was replaced by a newer check."}, status=409)
            statement = run.statements[index]
            started = time.monotonic()
            try:
                output, exited = client.execute(statement)
                executed_statement = getattr(client, "last_statement", None)
                result = {"index": index, "status": "success",
                    "statement": executed_statement if isinstance(executed_statement, str) else statement,
                    "output": output, "durationMs": round((time.monotonic()-started)*1000)}
                if run.activity_kind == 'file' and index in (run.workspace_state or {}).get('missingSlashes', []):
                    result['missingSlash'] = True
                if run.activity_kind != 'file':
                    result['inputMethod'] = 'setup' if index < run.setup_statement_count else 'typed'
                if isinstance(client.last_table, dict):
                    result['table'] = client.last_table
                run.results.append(result)
                run.next_index = index + 1
                client.next_index = run.next_index
                run.save(update_fields=("results", "next_index", "updated_at"))
                renew_schema(run)
                if exited:
                    break
            except SQLPlusInputRequired as exc:
                if ProjectExecution.objects.filter(pk=run.pk, status=ProjectExecution.Status.CANCELLED).exists():
                    return JsonResponse({'error': 'This file check was replaced by a newer check.'}, status=409)
                run.results.append({'index': index, 'status': 'input', 'inputs': exc.requests, 'statement': statement})
                run.status = ProjectExecution.Status.PAUSED
                run.save(update_fields=('results', 'status', 'updated_at'))
                return JsonResponse(_payload(run), status=422)
            except Exception as exc:
                if ProjectExecution.objects.filter(pk=run.pk, status=ProjectExecution.Status.CANCELLED).exists():
                    return JsonResponse({"error": "This file check was replaced by a newer check."}, status=409)
                pending = getattr(client, 'pending_inputs', [])
                retry_inputs = pending if isinstance(pending, list) else []
                run.results.append({"index": index, "status": "error", "error": str(exc), "statement": statement, "inputs": retry_inputs})
                if (run.activity_kind == 'file'
                        and (run.workspace_state or {}).get('skipIncorrectStatements') is True
                        and not retry_inputs):
                    skip_project_statement(run, client, {'skipStatement': True, 'skipIndex': index})
                    renew_schema(run)
                    continue
                run.status = ProjectExecution.Status.PAUSED
                run.save(update_fields=("results", "status", "updated_at"))
                return JsonResponse(_payload(run), status=422)
        if ProjectExecution.objects.filter(pk=run.pk, status=ProjectExecution.Status.CANCELLED).exists():
            return JsonResponse({"error": "This file check was replaced by a newer check."}, status=409)
        if run.activity_kind == 'file':
            transferred = handoff_shared_sandbox(run)
            run.status = ProjectExecution.Status.COMPLETED
            run.save(update_fields=("status", "updated_at"))
            if not transferred:
                close_project_session(run.pk)
                remove_schema(run)
        else:
            run.status = ProjectExecution.Status.READY
            run.save(update_fields=('status','updated_at'))
        return JsonResponse(_payload(run))
    except Exception as exc:
        if ProjectExecution.objects.filter(pk=run.pk, status=ProjectExecution.Status.CANCELLED).exists():
            return JsonResponse({"error": "This file check was replaced by a newer check."}, status=409)
        pending = getattr(client, 'pending_inputs', [])
        run.status = ProjectExecution.Status.PAUSED; run.results.append({"index": run.next_index, "status": "error", "error": str(exc),
            'inputs': pending if isinstance(pending, list) else []})
        run.save(update_fields=("status", "results", "updated_at"))
        return JsonResponse(_payload(run), status=422)
    finally:
        if locked:
            client.lock.release()
        if connection:
            try: connection.close()
            except Exception: pass


@login_required
@never_cache
def project_run_detail(request, run_id):
    if not same_origin(request): return JsonResponse({"error": "Cross-origin request blocked."}, status=403)
    if not _can_run(request): return JsonResponse({"error": "Sign in to check a project."}, status=403)
    # Do not filter the JSON workspace state in SQL here. Oracle can treat a
    # missing `reportDeleted` JSON key as SQL NULL, which caused newly-created
    # runs to disappear from their owner's polling requests and return 404.
    from django.db.models import Q
    from .portal_views import _active_portal_role
    role = _active_portal_role(request)
    scope = ProjectExecution.objects.exclude(activity_kind="grading")
    if not request.user.is_staff:
        if role == 'STUDENT':
            scope = scope.filter(Q(owner=request.user) | Q(student=request.user))
        elif role == 'TEACHER':
            from .views import _teacher_student_ids
            student_ids = _teacher_student_ids(request.user)
            scope = scope.filter(Q(owner=request.user) | Q(owner_id__in=student_ids) | Q(student_id__in=student_ids))
        else:
            scope = scope.filter(owner=request.user)
    try: run = scope.get(pk=run_id)
    except ProjectExecution.DoesNotExist: return JsonResponse({"error": "Project run not found."}, status=404)
    if (run.workspace_state or {}).get('reportDeleted') is True:
        return JsonResponse({"error": "Project run not found."}, status=404)
    if run.owner_id == request.user.pk and run.activity_kind != 'file' and run.status in {'ready','paused'}:
        from .project_sqlplus import touch_project_session
        from django.utils import timezone
        if run.schema_expires_at and run.schema_expires_at > timezone.now() and touch_project_session(run.pk):
            renew_schema(run)
    return JsonResponse(_payload(run))
