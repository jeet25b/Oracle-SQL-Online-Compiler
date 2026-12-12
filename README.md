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

Active Oracle connection credentials are held in server memory. Saved account and named-connection passwords are also stored encrypted in the LMS database; protect database backups and the application encryption secret. Browser sessions use HTTP-only cookies, and idle Oracle connections expire after 30 minutes. The LMS requires Oracle; SQLite is not supported. `.sql` files remain isolated by Oracle account, database, and browser workspace in `sql-files/`. The workbench executes statements with the connected Oracle user's database permissions.

The login flow rejects `SYS`, `SYSTEM`, and SYSDBA mode. Configure a dedicated Oracle schema account before using the workbench; the account must have the `CONNECT` and `RESOURCE` roles and no elevated system privileges. Additional roles are accepted only when their granted privileges are not elevated. The app checks role and system privileges at login, blocks administrative SQL commands before execution, and applies a 5-second Oracle call timeout. The app does not create Oracle users or change database grants; have a database administrator provision the restricted account.

Editor statements run with autocommit off. Use the Editor's Commit and Rollback buttons to end the transaction; disconnecting or an idle session expiry closes the connection and rolls back pending DML. SQL*Plus autocommit defaults to off for new browser settings, and its `COMMIT` and `ROLLBACK` commands control its transaction. Oracle DDL can commit implicitly, so rollback cannot undo every kind of statement.

## Credential and execution boundaries

Set `DB_CREDENTIALS_ENCRYPTION_KEY` to a separate private random value to protect newly stored portal credentials. Existing ciphertext remains decryptable with `DJANGO_SECRET_KEY`; keep that secret until every credential has been rewritten. For key rotation, use `new-key,old-key` so the first key encrypts new values and older keys can still decrypt stored values.

C/C++ execution requires Docker Desktop with Linux containers and the configured compiler image. Runs use no container network, a read-only root filesystem, dropped Linux capabilities, no privilege escalation, a non-root user, CPU/memory/PID/file-size limits, and a 64 KiB source/32 KiB input/64 KiB output ceiling. SQL*Plus project checks reject instance and connection-changing commands, run with a restricted project account and a 5-second exchange/200,000-character output limit, and use `shell=False`.

## Development and production

`run_server.py` is a threaded Django WSGI runner intended for this local Windows workstation workflow. For internet-facing production, deploy Django behind a maintained production WSGI/ASGI server and HTTPS reverse proxy, set `DEBUG=False`, use a strong `DJANGO_SECRET_KEY`, configure `DJANGO_ALLOWED_HOSTS`, backups, and review Django's deployment checklist. The previous `server.js` is retained as a source snapshot but is no longer used by the normal startup path. `npm start` and the service launcher start Django.

### Institutional deployment checklist

- **Backups and restore:** identify the configured Django database and media storage. Back up both, since database backups do not contain uploaded classwork/project files. Use the database vendor's consistent backup method, encrypted off-host storage, a documented retention schedule, and periodic restore drills. Take a backup before applying migrations and keep a code rollback path.
- **File retention:** define retention periods for classwork attachments, submissions, project/lab files, SQL history, execution reports, and notifications. The app does not automatically expire every category. Add and validate cleanup jobs only after policy approval, protecting files referenced by active work or required records.
- **Access and privacy:** keep `DEBUG=False`; use a unique secret key; restrict allowed hosts; keep `.env`, database credentials, and TLS private keys out of source control and web roots. Enforce HTTPS and secure cookies, least-privilege database accounts, and role/class authorization on downloads and reports. Serve uploads privately and review file types and size limits.
- **Production server:** use supported, pinned dependencies, a maintained WSGI/ASGI server, and HTTPS reverse proxy with request limits, trusted proxy configuration, static/media separation, log rotation, monitoring, and health checks. Confirm Oracle sandbox isolation and execution-account privileges before using institutional data.
- **Readiness checks:** run Django deployment checks and a security review in a production-like environment. Verify backup restore, mail delivery, monitoring ownership, account lifecycle, audit-log retention, incident response, and deletion procedures before onboarding students.


### Interactive C/C++ debugging (MSYS2)

The C17 and C++20 compiler pages include GDB debugging when
`C_COMPILER_BACKEND=msys2` and `gdb.exe` is installed beside GCC. Install the
matching debugger with `pacman -S --needed mingw-w64-ucrt-x86_64-gdb` in MSYS2.
`C_COMPILER_GDB` optionally overrides the executable path. Restart the server
after changing environment settings or installing the integration.

Choose **Debug** to compile with `-g3 -O0` and pause at `main`. Click the editor
gutter, press F9, or enter comma-separated line numbers to set breakpoints.
Use Continue (F5), Step over (F10), Step into (F11), Step out (Shift+F11), or
Stop (Shift+F5). Select a call-stack frame to inspect its local variables.
Watch values support variable names, members (`point.x`, `ptr->x`) and constant
array indices (`values[0]`); assignments and function calls are disallowed.
Provide all standard input before starting. Source/input editing and normal
Compile & run are locked during a debug session; Stop unlocks them.

There is one session per user, up to three per server process. Each resumed
execution is limited to five seconds; output is limited to 64 KB. Sessions
expire after two minutes without requests or ten minutes total. The page keeps
paused sessions alive while open and makes a best-effort stop request when
leaving. Debugger processes and temporary files are cleaned on completion,
Stop, expiry, and server shutdown. Sessions live in server memory: use the local
threaded server, or sticky routing for deployments with multiple workers.
Restarting the server ends sessions. Docker execution remains available, but
interactive debugging is implemented for the MSYS2 backend only. MSYS2 runs
trusted code with the Windows server account's permissions; it is not a sandbox.

Validation: `python manage.py test workbench.tests_native_debugger
workbench.tests_native_compiler`. Set `RUN_GDB_INTEGRATION=1` to include real
GDB checks. `node tests/native-debugger.browser.cjs` exercises the full workflow
against a short-lived loopback test server with trusted sample C/C++ programs;
it uses the existing `TEMP/portal-ui-validation/playwright-core` installation.


