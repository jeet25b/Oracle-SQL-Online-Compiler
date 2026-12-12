# Deployment and recovery

For a multi-worker deployment that preserves interactive Oracle sessions, see
`ORACLE_EXECUTION_SERVICE.md`.

The normal Windows launcher remains suitable for the existing local lab setup.
The application does not change its current certificate, port, theme, or account
permissions when production options are added.

## Before an update

1. Run the relevant Python and JavaScript tests and `python manage.py check`.
2. Create an encrypted backup to a private location outside the source repository:
   `python manage.py backup_portal --output C:\PrivateBackups\portal-2026-10-31.backup`
3. Verify it independently with
   `python manage.py backup_portal --verify C:\PrivateBackups\portal-2026-10-31.backup`.
4. Apply reviewed migrations, then restart the workbench during a maintenance
   window after users commit or roll back database work. Live Oracle connections
   are process-local; restarting closes them.
5. Check sign-in, role access, scheduled task visibility, task submission, review,
   saved connection selection, and both color modes. Confirm new assets return 200.

Backups contain portal records (including encrypted credentials) and uploaded
media, encrypted with a key derived from `DJANGO_SECRET_KEY`. They intentionally
exclude active login sessions. Protect the application secret separately; keep
it available to authorized recovery operators. A backup made with a different
secret cannot be decrypted by this command. Oracle practice schema data needs a
separate database backup managed by its database administrator.

`DB_CREDENTIALS_ENCRYPTION_KEY` can be set to a separate private random value
for newly stored Oracle, email, and temporary-schema credentials. Existing
credentials remain readable using `DJANGO_SECRET_KEY` as a fallback. Keep the
original Django secret until those records are re-encrypted; do not rotate it
immediately after setting the new key. For safe dedicated-key rotation, configure
`DB_CREDENTIALS_ENCRYPTION_KEY` as `new-key,old-key`; the first value encrypts
new data and both values can decrypt existing data. Remove old values only after
the credentials have been rewritten, with backups and a recovery rehearsal
available. The backup archive still uses the Django secret independently.

Verification checks integrity, decryption and fixture structure; it does not
prove a full recovery. Regularly rehearse restoration into a separate, empty
database with the same application version and secret: apply migrations, decrypt
the archive in a controlled environment, load `portal.json` using Django's
`loaddata`, restore the `media/` files, then run the workflow checks above. Never
test a restore over the live database. Remove temporary decrypted material after
the rehearsal using the organization's approved data handling procedure.

## Public hosting

Use a maintained production WSGI/ASGI server and HTTPS reverse proxy rather than
the local runner. Preserve the certificate trust and network controls required
by the deployment. Set explicit hosts, a private random secret and `DEBUG=False`.

The optional environment profile `WORKBENCH_DEPLOYMENT=production` requires
those settings, enables HTTPS redirects by default and requires secure cookies.
Keep `SECURE_HSTS_SECONDS=0` until HTTPS and certificate trust have been verified
for every intended client. Increase it deliberately after that validation;
subdomain coverage is separately opt-in. HSTS preload remains off. Do not enable
proxy-header trust unless the proxy strips untrusted incoming headers.

Run `python manage.py check --deploy` with the actual production environment.
Monitor failed requests and backup verification, keep secrets out of logs and
version control, and retain a known-good application version for rollback.

## Source control and exposed credentials

Keep local environment files, TLS private keys, logs, uploaded media, saved SQL,
wallets and backups outside source control. The ignore rules preserve sanitized
`.env.example` files. Inspect examples before publishing; an example filename
does not guarantee that its contents are safe.

Runtime and private files removed from the Git index remain on this workstation.
They will not be supplied by a fresh clone: provision environment configuration,
certificates and wallets privately, and restore media and saved SQL from private
backups when migrating an installation.

Removing a tracked file does not erase earlier commits or revoke a credential.
A TLS private key was previously tracked as
`server.before-ip-regen-20261014.key`. If it was distributed, treat that key as
exposed. Determine which certificate and services use it, generate a replacement
key and certificate, update the configured TLS paths, and verify client trust
and HTTPS during a maintenance window. Revoke the old certificate where the
issuer supports revocation. Review historical logs, uploaded files and saved SQL
for additional sensitive data without copying their contents into reports.

Coordinate any history cleanup with repository owners and collaborators before
rewriting shared history. Clean affected branches, tags and remote copies using
the hosting provider's sensitive-data removal procedure, and have collaborators
replace affected clones. Keep required institutional records in private storage.
Key replacement and shared-history cleanup are separate deployment actions;
source-control exclusions alone do not complete incident remediation.

## Browser project/lab checker runtime

The C and C++ file-check pages use a locally hosted, browser-only Clang/WASI
compiler. The Check action compiles and links without executing the artifact. The Run programs action executes each main definition separately in the browser.
They do not enable the IDE runner, debugger, or automatic assignment judge.

The runtime in `online-oracle-compiler/vendor/clang-wasm/` is
`@live-codes/clang-wasm` version 0.3.0, including its bundled browser toolchain
and packaged assets. Preserve its README and license notices when deploying.
The npm archive was verified against SHA-512 integrity:
`huXYRvmE1hwZfykw71W9/5N0Yz0yFhOPreg5cZaWGp29IY+v4w04vXUpXPPJxUftnNF41DzPG4LgoWGFeSxV9g==`.

