# Development log

Status values: Pending, In progress, Complete.

A stage is Complete only when its files or behaviour exist in the project. Each stage records the test command and result from the run made in that stage. `docs/ASSESSMENT_REPORT.md` summarises those verified results. It does not replace this log, and a result is not added until the command has been run.

## Stage 0 — Repository hygiene and assessment documents

- Status: Complete
- Date: 2026-11-01
- Done: `.gitignore`, `.env.example`, `README.md`, `docs/ASSESSMENT_REPORT.md`, `docs/DEVELOPMENT_LOG.md`, and the first Git commit of those files.
- Not done in this stage: Flask application code, database, virtual environment, test run.
- GitHub: the GitHub CLI (`gh`) is not installed on this machine, so a remote was not created in this stage. Local Git history is the version-control evidence until a remote is added.
- Notes: `.env.example` contains placeholders only. No secrets were created. No test was run, so no security control is claimed as verified.

## Stage 1 — Flask application skeleton

- Status: Complete for the factory connection done on 2026-11-01
- Done: `create_app()` loads configuration, rejects a missing `SECRET_KEY`, creates the project `instance` directory, and initialises the existing Flask-SQLAlchemy, Flask-Login, CSRF, and Flask-Limiter objects. `GET /` and `GET /health` are unchanged. Dependencies in `requirements.txt` are installed in `venv` (Python 3.15), including `PyYAML==6.0.3` built without the LibYAML extension.
- Not done: login, registration, case pages, and a GitHub remote.
- Tests: run after this change. Command: `.\venv\Scripts\python.exe -m pytest -q`. Result: `5 passed in 0.48s`.

## Stage 2 — SQLite data model

- Status: Complete for model registration and table creation done on 2026-11-01
- Done: the six existing models (`User`, `Case`, `Note`, `Message`, `Evidence`, `AuditLog`) are imported by the factory so SQLAlchemy registers them. `init_db(app)` creates the tables inside an application context and opens the database with `SELECT 1`. `flask --app run init-db` calls that function. A relative SQLite path such as `sqlite:///instance/sscms.db` is stored under the project `instance` directory. Absolute and in-memory URIs are left unchanged.
- Not done: no case-management behaviour, no seed data, and no development database file was created by the test run.
- Tests: the same pytest run created tables in a temporary SQLite file, inserted one user, and checked that the URI was not the development database. Result recorded above: `5 passed in 0.48s`. CSRF, rate limits, and login were not exercised.

## Stage 3 — Authentication and roles

- Status: Parts 1 and 2 complete on 2026-11-01. Case management is not part of this stage.
- Implemented:
  - Part 1 rules remain in place: user loader, role checks, email normalisation, password policy, case-access helper, and the 30-minute session without a remember-me cookie.
  - `GET/POST /register`, `GET/POST /login`, and `POST /logout`.
  - Login and registration forms. Registration collects name, email, course, password, and password confirmation. It has no role field.
  - Placeholder dashboards at `/dashboard/student`, `/dashboard/officer`, and `/dashboard/admin`.
- Tested security controls:
  - Public registration stores a student and ignores a posted `officer` or `admin` role. The password is stored with `User.set_password()` and the plaintext is not in the hash.
  - Duplicate emails are rejected after whitespace and case are normalised. An invalid email, a weak password, and a mismatched confirmation are rejected.
  - Login accepts the normalised email. A wrong password, an unknown email, and an inactive account all return the same message: "Incorrect email or password."
  - Logout is POST-only and requires an authenticated session. `GET /logout` returns 405.
  - Anonymous dashboard requests redirect to `/login` through `auth.login`. A student receives 403 on the officer and admin dashboards. An officer receives 403 on the admin dashboard. An administrator can open the admin dashboard.
  - `POST /login` is limited to 5 attempts per minute per address. The test set the limit to 3 per minute and the fourth attempt returned 429.
  - Posts to login, registration, and logout without a CSRF token return 400. `WTF_CSRF_ENABLED` stays on.
  - A `next` value pointing at another site is ignored. A local path is allowed. Successful login does not set a `remember_token` cookie.
- Inferred: public self-registration is not in the mandatory Moodle list. The registration route creates student accounts only.
- Planned at the end of Stage 3, and done later in Stage 4: student case submission. Still not implemented here: evidence upload, officer notes, in-app messages, a screen for creating officer and administrator accounts, email verification, and the remaining Stage 9 hardening.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `33 passed in 6.32s`. No tests failed or were skipped. The tests used temporary SQLite files. No development database file was created.

