# Oracle SQL Workbench

This Django application serves the Oracle SQL*Plus-style compiler and editor. `/online-compiler` opens compiler selection; `/oraclesql/` remains available as a legacy alias. The `/api/*` endpoints handle Oracle connections, SQL execution, object browsing, and saved SQL files.

## Start on Windows

1. Create or activate a Python virtual environment.
2. Install dependencies: `python -m pip install -r requirements.txt`.
3. Configure `.env` with `HOST`, `PORT`, `TLS_KEY_FILE`, and `TLS_CERT_FILE` if you need HTTPS/network access. Without TLS the server only binds to loopback.
4. Start the app: `python run_server.py` (or `npm start` if you prefer the existing service shortcut).

The Windows service launcher opens `https://JEET-PC:3000/online-compiler`. Trust the configured certificate on each client. Do not expose the development WSGI server directly to the public internet.

## General LMS classwork

Use **Classwork** for class-scoped materials, general assignments, and quizzes. Each item has one class, topic, publication state, optional opening and due dates, and (for graded work) a maximum score. SQL daily tasks and SQL tests remain available and appear beside general assignments in the teacher gradebook; they keep their SQL sandbox and grading behavior.

Students can use **Classwork** and the dashboard overview to see upcoming, overdue, submitted, graded, and revision-needed work across enrolled classes. Teachers can use **Work calendar** for due dates and **Gradebook** for scores, status, late flags, feedback, class filtering, and CSV export. Classwork discussions are attached to assignments, quizzes, and shared project/lab files. Notifications are in-app and link to the related portal area.

General classwork quizzes currently support automatically graded multiple choice and teacher-reviewed short answers. Bulk review applies one score and feedback message to selected submissions for one item; use individual review when scores differ. Notifications are polled by the browser; email and push notifications are not configured. Existing timetable and attendance features remain separate portal functions.

## Server outage email alerts

`run_server.py` starts a small local watchdog that checks the server health endpoint and samples resource usage every 15 seconds. It emails `SERVER_CRASH_REPORT_EMAIL` after an unexpected process exit or three consecutive failed health checks. Reports include the detection time, process ID, concise failure description, system and workbench process CPU/RAM usage, and free disk space; application logs are not attached. Resource readings are periodic samples, so short spikes between samples may not appear. Intentional stops through the Windows service script do not trigger an alert. Email delivery uses the Gmail sender configured in Admin, so that account must have a login email, sender email, and app password configured. The watchdog writes delivery failures to `server-monitor.log`.

## Oracle SQL workbench

Oracle credentials remain in server memory for the active browser session, use an HTTP-only session cookie, and expire idle Oracle sessions after 30 minutes. `.sql` files remain isolated by Oracle account, database, and browser workspace in `sql-files/`. The workbench executes statements with the connected Oracle user's database permissions.

The login flow rejects `SYS`, `SYSTEM`, and SYSDBA mode. Configure a dedicated Oracle schema account before using the workbench; the account must have the `CONNECT` and `RESOURCE` roles and no elevated system privileges. Additional roles are accepted only when their granted privileges are not elevated. The app checks role and system privileges at login, blocks administrative SQL commands before execution, and applies a 5-second Oracle call timeout. The app does not create Oracle users or change database grants; have a database administrator provision the restricted account.

Editor statements run with autocommit off. Use the Editor's Commit and Rollback buttons to end the transaction; disconnecting or an idle session expiry closes the connection and rolls back pending DML. SQL*Plus autocommit defaults to off for new browser settings, and its `COMMIT` and `ROLLBACK` commands control its transaction. Oracle DDL can commit implicitly, so rollback cannot undo every kind of statement.

## Development and production

`run_server.py` is a threaded Django WSGI runner intended for this local Windows workstation workflow. For internet-facing production, deploy Django behind a maintained production WSGI/ASGI server and HTTPS reverse proxy, set `DEBUG=False`, use a strong `DJANGO_SECRET_KEY`, configure `DJANGO_ALLOWED_HOSTS`, backups, and review Django's deployment checklist. The previous `server.js` is retained as a source snapshot but is no longer used by the normal startup path. `npm start` and the service launcher start Django.

### Institutional deployment checklist

- **Backups and restore:** identify the configured Django database and media storage. Back up both, since database backups do not contain uploaded classwork/project files. Use the database vendor's consistent backup method, encrypted off-host storage, a documented retention schedule, and periodic restore drills. Take a backup before applying migrations and keep a code rollback path.
- **File retention:** define retention periods for classwork attachments, submissions, project/lab files, SQL history, execution reports, and notifications. The app does not automatically expire every category. Add and validate cleanup jobs only after policy approval, protecting files referenced by active work or required records.
- **Access and privacy:** keep `DEBUG=False`; use a unique secret key; restrict allowed hosts; keep `.env`, database credentials, and TLS private keys out of source control and web roots. Enforce HTTPS and secure cookies, least-privilege database accounts, and role/class authorization on downloads and reports. Serve uploads privately and review file types and size limits.
- **Production server:** use supported, pinned dependencies, a maintained WSGI/ASGI server, and HTTPS reverse proxy with request limits, trusted proxy configuration, static/media separation, log rotation, monitoring, and health checks. Confirm Oracle sandbox isolation and execution-account privileges before using institutional data.
- **Readiness checks:** run Django deployment checks and a security review in a production-like environment. Verify backup restore, mail delivery, monitoring ownership, account lifecycle, audit-log retention, incident response, and deletion procedures before onboarding students.
