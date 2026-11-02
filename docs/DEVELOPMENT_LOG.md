# Development log

Status values: Pending, In progress, Complete.

Nothing in this log is a test result. A stage is Complete only when its files or behaviour exist in the project. Testing claims are added only after a command has been run, and only in `docs/ASSESSMENT_REPORT.md`.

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

- Status: Pending
- Scope: mandatory officer actions to view assigned cases, update status, and add staff notes that students cannot see.
- Tests: not written and not run.

## Stage 7 — Contact students

- Status: Pending
- Scope: mandatory officer action “contact students”, planned as in-app messages rather than email.
- Tests: not written and not run.

## Stage 8 — Administrator

- Status: Pending
- Scope: inferred only. User and role management, case assignment, and audit-log view, unless the remaining Moodle administrator list confirms them.
- Tests: not written and not run.

## Stage 9 — Security hardening

- Status: Pending
- Scope: response headers and protection of staff notes. Login rate limiting, CSRF on the authentication forms, and the session cookie flags were implemented and tested in Stage 3. Each remaining control stays “implemented” until a test for it has been run.
- Tests: not written and not run for the remaining controls.

## Stage 10 — Testing evidence

- Status: Pending
- Scope: run the test suite and a static security scan, then copy the real output into the assessment report.
- Tests: not run.