## Stage 4 — Student cases

- Status: Complete on 2026-11-01 for student submission, listing, detail, and the student dashboard.
- Implemented:
  - `GET/POST /cases/new` lets a signed-in student submit a request. Category must be one of Academic, Financial, Wellbeing, Disability, Accommodation, or Other. The description must be 10 to 4000 characters after trimming.
  - The case stores the signed-in user's id. Status is `New`. No officer is assigned. `created_at` and `updated_at` are set by the model. A random 16-character reference is the public request id.
  - `GET /cases` lists only that student's cases, newest first, with an empty state.
  - `GET /cases/<case_ref>` shows the student's own case. Another student's reference or internal id, and an unknown id, all return the same 404 page.
  - The student dashboard welcomes the student, links to a new request, and summarises that student's cases. Officer and administrator dashboards are unchanged.
  - Case creation writes an audit row for `case_created` in the same transaction. The audit details store the category, not the description.
- Database change: `cases.reference` was added. It is unique, required, and filled with `secrets.token_hex(8)`. No other table changed.
- Tested security controls:
  - Anonymous requests to submit or view cases redirect to `/login`. An officer receives 403.
  - A posted student id, name, course, status, officer, or reference does not change the saved case. Status stays `New` and the officer stays empty.
  - A student list, dashboard, and detail page show only that student's cases. Swapping the URL id does not reveal another student's description or reference.
  - A staff-note row is not rendered. A description containing a script tag is escaped.
  - `POST /cases/new` without a CSRF token returns 400 and saves nothing. `WTF_CSRF_ENABLED` stays on.
  - Invalid categories, blank descriptions, and 4001-character descriptions are rejected.
- Not implemented in this stage: evidence upload (done in Stage 5), officer case handling, staff-note screens, and messaging.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `49 passed in 10.46s`. No tests failed or were skipped. The tests used temporary SQLite files. No development database file was created.

## Stage 5 — Evidence upload

- Status: Complete on 2026-11-02 for private student upload and download. Officer and administrator HTTP routes are not provided.
- Implemented:
  - `POST /cases/<case_ref>/evidence` accepts one PDF, JPEG, or PNG from the owning student. The form uses CSRF. The browser MIME type is ignored. The extension must match the file signature (`%PDF`, `\xFF\xD8\xFF`, or `\x89PNG`). Empty files are rejected.
  - The stored name is `secrets.token_hex(16)` plus the validated extension. The original filename is cleaned for display only and is never used as a filesystem path.
  - A file is written to a `.partial` name, checked while streaming, then renamed with `os.replace`. A failed check, a database failure, or an audit failure rolls the transaction back and deletes the partial and final files.
  - A case can hold five evidence rows. The count is checked before writing and again after the insert, before commit.
  - `GET /cases/<case_ref>/evidence/<stored_name>` is student-only. The response is an attachment, with a MIME type taken from the extension, `X-Content-Type-Options: nosniff`, and `Cache-Control: private, no-store`.
  - `get_evidence_for_current_user()` follows the existing case policy and also requires the evidence to belong to that case under the exact stored name. The download route still requires the student role, so an officer or administrator receives 403 from the route.
  - The request body limit is 5 MiB plus 64 KiB. The file-byte limit stays 5 MiB and is counted from the stream. `MAX_CONTENT_LENGTH` is not read from the environment. A larger body returns the 413 page.
  - Relative upload paths are resolved from the project root. Absolute paths are kept. A path inside `app/static` or `app/templates` is rejected before the directory is created. The directory is not served as a static URL.
  - A successful upload writes `evidence_uploaded` with the evidence id and `<extension> <size>`. The original filename, file contents, and storage path are not recorded. Downloads are not audited.
  - The student case page lists filename, size, and upload date, offers a download link and a one-file upload form, and says when five files are already stored.
- Database change: none. The existing `Evidence` model is unchanged.
- Tested security controls:
  - Valid PDF, JPEG (`.jpg` and `.jpeg`), and PNG uploads are stored under random names. A download returns the same bytes and the required headers.
  - A claimed MIME type of `text/html` does not change the checks. A bad extension, a signature mismatch, and an empty file are rejected and leave no rows or partial files.
  - A sixth file is rejected in a single sequential session. A request with two file parts, including two files under the same form field, saves neither file. A path-style original name cannot place a file outside the upload directory.
  - A missing CSRF token returns 400. An anonymous request redirects to `/login`. Another student's case and evidence return the same 404 page. Evidence owned by Case A also returns that 404 page when requested through Case B by the same student.
  - Officer and administrator requests to the upload and download routes return 403. An officer who is assigned to the case still receives 403 from the student-only download route.
  - Calling the helper directly allows an assigned officer and an administrator, and refuses an officer who is not assigned.
  - A failed database commit deletes the stored file and does not show the exception text. A body over the configured request limit returns 413. A file at the configured byte limit is accepted, and one extra byte is rejected.
  - Test uploads are written only under an absolute temporary upload directory. A before-and-after snapshot checks that the project `uploads` directory is unchanged, whether or not it already contains files.
  - The audit row contains the extension and size, and not the original filename or file contents.