### C/C++ IDE workspace

The compiler pages open a full-window IDE with an activity rail, source explorer,
Monaco file tab, breadcrumbs, cursor position and runner status. File > Open file
imports source; File > Download source exports it. The bottom panel combines input, output and diagnostics in one Console. Drag its separator (or focus the separator
and use arrow keys) to resize it. Ctrl/Command+B toggles the sidebar;
Ctrl/Command+J toggles the bottom panel. View > Focus editor maximizes editing;
Escape restores the layout. Ctrl/Command+Shift+P opens a searchable command
palette. Run and debug keeps breakpoints, watches, variables and the call stack
in the sidebar, with stepping controls over the editor. Light/dark mode and
colors use the portal theme. This is a single-source-file workspace; the bottom
console displays program I/O, rather than a host shell.


### Build profiles, checks and diagnostics

Open **Build > Build settings** (or the standard/profile button beside Run).
The language selector offers C11/C17/C23 or C++14/17/20/23. Profiles are Debug
(`-O0 -g3`), Balanced (`-O1`), Release (`-O2`), Performance (`-O3`) and Small
binary (`-Os`). Standard warnings remain enabled; Strict adds shadow, conversion,
format and undefined-macro warnings. Warnings-as-errors and optimization reports
are optional. Settings are saved per user/language on the current device.
Debug sessions use the selected standard and warning settings, and always force
`-O0 -g3` for predictable stepping, irrespective of the selected release profile.

**Build > Check code** uses `-fsyntax-only` and does not run the program.
**Build > Analyze C** uses `-fanalyzer -c`, also without executing the program;
it requires MSYS2 and is intentionally C-only. C++ uses Check code. Analysis is
bounded by the compiler timeout/output limits and can have false positives and
false negatives. GCC analysis documentation:
https://gcc.gnu.org/onlinedocs/gcc/Static-Analyzer-Options.html

The Diagnostics panel lists clickable compiler errors/warnings and adds editor
markers; editing the source clears stale markers. Raw compiler/runtime messages
remain available below the list. Build command details show the actual allowed
flags. No arbitrary flags, plugin paths, linker commands or shell text are accepted.
Optimization reports appear in the raw compiler messages and vary by program.

The settings dialog displays the actual GCC/G++ version and target. For an
optional version guard, set `C_COMPILER_EXPECTED_VERSION=16.2.0` in `.env` and
restart; normal execution and debugging are unavailable if either compiler differs.
This detects a version mismatch; it does not install or freeze package upgrades.
Sanitizer runtime libraries were not present in the installed MSYS2 toolchain,
so no sanitizer execution option is exposed. Multi-file projects, custom library
linking, CMake and live interactive stdin remain outside this single-file runner.


### Integrated C/C++ console

Input, output and diagnostics share the bottom Console. Enter stdin in its
editable prompt before Run; output and compiler/runtime messages appear together
in the same scrollable transcript. Input and Diagnostics actions focus/scroll to
the corresponding area without hiding the other content. Diagnostic links still
navigate to source lines. Copy console includes input, output, diagnostics and
execution status; Clear console clears results/markers while preserving input.
This combines presentation; stdin is still supplied before execution.


### Live runtime input (MSYS2 on Windows)

Compile & run now launches a real Windows ConPTY terminal rendered by xterm.js.
Click Run first; type directly into the console when scanf/cin or another input
call asks for a value, and press Enter. Multiple prompt/input rounds are supported,
including prompts without newlines. No input is preloaded. Stop run, Ctrl+C, or
Shift+F5 stops a live run; Send EOF supplies Windows console EOF (Ctrl+Z, Enter).
The terminal keeps input echo, output and runtime errors in one transcript.

Install requirements with the same Python used by the server; Windows requires
`pywinpty>=3.1,<4`. Bundled xterm.js 6.0.0 and addon-fit 0.11.0 are served locally
with their licenses in `online-oracle-compiler/vendor/xterm`. Restart the server
and refresh after installing. Live runs currently require MSYS2 on Windows;
Docker still supports the separate batch API and compile-only checks.

Live runs use the existing three compiler slots and one run per user, validate
ownership on each request, and remove temporary files/processes on exit or Stop.
The compile limit is 20 seconds. Waiting for input does not consume the runtime
CPU allowance: live execution has a five-second process CPU limit, five-minute
I/O inactivity limit, ten-minute total session limit, 64 KB terminal output and
32 KB input limit. Closing the page sends a best-effort Stop request. State is
in server memory, so multi-worker deployments require sticky routing.

This live terminal is used by normal Compile & run. GDB debug sessions still use
their separate stepping interface and pre-supplied stdin; they have not been
converted to a live inferior terminal. Check code and Analyze C never execute
programs. Browser validation: `node tests/native-terminal.browser.cjs`.


### Browser-local C/C++ WebAssembly execution

C/C++ IDEs now default to **Browser · this PC**. Clang 22.1.8 and wasm-ld compile
source into WASI WebAssembly inside a dedicated browser worker; the generated
program executes on the same student's PC. MSYS2/MinGW, Python and a local agent
are not required on student PCs. The server serves static files, login and portal
features; it does not compile or execute browser-mode programs. Select
**Server · MSYS2** explicitly to use the existing native runner and GDB.
There is no silent server fallback when browser initialization fails.

Use a current desktop Chrome/Edge/Firefox and a **trusted HTTPS portal URL** on
network PCs. HTTP localhost is suitable for local development only. Browser live
stdin uses SharedArrayBuffer + Atomics.wait in a worker, requiring secure context
and cross-origin isolation. The native IDE and worker receive COOP same-origin /
COEP require-corp; Oracle pages do not. If a reverse proxy serves assets, preserve
these headers, serve `.gz` toolchain files as raw gzip bytes without a second
Content-Encoding decompression, and keep assets on the same origin. An untrusted
self-signed certificate may prevent secure-context features: distribute a trusted
lab certificate through the lab's normal certificate-management process.
`run_server.py` already supports TLS_KEY_FILE / TLS_CERT_FILE. Existing authentication
and compiler access rules continue to govern the IDE page; as with any client-side
code, browser compute itself is not a server-side assessment/security boundary.