Deploy the entire vendor directory, the checker JS/CSS, template and
`native-wasm-worker.js` together. Restart the server after changing public
assets because WhiteNoise indexes files at startup. HTTPS and cross-origin
isolation are required by the checker UI. The first build downloads roughly
29 MB of same-origin runtime assets; subsequent requests can use browser caches.

The checker accepts at most 20 source/header files and 64 KB total source.
Compilation has a browser-worker deadline and can be stopped by terminating the
worker. Its reports are client-generated build checks, not verified grades or
proof of runtime correctness. Native Windows APIs are outside the WASI target.


### Related files and independent programs

Upload source and header files before selecting a primary source. The primary
source dropdown contains uploaded sources only; choose the one containing
`main()`. Related mode compiles and links all uploaded sources together.
Independent mode compiles the selected source with the uploaded headers and
excludes other sources. Select each independent program in turn to check it.
Build mode and primary selection changes invalidate the previous report.
Reports list the files actually included in the build. Check remains compile/link only; Run programs executes each selected main separately in the browser.


Single-file checks select their sole source automatically and disable Build mode
and Primary source. Multiple uploaded files enable both controls when a source
is loaded. The file input supports multiple selection (Ctrl/Shift in Windows)
and additive uploads. UTF-8 `.txt` sources are imported as `.c` or `.cpp` for the
current checker; this does not split a document containing several programs.
Stop is enabled only while checking; Download report requires a completed check.


### Multiple main functions in one file

Use Run programs in selected file to process up to 20 top-level main definitions
in source order. Each build keeps that main and masks the other main definitions
while retaining line numbers, shared includes, declarations and helpers. Comments
and string literals are ignored when identifying main definitions. This is not a
full C/C++ preprocessor: conditional-compilation alternatives, duplicated globals
or helpers, and explanatory prose may need manual cleanup. Files intended as
standalone snippets should contain valid source, not document headings.

Each program compiles in its own worker and runs in a fresh browser WASI instance.
Compilation has a 120-second deadline, execution a 5-second deadline, standard
input a 32-KB limit, and output a 64-KB limit per program. The entered input is
reused independently for each program. Reports record outputs, failures and
execution status separately. Failed or timed-out programs do not block later
programs. Stop terminates the active worker and cancels the remaining queue.
The ordinary Check action retains its compile-only behavior.


Programs to run defaults to Single program; choose its main() from the program
selector (program number and source line). Multiple programs displays a checklist
of discovered definitions, initially all selected. Selected definitions run in
source order. Run is disabled when no definition is selected. Reports retain
the run mode, selected program numbers, and original program numbers for each
result. Changing program selection invalidates the previous report.


### Lab documents with separated examples

When every program is in a separate section delimited by `// =====` comments,
Check and Run isolate the chosen section, including its headers, globals and
trailing helper functions. Source line numbers remain unchanged. Without a
complete set of such separators, only the other main definitions are masked and
shared declarations remain. Check respects the Single/Multiple program choices
when the selected source contains several main definitions; it never executes.
Unsupported `conio.h` produces an explicit Turbo C compatibility error for that
example. Other selected examples continue processing. The original uploaded
source is not modified.


### Interactive input and workspace recovery

Run now pauses on stdin reads after optional initial input is exhausted. The
worker uses shared memory to wait for Send input or End input. Streamed output
is shown while waiting. The main page enforces five seconds of active runtime;
input-wait time is excluded. Stop terminates the worker even during input waits.
Compilation retains its separate deadline. Browser isolation/HTTPS is required.

Workspace contents, settings, program choices, reports and up to ten practice
history entries are stored in localStorage, keyed by signed-in user ID and
language. The native file picker cannot be restored; the app restores the source
contents into its own file list. Refresh stops a running process. Successful
results are preserved; Continue restarts incomplete programs rather than
attempting to serialize a live WebAssembly process. Retry reruns failed/stopped
programs. Source/setting changes invalidate the current report. Storage failures
are shown; users should download reports if storage is unavailable/full.

These are device-local practice records, not server-backed submissions or
trusted teacher grades. Clear source contents and practice history on shared
machines. No trusted grading or server report API is enabled by this change.
The previous static-stdin/refresh-loss limitations are superseded by this section.


### Remembered program input

Initial and interactive input chunks are remembered separately from the loaded
workspace, under the browser account/language storage key. Identity uses SHA-256
of the isolated program source plus uploaded dependency contents; changing only
the primary filename still matches. Changed source/dependencies require new
input. Up to 50 programs and 32 KB of input per program are retained. Explicit
initial input overrides replay for that run; additional reads still pause.
Uncheck Reuse remembered inputs for fresh interactive input. Forget remembered
program inputs removes this memory without removing loaded files or reports.
Inputs remain device-local practice data; do not enter secrets on shared devices.


Browser execution links a small C constructor that makes stdout/stderr unbuffered.
This exposes printf prompts without trailing newlines before waiting for stdin.
Uploaded source remains unchanged; compile-only checks do not include this helper.


The live terminal is nested immediately below the active program in Program progress.
Its read-only output/prompt area stays visible during execution; editable input
controls appear only when the program requests input.