- Residual risk:
  - A crash after `os.replace` and before the database commit can leave an orphan file. This stage does not add a cleanup job.
  - The five-file limit is enforced by the application, not by a database constraint. Concurrent uploads around that limit were not stress-tested.
  - Evidence is not encrypted at rest, and uploads are not scanned for malware.
- Not implemented: officer or administrator evidence routes, and download audit records.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `72 passed in 18.02s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. `git diff --check` reported no whitespace errors.

## Stage 6 — Officer case handling

- Status: Complete on 2026-11-03 for assigned-case viewing, status updates, encrypted staff notes, and read-only evidence download.
- Implemented:
  - `GET /dashboard/officer` counts the signed-in officer's cases by the four existing statuses and lists the recently updated ones. The officer id comes from the session.
  - `GET /officer/cases` lists only cases assigned to that officer, with reference, category, status, submission date, and last updated date.
  - `GET /officer/cases/<case_ref>` shows the request, student, evidence, status form, and decrypted internal notes. The address must be the 16-character public reference. A short database id is rejected. A 16-digit reference is read as a reference, not as a primary key.
  - `POST /officer/cases/<case_ref>/status` accepts only New, In Progress, Awaiting Student, and Closed. Extra posted fields are ignored. `updated_at` is set in the same transaction as an audit row `status_updated`, whose details are the old and new status only.
  - `POST /officer/cases/<case_ref>/notes` stores Fernet ciphertext from `encrypt_note()`. The author is the signed-in officer. The plaintext is limited to 4000 characters. `note_created` records the note id and empty details. A missing or invalid `NOTES_FERNET_KEY` stores nothing and does not keep plaintext. A note that cannot be decrypted is shown as "This note could not be read."
  - `GET /officer/cases/<case_ref>/evidence/<stored_name>` reuses `get_evidence_for_current_user()` and the existing attachment headers. There is no officer upload route. The student evidence routes are unchanged.
  - `flask create-officer` and `flask assign-case` are local CLI commands. The password is read with `getpass`, not as an argument. Assignment is a conditional update: the officer is stored only when `assigned_officer_id` is null, and the audit row is committed in that same transaction. Zero changed rows rejects the command instead of replacing an existing officer. An inactive or non-officer account is rejected. The assignment audit does not depend on a web session.
- Database change: none. Ciphertext is stored in the existing `notes.body` column.
- Tested security controls:
  - Anonymous officer requests redirect to `/login`. Students and administrators receive 403.
  - An officer sees only assigned cases. An unassigned case and another officer's case stay hidden. The other officer's detail and download requests return the generic 404.
  - A valid status update changes `updated_at` and ignores forged student, officer, category, description, and reference fields. An invalid status or a missing CSRF token changes nothing.
  - A saved note body is ciphertext. The officer page shows the plaintext, escaped. The student case page shows neither the plaintext nor the ciphertext. A note post without CSRF, an empty note, and a 4001-character note save nothing.
  - Opening a case does not change `updated_at`. A status or note post from another officer returns the generic 404 and leaves the case unchanged.
  - A missing key and an invalid key store no note. After the key changes, the old note shows the safe error and a note saved with the new key still appears.
  - An assigned officer can download evidence from the officer route. The same officer still receives 403 from the student evidence route. An unassigned officer receives 404. Evidence from one case cannot be downloaded through another case reference.
  - A failed commit leaves the status, note, and audit rows unchanged, and the exception text is not shown.
  - The CLI tests use a temporary database. Command output does not contain the password or password hash. A duplicate email, a weak password, and a mismatched confirmation create no account. A real unassigned case is not given to a student. A second or competing assignment does not replace the first officer, and only the intended case receives an audit row.
- Residual risk:
  - Changing or losing `NOTES_FERNET_KEY` makes older notes unreadable. The application does not generate a replacement key.
  - Evidence files are still not encrypted, and uploads are still not scanned for malware.
  - A crash after a file rename and before commit can still leave an orphan evidence file.
  - The five-file evidence limit is still an application check, not a database constraint, and was not stress-tested.
  - Officer accounts and case assignment are local CLI actions. There is no administrator screen for them.
- Not implemented: in-app messages, the administrator dashboard, officer evidence upload, and download audit records.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `92 passed in 28.96s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. The new CLI commands were not run against the development database. `git diff --check` reported no whitespace errors.