The pinned `@live-codes/clang-wasm` 0.3.0 distribution, Clang/LLD, full libc++ and
WASI sysroot are under `online-oracle-compiler/vendor/clang-wasm`. About 28 MB is
fetched on first compilation per browser profile. The worker validates SHA-256
receipts before using assets and caches them in CacheStorage `portal-clang-0.3.0`;
repeat runs use cached compiler assets. Cache eviction/private mode can require
another download. Reserve several hundred MB of RAM per active compiler tab.
This shifts CPU and program-memory load to student PCs; the initial static asset
transfer still consumes server/network bandwidth. Third-party notices and pinned
asset receipts accompany the toolchain.

Run first, then type at prompts. C/C++ prompts without newlines are flushed by an
internal unbuffered-stdio constructor; `#line` preserves original diagnostic line
numbers. Enter submits a line, Backspace edits it, Send EOF ends stdin, and Ctrl+C /
Stop / Shift+F5 terminates the worker. Input is line-oriented, not a general-purpose
OS terminal or raw-keyboard/conio emulator. Limits: 64 KB source/output, 32 KB total
input, 4 KB line, 256 MB guest memory, 60-second compile after load, 5-second execution
segments between stdin reads, 5-minute input wait and 10-minute total session.
Stop always terminates the compiler/guest worker and leaves the editor responsive.

Browser settings map to strict Clang C11/C17/C23 and C++14/17/20/23, O0/O1/O2/O3/Os,
warning levels and warnings-as-errors. Clang optimization remarks replace GCC's
report flag. Check code performs a local compile/link **without executing**.
GCC -fanalyzer and GDB debugging require explicitly selected Server mode; browser
mode never sends those jobs to the server. Windows headers/APIs, native threads,
C++ exceptions and sanitizer execution are not supported by this WASI package.
Some C23/library features are absent; choosing a standard is not a full conformance
claim. Files exist only in an ephemeral in-memory guest filesystem, with no host
filesystem or socket capabilities. This is a single-source-file workspace.

**Oracle:** Oracle SQL/PLSQL still executes against Oracle Database on its database
server. No Oracle-compatible browser database engine is bundled or substituted.
SQLite or another WASM SQL engine would be a separate practice environment and
would not preserve Oracle semantics, schemas or PL/SQL support.

Validation: `node tests/native-wasm.browser.cjs` runs real local C/C++ compiles,
STL, prompted input, diagnostics, Stop and watchdog checks while asserting that
no server compiler/execution POST occurs. Server-specific browser tests explicitly
choose Server mode. Backend tests cover isolation headers and static asset delivery.


### Saving source and responsive console typing

File > Save (Ctrl/Command+S) explicitly stores the current source and debug input
in the existing per-user/per-language browser draft. It does not write to a server
or an arbitrary disk path. File > Save as (Ctrl/Command+Shift+S) downloads main.c or
main.cpp. Automatic saving remains enabled. Edit includes Undo, Redo, Select all,
Find, Replace and Toggle line comment. View includes console focus and word wrap;
Build includes Compile & run and Start debugging, with availability matching the
toolbar.

IDE terminal/editor mutations no longer invoke the dashboard's document-wide
horizontal-scrollbar scanner, tooltip scans or action-message focus scans. Native
Monaco/xterm scrollbars handle their own content. Server stdin replies now deliver
sequence-numbered terminal chunks immediately rather than waiting for the next
poll; chunk sequence numbers prevent duplicate echo when input and polling replies
overlap. Browser-mode input still echoes locally without any network request.
`node tests/native-ux.browser.cjs` measures typing latency and verifies saving.


### Compiler performance and quality audit (22 November 2026)

Browser mode now retains one successfully loaded compiler worker between builds
instead of discarding the toolchain after each Run. Successful builds and ordinary
compiler errors can reuse it; Stop, runtime failures, changing to Server mode,
page exit, or two minutes of idle time release it. Runtime/compile/output/memory
limits still apply to every run. The xterm renderer is reused with one resize
observer. Fast multiline stdin is queued rather than dropped while the worker
consumes an earlier line; EOF follows queued input, and arrow-key escape sequences
are ignored rather than inserted as printable source input.

`node tests/native-quality.browser.cjs` checks cold/warm build timing, compiler
worker reuse, actual __STDC_VERSION__/__cplusplus values at every advertised mode,
C++ STL, real clipboard UTF-8/multiline input, guest memory limits and recovery
after compile errors. It is a capability/regression suite, not an ISO conformance
suite or WCAG certification. Compiler feature status varies by language version:
https://clang.llvm.org/c_status.html and https://clang.llvm.org/cxx_status.html.


### Project files, console docking and fullscreen

Multiple functions in one source file are supported in both runtimes. Browser
mode additionally links source files and headers added through File > New project
file / Add project files (20 files, 64 KB total, simple filenames). Click files in
the explorer to edit. Projects are saved in this browser's storage. The fixed
main.c/main.cpp is the entry source; only one main function is allowed. Server
execution, server checks and GDB remain single-file and explicitly reject a
multi-file project. Browser project diagnostics retain filenames; navigating errors
in another file is not yet implemented.

View > Dock console right / bottom and Hide console control placement. Run while
the console is hidden (including focus mode) opens a separate same-origin console
window; allow popups for the portal. If blocked, the IDE restores its console.
The detached console mirrors the live transcript and forwards keyboard input;
closing it does not terminate the program. Use Stop in the IDE. View > Browser
fullscreen requests actual browser fullscreen; browser permissions and OS policy
control address/taskbar visibility. F11 is the native-browser fallback.

Edit > Copy with syntax colors writes both HTML with colors and plain source text.
Rich-text destinations can preserve colors; pasting into Monaco preserves source
indentation while syntax coloring follows the destination's language/theme.
Format document uses Monaco's formatter only if one is registered; this bundle
does not ship a C/C++ clang-format provider.


