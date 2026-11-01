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

- Status: Pending
- Scope: application factory, configuration from environment variables, dependency list, a page that shows the process starts.
- Tests: not written and not run.

## Stage 2 — SQLite data model

- Status: Pending
- Scope: users, cases, notes, messages, evidence metadata, and audit log. The database file stays out of Git.
- Tests: not written and not run.

## Stage 3 — Authentication and roles

- Status: Pending
- Scope: login, logout, password hashing, and role checks. Mandatory for enforcing student and officer access. Public self-registration remains inferred.
- Tests: not written and not run.

## Stage 4 — Student cases

- Status: Pending
- Scope: mandatory student actions to submit a request, view only their own cases, and view status.
- Tests: not written and not run.

## Stage 5 — Evidence upload

- Status: Pending
- Scope: mandatory upload of supporting evidence, stored outside the web root, with type and size checks.
- Tests: not written and not run.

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
- Scope: CSRF, cookie flags, response headers, login rate limiting, and protection of staff notes. Each control stays “implemented” until a test for it has been run.
- Tests: not written and not run.

## Stage 10 — Testing evidence

- Status: Pending
- Scope: run the test suite and a static security scan, then copy the real output into the assessment report.
- Tests: not run.