## Stage 7 — Contact students

- Status: Complete on 2026-11-03 for encrypted in-app messages between a student and the assigned officer.
- Implemented:
  - `POST /cases/<case_ref>/messages` lets the owning student send a message. The address must be the 16-character public reference. A short database id is rejected. The sender is the signed-in student.
  - `POST /officer/cases/<case_ref>/messages` lets the assigned officer reply. Other officers and unassigned cases receive the generic 404. Students and administrators receive 403.
  - The thread is shown on the existing student and officer case pages, ordered by `created_at` and then `id`. A message that cannot be decrypted is shown as "This message could not be read."
  - Message bodies are encrypted with `MESSAGES_FERNET_KEY` before insert. The key is separate from `NOTES_FERNET_KEY`. A missing or invalid key stores nothing. The application still starts and shows the rest of the case.
  - An unassigned case rejects a student message. A Closed case is read-only for both roles. Sending a message does not change the status. Reopening uses the existing status form.
  - A successful send updates `Case.updated_at` and writes `message_created` with an empty details field, in the same transaction. The audit row does not contain the message body or ciphertext.
- Database change: none. Ciphertext is stored in the existing `messages.body` column. The development table had no rows to migrate.
- Tested security controls:
  - A student and the assigned officer can exchange messages. The stored body is Fernet ciphertext. The page shows the decrypted text and does not show the token.
  - Forged sender, case, recipient, officer, status, and timestamp fields are ignored.
  - Empty, whitespace-only, and 4001-character messages are rejected. A short message and a 4000-character message are accepted.
  - A missing CSRF token saves nothing. Anonymous requests redirect to `/login`.
  - Another student, another officer, and an unassigned officer cannot read or send. An administrator receives 403.
  - A numeric case id is rejected on both message posts. A 16-digit public reference works.
  - Script markup is escaped and newlines are preserved. Internal notes stay off the student page.
  - A changed key shows the safe unreadable sentence for the old message and still shows a message saved with the new key. A malformed token does not hide a valid message.
  - A failed commit leaves the message, audit row, and timestamp unchanged, and the exception text is not shown.
- Residual risk:
  - Changing or losing `MESSAGES_FERNET_KEY` makes older messages unreadable. The application does not generate a replacement key.
  - The existing student case page still accepts a short numeric id, so a student who already knows that id can read their own thread there. The new message post does not accept it.
  - A double-click before the redirect can still save two messages. Messages cannot be edited or deleted.
  - Evidence files are still not encrypted, and uploads are still not scanned for malware.