### C/C++ Share Code and Remote Code

The IDE's Collaborate menu includes Share Code and Remote Code. Teacher Share Code
opens the existing audience-scoped dashboard, now offering C/C++ alongside SQL.
Copy current source in the IDE and choose its audience/title before publishing.
Students see published examples for their current language using the existing
student/class/lab/all-student audience rules, and can explicitly load an example.
Loading confirms replacement; nothing executes automatically.

Remote Code uses NativeEditorShare records keyed by student and C/C++ language,
independent of Oracle sharing. A student chooses Private, Teacher view or Teacher
edit, applies permission, then sends the current main source. Teachers can select
only students in their existing activity scope, refresh the remote snapshot, and
send edits only with edit permission and a matching revision. Private access is
denied; stale edits return 409. Students review and explicitly load teacher changes.
This is main-source exchange, not realtime multi-file coediting or remote execution.
No polling or source upload occurs merely from opening the compiler; each sync/load
is explicit. Permission remains until the student revokes it. Migration 0093 adds
the independent records and shared-example language choices.


## C/C++ run history

Open **File → Run history** in either native IDE. Completed Browser Compile & Run/Check code attempts and Server interactive runs save account-private project snapshots, settings, status, duration, exit code and diagnostics. Browser program output is saved separately from keyboard echo. Server PTY transcripts are omitted because they mix program output with entered input. Programs may themselves print entered values; those values can still appear in browser output. Debug sessions and server compile-only/analyzer operations are not recorded. Browser results are client reported, not assessment evidence.

History retains the latest 100 entries per account across both languages. Limits are 20 files, 64 KB total source, and 16,384 characters each for output and diagnostics. Default list queries omit source/output blobs; source search is bounded to 100 snapshots. The dialog supports language/status filters, source/results search, JSON download and individual deletion. Restore replaces all current project files and build settings after confirmation, without executing code; use the matching language IDE to restore. Failed saves show a message; they are not automatically retried or retained across page reloads. Closing a page mid-run can leave no completed record.

Apply migrations with `python manage.py migrate`, then restart the project server so its API routes and public asset dictionary reload. Validate with `python manage.py test workbench.tests_native_history workbench.tests_native_selection`; `python tests/native-history-database.py` checks Oracle persistence, privacy and retention inside a rolled-back transaction. `node tests/native-history.browser.cjs` uses the existing local Playwright installation and mocked history transport while compiling real browser C/C++ programs.


### Detached C/C++ console

The popup mirrors raw xterm write/reset/clear operations, with bounded replay for opening or reopening after output has arrived. It loads the terminal library and shared xterm styles in its own authenticated popup document, so rendering runs in the active window. Keyboard input is routed to the active browser or MSYS2 run; automatic terminal device/status replies are excluded from stdin. The popup resizes and follows the portal theme. Validate visible prompts, keyboard input, output, diagnostics and reopening for both installed runners with `node tests/native-popup.browser.cjs`.


### C/C++ view controls

Manual console visibility and dock commands reveal the embedded console without opening a popup. Compile & Run opens a popup when the console is hidden or Focus Editor is active, preserving the chosen layout. Right-dock positioning applies only to a visible embedded panel. Focus Editor remembers whether it entered browser fullscreen; toggling focus does not exit fullscreen that was enabled separately. Browser fullscreen exit synchronizes focus and pressed indicators. Explicit sidebar/console requests reveal those views; diagnostics can switch a completed live console back to its diagnostics panel. `tests/native-views.browser.cjs` exercises these combinations in both language IDEs.


### Native execution audit and submission limit

Migration 0096 adds server-generated `NativeExecutionAudit` metadata for batch/check/analyze, interactive MSYS2 and GDB starts. A row lock on the account serializes a shared 15-accepted-submissions-per-minute limit across C/C++ server endpoints and application processes. Throttled starts return HTTP 429 and do not execute. Polling/input/stop requests are not submission attempts; browser WASM compilation is local and is not throttled by this server mechanism. Records contain language, operation, status and timing, without source or stdin. They have no student edit/delete API. Records older than seven days are pruned when that account next starts a server operation; this is not a scheduled retention job. Interrupted server processes can leave records marked accepted. Audit completion failures are logged without preventing process cleanup.

The execution slot semaphore and terminal/GDB session registries remain process-local. The current single-process threaded launcher is supported; multi-process deployment still needs shared concurrency leases and session routing. MSYS2 executes with the server account's Windows permissions and is for trusted code only. These controls do not make it an untrusted-code sandbox. Docker isolation and browser WASM have separate capabilities; no formal ISO language-conformance, security, accessibility or performance certification is claimed.


## Multi-file C/C++ project/lab checker

Open `/portal/compiler/C/file-check/` or `/portal/compiler/CPP/file-check/`, the native IDE File menu, or the C/C++ links on Project/Lab files and the existing SQL file checker. Authentication and the selected compiler's access checks apply. Select all source/header files for one executable; choose a primary source file and language/warning settings, then Check project. Main functions may live in any selected source filename. Each check compiles all sources and links, never executes the generated program. Reports include settings, source snapshots, file/line diagnostics, status and timing; download them as JSON. Reports are local/client-reported and are not saved server-side, teacher-verified, or automatic grades.

Limits: 20 files, 64 KB total UTF-8 source, simple filenames in one directory, one source language per check; no ZIP extraction, folder trees, CMake projects, native Windows APIs or third-party linking. A header-only library cannot be checked as an executable without a source file/main. Missing main, headers, duplicate definitions and unresolved symbols fail linking/compilation. Runtime behavior is outside this checker. File-set/settings changes discard the warm worker so removed files cannot remain in its virtual filesystem. Unchanged repeated checks can reuse the worker for up to two idle minutes. Stop and compilation/download deadlines terminate it. No MSYS2 installation is needed on network PCs; HTTPS and cross-origin isolation are required.

Checks: `python manage.py test workbench.tests_native_file_checker workbench.tests_native_selection`; `node tests/native-file-checker.browser.cjs` compiles actual C/C++ multi-file projects, tests unresolved/duplicate symbols and syntax diagnostics, verifies an infinite-loop main is not executed, and checks upload validation, report download, cancellation and light/dark/mobile rendering.


## C/C++ predefined tests, assignments and reset (current behavior)

The file checker now has two explicit actions: **Check project** retains local browser compile/link checking; **Run input/output tests** sends the source project and JSON cases to the server WASI judge and executes each case. Cases have `name`, `input`, `expected` and optional `hidden`; checker results include actual stdout/stderr, exit status and pass/fail. Exact comparison normalizes CRLF/CR to LF but preserves spaces and trailing newlines. Token comparison ignores whitespace differences. Program prompts are part of stdout. Each case has equal weight.

Open **C/C++ assignments** from Classwork, the native IDE File menu, Project/Lab files or the checker (`/portal/native-assignments/`). A teacher chooses one of their classes, C/C++ standard, instructions, maximum marks, opening/due dates, output comparison and 1–10 cases. Publishing creates an ordinary Classwork assignment. Students in an active enrolled class upload up to 20 source/header files (64 KB total), select the primary source, and submit. The server uses only the teacher's stored tests/settings, never browser-supplied scores or replacement cases. Hidden cases withhold input, expected output, runtime stdout/stderr and exit code from student responses; teachers see attempt outputs and submitted source files. Do not put credentials or sensitive data in test cases. Students get at most 20 grading/graded attempts per assignment; infrastructure/busy failures do not count. Latest graded attempt updates the existing Classwork submission/gradebook; compiler errors score zero. Submission windows are enforced at start. There is no queue; a busy judge returns 429 and asks for retry. Assignment publication/deletion remains available in Classwork. No assignment-edit form, plagiarism checks, exam proctoring or email notifications are introduced.

The server compiles once using vendored Clang 22.1.8 and runs new virtual WASI instances per case using Node worker threads. It does not compile a Windows executable or expose the service environment/filesystem through WASI. Compilation has a 20-second deadline, each case a 5-second deadline, a 64 KB combined stdout/stderr cap, and a rewritten 256 MB guest-memory maximum; compiler memory also includes toolchain overhead. Python enforces an outer 85-second process deadline. Infrastructure errors preserve the existing grade and return an error. One judge operation per application process is allowed. Existing database-backed 15-submissions/minute/account admission includes verification/grading. Multi-process aggregate concurrency is still not globally enforced. This is not a formally audited hostile-code execution service.

Configure `NATIVE_JUDGE_NODE` to a maintained Node executable. The local installation currently points at the existing runtime executable; update it if that installation moves. `tools/native-judge.cjs` has a SHA-256-pinned Node-only adapter to the private WASI execution function in the vendored 0.3.0 bundle. Toolchain updates intentionally fail closed until the adapter is reviewed and its hash/tests updated. No external runtime network fetch is used by the judge; only vendored compiler assets are read, and the toolchain validates their receipts.

**Selected UBSan trap checks** are now available on input/output verification and as a teacher-controlled assignment policy. Checks cover signed integer overflow, integer division, shift base/exponent, array bounds, alignment and null dereferences. They terminate with a runtime trap on detected undefined behavior; they do not produce full UBSan stack reports or diagnose all memory defects. ASan, heap use-after-free detection, leak detection, TSan and MSan remain unavailable. Sanitizers are optional bug-hunting aids and are not required for ordinary input/output grading. The existing live browser/MSYS2 Run profiles are unchanged; the UBSan option applies to the new server verification/grading path.

**File → Reset to starter code** is available in both native IDEs. It asks before replacing all project files with the language's Hello World starter, clears debug input, immediately saves the replacement draft, retains build settings/history, and never executes code. Reset is blocked during a run/debug session.

Validation: `python manage.py test workbench.tests_native_grading`; `python tests/native-grading-database.py` tests real server C/C++ grading, teacher creation, gradebook, scope/deadlines, hidden redaction, fresh runtimes, timeout/output limits, virtual host-file/environment restrictions and UBSan overflow traps using rolled-back fixtures. Browser checks are `tests/native-verification.browser.cjs`, `tests/native-assignments.browser.cjs`, and the existing native checker suites. Apply migrations 0097–0098 and restart the project service to enable all routes/assets.


The native IDE View menu now uses a single **Toggle Console** command (Ctrl+J). It shows/hides the embedded bottom console. Right/bottom docking menu options are removed. Sidebar tooltips, shortcuts and the command palette use the same console terminology; explicit popup and hidden-run popup behavior remain available.


### Popup rendering latency fix

The detached console now opens `/portal/compiler/console/`, an authenticated isolated page that loads xterm in its own window. Its parser/render/input timers belong to the active popup rather than the background editor. Opener messages accept only the matching popup window and same origin, bound input size and filter terminal protocol replies; output replay and live status updates remain supported. `tests/native-popup-latency.browser.cjs` clamps the editor's short timers to 1500 ms and verifies that popup input echo and results stay under 900 ms for real C/C++ browser execution. This measures display/interaction latency after compilation, not cold toolchain download or build speed. The first browser compilation may still take longer while compiler assets load.



### Concise student console

Native IDE runs show program output and one short completion/error status. Successful-run exit/duration/backend metadata is retained in history rather than repeated as a terminal footer. A visible popup owns the displayed status; the embedded duplicate status strip is hidden until it closes. Compile messages in the terminal use concise file/line error or warning lines; full compiler messages and build flags remain in collapsed diagnostic details. Standard warning mode suppresses C strict-prototype warnings (including the common `int main()` teaching example); Strict enables `-Wstrict-prototypes`. This does not suppress other warnings or compiler errors. Browser compiler load text and the ready indicator are kept short. Test with `tests/native-simple-console.browser.cjs`.


## Manual C/C++ project terminal