- Not implemented: email, notifications, attachments, live chat, message editing, and the administrator dashboard.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `113 passed in 49.63s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. `git diff --check` reported no whitespace errors.

## Stage 8 — Administrator

- Status: Complete on 2026-11-04 for the inferred administrator screens. The visible Moodle bullets do not list these screens. The truncated administrator list is still the reason they are inferred.
- Implemented:
  - `GET /dashboard/admin` counts students, active officers, cases, unassigned cases, and each of the four statuses with `COUNT` queries. It links the five most recently updated cases by public reference, category, status, and last updated time.
  - `GET /admin/users` lists name, external id, email, role, active flag, and creation date. The role filter accepts only `student`, `officer`, and `admin`. Pages contain 25 accounts. The page number must be from 1 to 10000.
  - `POST /admin/officers` creates an officer. The role and active flag are set on the server. The password uses the existing policy and is limited to 128 characters. A successful create writes `officer_created` with an empty details field in the same transaction.
  - `POST /admin/officers/<external_id>/active` changes only an officer. Students and administrators, including the signed-in administrator, are unchanged. `officer_activated` or `officer_deactivated` is stored with the account change. Assigned cases stay assigned. The user loader already rejects an inactive account on the next request.
  - `GET /admin/cases` lists safe metadata and can filter by the four statuses and by assigned or unassigned. Pages contain 25 cases.
  - `GET` and `POST /admin/cases/<case_ref>/assignment` use the 16-character reference. The update runs only when the officer is still active and the displayed assignee is still current: `assigned_officer_id IS NULL` for an unassigned case, or equal to the expected officer for a reassignment. Exactly one changed row is required. A stale form does not overwrite the newer assignment. Choosing the officer who is already the current assignee makes no change and writes no audit row. A same-officer submission that no longer matches the stored assignee asks for a refresh and does not write. A zero-row update says the case or officer may have changed, without a database error. A successful change updates `assigned_officer_id` and `updated_at`, and writes `case_assigned` with details such as `unassigned -> O-abc` or `O-old -> O-new`. The status is not changed. The page shows only that case's assignment history.
  - `GET /admin/audit` is read-only. It shows timestamp, action, record type, record id, actor external id or System, and details. It hides IP addresses. Actions can be filtered to the known set. Pages contain 25 rows, newest first.
  - `flask --app run create-admin "Name" email@university.example` creates the first administrator locally. The password is prompted twice and is not an argument. The external id starts with `A-`. There is no web route and no default account. Do not put a real password in the command or in Git.
- Database change: none.
- Not shown to administrators: case descriptions, evidence, decrypted notes, decrypted messages, password hashes, encryption keys, and audit IP addresses.
- `flask assign-case` still assigns only an unassigned case.
- Residual risk:
  - SQLite locks one write at a time. If an officer is deactivated after the assignment statement has committed, the case remains assigned to that inactive officer until an administrator reassigns it. The case list shows `(inactive)`.
  - Two officer-creation requests may both pass the initial duplicate-email check. The unique email constraint prevents a second account with the same email from being committed, and the losing request rolls back.
  - Changing or losing either Fernet key still makes the matching notes or messages unreadable. Administrators are not given those values.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `142 passed in 58.13s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. `create-admin` was not run against the development database. `git diff --check` reported no whitespace errors.

## Stage 9 — Security hardening

- Status: Complete on 2026-11-04 for the approved header control only.
- Objective: add browser response headers after the Stage 9 inspection. The inspection found no critical or high defect. The approved item was S9-01, missing security headers. Staff notes were already encrypted in Stage 6, so this stage does not change encryption.
- Risk addressed: a signed-in browser could load the application inside another site's frame, and responses did not tell browsers to avoid content sniffing or to limit where resources and forms may be used.
- Implemented: one `after_request` handler sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`. The policy has no `unsafe-inline` or `unsafe-eval`. Templates use the local stylesheet only, with no inline script, inline style, data URL, or external font. Existing download responses still set `Cache-Control: private, no-store`. Local HTTP is unchanged: HSTS is not set, and `SESSION_COOKIE_SECURE` stays off unless the environment sets it for an HTTPS deployment.
- Files changed: `app/__init__.py`, `tests/test_security_headers.py`, and this log.
- Production: this prototype is for local HTTP. A deployed copy needs HTTPS. Set `SESSION_COOKIE_SECURE=1` only behind HTTPS. Do not turn that flag on for the local HTTP server.
- Remaining low-severity findings, not changed in this stage: registration confirms an existing email; login does not clear the previous session; `create-officer` does not apply the 128-character password cap; a student can open their own case by its numeric id; overlapping uploads can pass the five-file check; failed note decryption keeps the original exception chain.
- Residual risk: case descriptions and evidence bytes are plaintext; evidence is not scanned for malware; losing a Fernet key makes the matching notes or messages unreadable; an officer deactivated after assignment can remain the assignee; login throttling is in memory; audit rows, including IP addresses, are kept without a retention limit. Bandit 1.8.6 cannot complete a scan on this Python version because it uses the removed `ast.Num` API and then skips the source files. That is a scanner limitation, not a clean security scan. Dependencies were not changed to force a Bandit result.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `152 passed in 61.16s`. No tests failed or were skipped. The earlier 142 tests still pass. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. No encryption key was rotated. `.\venv\Scripts\python.exe -m pip check` reported no broken requirements. `git diff --check` reported no whitespace errors.

## Stage 10 — Documentation

- Status: Documentation draft, three Mermaid diagrams, and an evidence register written on 2026-11-04. Screenshots and the final submission are not done.
- Done: `README.md` and `docs/ASSESSMENT_REPORT.md` were rewritten from the implemented application and from the evidence already recorded in this log. The report quotes the Stage 9 result `152 passed in 61.16s` and the `pip check` result `No broken requirements found.` It also records that Bandit 1.8.6 did not complete a scan on Python 3.15. No new test run or static scan was started for this entry. Later the same day, the review corrections were applied and `docs/diagrams/system_architecture.mmd`, `docs/diagrams/database_erd.mmd`, and `docs/diagrams/data_flow_trust_boundaries.mmd` were added. Those diagrams describe the local prototype only. `docs/EVIDENCE_REGISTER.md` then listed the planned screenshots. No image file was created, and the report does not link to one.
- Not done: the screenshot files named in the evidence register, and submission packaging. The official marking rubric, word limit, deadline, and submission instructions were not in the repository and are not assumed.
- Not changed: application code, tests, the database, uploads, and secrets.

## Stage UI-1 — Student interface and combined evidence submission

- Status: Implemented on 2026-11-04. Not committed.
- Done: shared visual system and application shell; guest homepage, sign-in, and registration; student dashboard, request list, combined case-and-evidence form, and case detail. Officer and administrator pages use the same shell and were not redesigned. `POST /cases/new` can store up to five validated files in the same transaction as the case. The standalone evidence route keeps the original one-file request limit.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `165 passed in 69.20s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. No encryption key was rotated.
- Not changed: development database, uploads, secrets, and the Stage 10 documentation other than this entry.