The native IDE now opens an interactive **Terminal** by default. Use **View → Open Terminal** to return to its command prompt, **Toggle Terminal / Ctrl+J** to show/hide it, and **Terminal in new window** for popup typing. Code editing remains in Monaco. The terminal compiles and executes in the browser's Clang/WASI workspace, not an OS/server command shell. `gcc`, `g++`, `clang` and `clang++` are familiar aliases for that browser toolchain, not the installed MSYS2 executables.

Examples:

```sh
gcc main.c helper.c -o app -std=c17 -O2 -Wall
./app "hello world" 42

g++ main.cpp helper.cpp -o app -std=c++20 -O0 -g
./app 42

gcc main.c -DVALUE=7 -o app && ./app "argument text"
```

Program arguments are passed to `argc`/`argv`. Input can then be typed at runtime; Ctrl+C/Stop run terminates it and Send EOF closes stdin. Arrow Up/Down recalls the last 100 terminal commands during this page session. `ls`, `pwd`, `cat filename`, `clear`/`cls` and `help` operate on the editor project. Source text is read from current editor models, including unsaved edits; headers are available automatically. Specify source filenames explicitly. Compiling again updates the named in-memory program; it does not execute until `./program` is entered. `&&` executes the next command only after success.

Supported options: `-o name`, the language's supported `-std=...`, `-O0/-O1/-O2/-O3/-Os`, `-Wall`, `-Wextra`, `-pedantic`, `-Werror`, `-Wshadow`, `-Wconversion`, `-Wformat=2`, `-Wundef`, `-g`, `-I.`, and numeric `-DNAME=value` (or bare `-DNAME`). `-g` maps to the bundled Clang frontend's limited debug-info option; it does not provide browser GDB. Arbitrary flags, compiler plugins, pipes, redirection, OS commands, filesystem paths, folder trees and native platform APIs are unavailable. Up to 128 program arguments / 4 KB and 8 chained commands are accepted. Sources retain the 20-file/64-KB project limit.

At most four compiled programs are retained in a worker; builds expire after two idle minutes, on Stop/runtime timeout, or when the workspace file set changes. Recompile after expiry. Running code has the existing per-execution/input/output/guest-memory limits. Terminal command history and manually built programs are not saved to account Run history; the regular Compile & Run workflow retains its history behavior. When Server/MSYS2 execution is selected, normal Run uses that existing runner; opening the manual terminal explicitly selects Browser execution. The manual terminal does not grant any server shell access.

Validation: `node tests/native-shell.browser.cjs` compiles actual multi-file C/C++ code, verifies flags/macros, quoted argv/argc, repeated execution, live stdin, popup keyboard, Ctrl+C, conditional chains, compiler failure and unsupported shell syntax. Existing popup/View/concise-console regressions also cover integration.

The project terminal accepts `./a.exe` as a compatibility alias for the default `a.out` build. `./a.out` continues to work. An explicitly compiled `-o a.exe` takes precedence over the alias. Both names execute the browser WASI artifact, not a Windows executable.

Compile & Run now shares its compiled browser artifact with the manual terminal as `a.out` (`./a.exe` is the compatibility alias unless explicitly built separately). Rerunning uses that saved binary and accepts argv; editing the source does not silently rebuild it. Recompile to include edits. The existing bounded worker/program idle lifetime still applies. `tests/native-shared-build.browser.cjs` verifies both aliases after changing the editor to invalid code, ensuring no recompilation is used.

### Terminal behavior audit

Command editing supports Left/Right, Home/End, Delete/Backspace, Ctrl+A/E/U/K/L and Up/Down history with unfinished-draft restoration. Wrapped and Unicode command lines redraw correctly, and clearing the terminal preserves the current command. Paste one shell command at a time (or use `&&`); multiline program input remains supported. Bracketed-paste markers and navigation escape sequences do not leak into program input.

The four-program cache now keeps the terminal's executable records and worker artifacts synchronized. Execution preserves the invoked name in `argv[0]`, including `./a.exe`, and reports expired builds clearly. Opening or running manual terminal commands is blocked during an active debugger session. Cancellation, timeout, output-limit and failed-build paths return to a usable prompt.

Validation: `node tests/native-terminal-behavior.browser.cjs` exercises cursor editing, wrapped/Unicode lines, history drafts, clear, invalid commands/options/paths, quoted/empty/Unicode arguments, executable names, EOF, runtime multiline input, stale headers, cache eviction/expiry, debugger exclusion, cancellation, execution limits and recovery. Companion shell/shared-build/popup/View/concise-console browser suites cover C and C++ integration.


The View menu groups Workspace, Terminal and Editor actions. Terminal has only Toggle Terminal (Ctrl+J) and Open in New Window. The redundant Open Terminal and Focus terminal input menu rows are removed; Terminal: Open and focus remains available through the command palette.


Updated terminal menu: Show Terminal / Hide Terminal reflects current visibility (Ctrl+J). Move Terminal Right changes to Move Terminal to Bottom after docking; position changes do not change visibility. The manual popup menu option is removed. Running while the terminal is hidden or in editor focus mode opens the automatic program popup.


Compile & Run appends to the existing terminal transcript instead of resetting it, for browser and MSYS2 execution. Earlier commands and output remain in the bounded terminal scrollback; Clear remains an explicit action. The shared-build browser regression verifies transcript retention across manual executions and another toolbar run in C and C++.


Compiler diagnostics now populate markers for matching source/header models, navigate to the corresponding file, and disable stale navigation after source edits. Locations normalize Windows/POSIX paths to workspace filenames; runners retain original project names rather than generating display-only temporary names. Compiler diagnostics use severity colors and a Compiler diagnostics heading; execution uses a Program output boundary. Browser runtime stderr has separate stream metadata and red terminal rendering. MSYS2 ConPTY combines runtime stdout/stderr, while compiler diagnostics remain separate. Tests cover header markers/navigation, path normalization, invalidation and colored diagnostics in both language workspaces.


## Shared UI performance and translation preparation

Dashboard CSS and JavaScript use content fingerprints and immutable cache headers.
Restart the server after asset changes: the public allowlist and fingerprints are
indexed once per process. Keep a release's assets available while draining its
workers. Unversioned asset URLs retain short caching for existing integrations.
The local runner and `oraplay.wsgi:application` serve these through WhiteNoise.
A reverse proxy may serve equivalent fingerprinted paths instead.
Do not apply immutable caching to manually versioned legacy URLs.

English remains the only enabled interface language. Locale middleware, locale
catalog paths, dashboard language/direction attributes, and initial shared form
translation tags are prepared. Add reviewed catalogs, translate the remaining
server and browser strings, and validate layouts before enabling other languages
in `LANGUAGES`. Academic schedules continue to use Asia/Kolkata.

Editor invisible-character overlays update on interaction and resize, with a
one-second value-only fallback for programmatic loads. Hidden tabs skip this
fallback. Notifications skip hidden/offline tabs and overlapping requests, then
refresh when the tab returns. Reduced-motion preferences suppress shared animation.

Validation: `python manage.py test workbench.tests_asset_fingerprints
workbench.tests_asset_caching workbench.tests_static_delivery`. The browser
regression suite is `node tests/quality-improvements.browser.cjs`; install
Playwright or set `PLAYWRIGHT_MODULE` to its module path. Set `CHROME_PATH` to a
locally installed Chrome if Playwright browser binaries are unavailable.

For public hosting, set `DJANGO_CSRF_TRUSTED_ORIGINS` to the exact HTTPS origins
used by clients (comma separated). Leaving it unset preserves workstation defaults.


### Embedded C/C++ program terminal

Compile & run uses one xterm terminal for output and live input. Click the terminal
or Focus terminal, then type at the program prompt. Browser WASI runs use line
input with Enter, Backspace, multiline paste, Ctrl+C to stop and Ctrl+D/Send EOF.
Live browser stdin requires HTTPS and cross-origin isolation. Server PTY runs
forward raw terminal keys in order. The terminal is program I/O, not a host shell.
Debugger stdin remains under Run and debug > Debugger input (before start).
Terminal colors, selection and scrollbars follow the shared light/dark palette.

Local pinned xterm packages and their licenses are in `vendor/xterm` under the
frontend directory. Deploy the native template, scripts, stylesheet and vendor
assets together and restart the server. Regression validation is
`node tests/native-inline-terminal.browser.cjs` with Playwright installed (or
`PLAYWRIGHT_MODULE` set); optional `CHROME_PATH` chooses a local Chrome executable.
The browser portion compiles real C/C++ samples; the server transport portion uses
a simulated PTY endpoint so it does not execute host code.


### C/C++ View and Edit menus

View now provides separate editor and terminal font controls: increase, decrease,
and reset (10–32 px, saved per account/language on this browser). Edit provides
Cut, Copy and Paste for the focused editor or terminal. Editor cut/paste preserves
undo history and honors read-only sessions. If clipboard permission is blocked,
a themed dialog provides manual copy/paste without deleting the source.
Regression coverage: `node tests/native-editor-controls.browser.cjs`.

## Test and daily-task protection

Students must enter fullscreen before working on protected tests and daily tasks. Leaving fullscreen, switching tabs, or leaving the window pauses editing and records a server-persisted incident; overlapping browser events count once. Three incidents trigger submission. Assessment time continues while paused.

Teachers can change **Restrict paste** under Tests → Class mappings and Daily tasks → Tasks. It is enabled by default for existing and new assessments. Turning it off allows student paste and drag/drop; fullscreen, timing, and incident protection remain enabled. Daily-task settings apply to the questions in the same class/lab mapping.

Draft recovery is scoped to the student and attempt. Failed submission remains pending and retries after connectivity returns. At timeout or the incident limit, the server submits eligible progress saved before the cutoff; browser cache cannot override the deadline. Administrators can inspect read-only assessment guard records and audit events.

Apply database migrations before starting updated code. WSGI starts an expiry worker that checks every five seconds. For deployments without that worker, run `python manage.py finalize_assessments` from a scheduled process. Hosted copies require deployment of the updated source and assets. Browser monitoring deters and records violations; it cannot provide tamperproof device lockdown.

## Python browser compiler

The compiler chooser includes Python at `/portal/compiler/PYTHON/`. The locally bundled Pyodide 0.27.7 runtime runs standard-library Python in a dedicated browser worker. `input()` accepts text in the same terminal. Stop or Ctrl+C terminates the worker; runs stop after five minutes and output is limited to 200 KB. Source drafts are saved per user on the device; files can be opened or downloaded as `main.py`. Edit and View menus share the existing clipboard and font controls. HTTPS and cross-origin isolation are required for interactive input. No host Python execution endpoint or third-party package installation is exposed.

The Python workspace uses the C/C++ IDE layout and shared terminal/editor styles. File supports Python projects (up to 20 files, 64 KB total), local Save, Open and Download. View includes sidebar/focus/fullscreen, font sizes and terminal Hide/Bottom/Right. Build provides Run Python, syntax-only checking and a 30-second/1-minute/5-minute run limit. Command search, keyboard shortcuts, local result history and terminal Stop/EOF/Copy/Clear are available. Browser Python has no step debugger or remote collaboration service; those limitations are labelled in the menus.

## Python notebook mode

Open Python and choose **Notebook** in the top bar. Code cells share a persistent browser Python runtime; text cells support headings, lists, bold text and code blocks. Run cells individually with Ctrl+Enter or use Shift+Enter to run and select the next cell. Run all executes from top to bottom and stops at an error. Move, duplicate or delete cells; inspect variables and clear output as needed.

NumPy, pandas and Matplotlib are bundled locally and load when imported. DataFrames display as tables; Matplotlib figures appear inline. Use `display(value)` for additional results. Files can be uploaded into the runtime (10 MB per file, 20 MB per upload batch) and generated files can be downloaded from the sidebar. Runtime files and Python variables disappear after restarting, stopping a running cell, or refreshing the page. Stop terminates the runtime so an infinite loop cannot leave the page blocked. Cells have a five-minute limit and a 2 MB output limit.