## Stage UI-2 — Interface across every role

- Status: Implemented on 2026-11-04. Not committed.
- Done: the same visual system now covers the public homepage, sign-in, registration, and the student, officer, and administrator workspaces. The homepage uses the local illustration `app/static/images/student-support.svg`. The sign-in page uses the local campus photograph `app/static/images/auth-campus.jpg` behind a navy overlay. Authenticated pages use a navy sidebar with only the routes that exist. Counts on each dashboard come from the signed-in user's authorised records. The administrator category chart uses those category counts. The combined request-and-evidence submission from Stage UI-1 is unchanged. No password reset, remember-me, editable student ID, or separate close-case action was added.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `166 passed in 66.07s`. No tests failed or were skipped. `.\venv\Scripts\python.exe -m pip check` reported `No broken requirements found.` `git diff --check` reported no whitespace errors. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. No encryption key was rotated.
- Not changed: the development database, existing uploads, secrets, and the historical Stage 9 and Stage UI-1 results above. Screenshot files named in `docs/EVIDENCE_REGISTER.md` were not created, and those items remain NOT CAPTURED.

## Stage UI-3 — Request list, form, and case-detail polish

- Status: Implemented on 2026-11-06. Not committed.
- Done: student request rows now lead with a category label such as "Academic support request", keep the full public reference as secondary text, and open through an "Open case" link. The new-request form is centred in the content area, with the heading clear of the sticky bar. The upload control is a drop zone with a real file input; selected files can be listed and removed before submit, and the form still works without JavaScript. Case details use a wider information column whose values wrap. Officer and administrator lists use the same request label. No title column, password reset, or extra route was added.
- Tests: `.\venv\Scripts\python.exe -m pytest -q` resulted in `167 passed in 65.58s`. No tests failed or were skipped. The tests used temporary SQLite files and temporary upload directories. They did not modify `instance/sscms.db` or the project `uploads` directory. No encryption key was rotated.
- Not changed: the development database, existing uploads, secrets, and the historical results recorded above. Evidence-register screenshots remain NOT CAPTURED.

The UI-1, UI-2, and UI-3 entries above said "Not committed" when they were written. Commit `f8ec21e` later recorded that interface work and the combined case-and-evidence submission. Those earlier sentences are left as the contemporary record. They are not edited into a claim that the work was already committed on 4 or 6 November.

## Stage 11 — Final assessment report

- Status: Documentation updated on 2026-11-06. Not committed in this pass.
- Done: `docs/ASSESSMENT_REPORT.md` now evaluates the application at `f8ec21e`. The current automated result used in the report is `167 passed in 74.71s`. The Stage 9 result `152 passed in 61.16s` is kept as history. The report adds Harvard-style references for Microsoft STRIDE guidance, NIST SP 800-218, OWASP ASVS 5.0.0, and the ICO data-protection principles. It states that Bandit 1.8.6 did not complete a scan. The three Mermaid diagrams were checked against the models and routes and were not redrawn. `README.md` and `docs/EVIDENCE_REGISTER.md` now distinguish the current 167-test result from the historical 152-test result. Screenshot items remain NOT CAPTURED.
- Not done: a browser demonstration, a penetration test, a repeated `pip check`, and a completed Bandit scan. The scenario PDF, marking rubric, word limit, and presentation duration were not in the repository.
- Not changed: application code, tests, the database, uploads, secrets, and the historical stage results above.