Notebook source and supported output are saved per user on the device. Download `.ipynb` for a portable notebook or `.py` for a script. Version 4 `.ipynb` files can be imported (up to 100 cells, 64 KB per cell, 512 KB total source, 5 MB file). Imported code is never run automatically and imported outputs are omitted. Rich generated HTML is confined to a sandboxed viewer; Markdown does not run embedded HTML or scripts. Download important files and notebooks before clearing browser storage.

Notebook mode uses a browser CPU runtime. It does not provide Google Drive mounting, Google authentication, live collaboration, GPUs/TPUs, system shell commands, Google Colab-specific Python modules, or arbitrary pip installation. Use the downloaded notebook in Google Colab/Jupyter when those capabilities are needed. Package versions and upstream checksums are recorded in `online-oracle-compiler/vendor/pyodide/NOTEBOOK-PACKAGES.json`; package licenses are included in their bundled wheels.

## Topic-wise Smart Practice (C and Python)

Open **Smart Practice** in the teacher/student sidebar or `/portal/smart-practice/`. Teachers create class-scoped questions with a topic, order, previous-concept notes, read-only prefix/suffix, editable starter, up to three progressive hints and 1–5 input/output checks. C and Python loop templates fill a working scaffold; choose a class, review/edit the question and publish it. Students see only published questions for their active enrolled classes. Teachers can edit their own questions in their allocated classes; edits create a new revision so older drafts and passing results cannot count for a revised question.

Students edit only the separate middle Monaco editor. Prefix/suffix remain visible as read-only code panels; the complete program preview is also read-only. Logic autosaves to the account, with per-user/question/revision device recovery for interrupted connections. Check solution (Ctrl+Enter) reconstructs the program on the server from the saved prefix, submitted logic and saved suffix. Client prefixes, suffixes, expected outputs and grades are not accepted. Save logic uses Ctrl+S. Public cases show expected/actual output and diagnostics; private-case details stay server-side. The next question follows practice order within the same class and language. Practice results and attempt history are separate from assessment marks.

The independent checker uses Node.js, pinned Playwright Core (`npm ci --prefix tools/smart-practice-runtime --ignore-scripts`) and installed Google Chrome. `SMART_PRACTICE_CHROME` can identify another supported Chrome executable. It runs C via the existing bundled Clang/WASI worker and Python via bundled Pyodide, using a fresh sandboxed browser context/worker per case. Student programs never run as host Python or native host executables. Only approved local runtime assets are provided to the checker; external HTTP requests, WebSockets, service workers and browser downloads are blocked. Portal database credentials are not passed to the checker process. Node/Chrome must run under a normal service account that supports Chrome sandboxing; unavailable dependencies fail closed and keep the draft saved.

Limits: 32 KB editable logic, 64 KB complete program, 4 KB input and 8 KB expected output per case, five cases, 64 KB runtime output, 10-second case deadline and 65-second subprocess deadline. One check runs at a time per web process; a busy checker returns a retry message. Per-user admission prevents overlapping checks. The checker supports basic C17 and standard-library Python practice; Python notebook packages and interactive prompts belong to the existing compiler/notebook workspaces. Practice input comes from teacher-authored cases.

Migration `0095_smart_practice` adds only question, progress and attempt tables. Existing compiler, notebook, test and daily-task data/settings are preserved. Focused tests: `workbench.tests_smart_practice`; set `SMART_PRACTICE_REAL_CHECKS=1` to include real C/Python API checks. Browser checks are in `tests/smart-practice.browser.cjs` and use isolated rendered fixtures, never production student records.

### C++, SQL and PL/SQL Smart Practice

Smart Practice now supports C, C++20, Python, Oracle SQL and Oracle PL/SQL. Teachers can select the language and use the new C++ loop, SQL filter and PL/SQL cursor templates. Existing C/Python questions, drafts and results remain unchanged. Migration `0096_smart_practice_oracle` adds the optional `setup_sql` field and extends language/comparison choices.

For SQL/PLSQL questions, **Oracle setup: tables and sample data** contains CREATE TABLE and INSERT statements (up to 50 statements / 32 KB). Setup and prefix/suffix are shown read-only to students. Before each case, the configured project sandbox broker creates a new restricted schema and loads this setup, then the checker runs the backend-assembled student query/block. Schemas are closed and removed in `finally`; failed cleanup is retained for the existing lease reaper. Other project/assessment schemas and personal Oracle sessions are not reused or reset.

Oracle case input is a JSON object of named scalar binds, e.g. `{"minimum":80}` or `{"max_n":3}`. Setup uses literal sample data; binds are passed as driver parameters to the query/block. SQL runs one SELECT/WITH query and compares a JSON array of result rows, e.g. `[["Asha",85],["Zoya",92]]`. Use **Exact output / ordered SQL rows** when order matters, or **SQL rows (ignore order)** for multiset comparison (duplicate counts preserved). JSON scalar types are preserved; JSON number 1 and 1.0 compare equally. PL/SQL runs one anonymous DECLARE/BEGIN block and compares bounded DBMS_OUTPUT text. Declarations and output can be entirely in read-only prefix/suffix.

This initial Oracle practice mode supports local table queries and basic anonymous PL/SQL (including cursor loops, conditions and exceptions). Administrative/client commands, stored-program DDL, dynamic SQL, schema-qualified tables, database links, dictionary views and arbitrary package calls are blocked. DBMS_OUTPUT.PUT/PUT_LINE/NEW_LINE are available; its buffer is enabled by the checker. It does not use SQL*Plus HOST, substitution scripts or the student's Oracle password. The Oracle project sandbox must already be configured with the schema broker; unavailable provisioning fails closed while retaining the draft.

Oracle limits include a 32 KB complete query/block, 200 result rows / 100 columns, 64 KB output and 1,000 DBMS_OUTPUT lines. Driver calls are capped at 10 seconds and share a cumulative execution deadline. Native C++ uses the same sandboxed Clang/WASI checker as C. Tests: `workbench.tests_smart_practice_oracle` and `tests/smart-practice-languages.browser.cjs` cover language authoring, read-only code, bind contracts, comparison, cleanup and both themes.
