# COM7033 Assessment Report

UniSupport: a critical evaluation of a secure student support case-management prototype

This report evaluates the UniSupport prototype as implemented at Git revision `f8ec21e`. The current automated result, recorded on 6 November 2026, is `167 passed in 74.71s`. The earlier Stage 9 result, `152 passed in 61.16s`, is preserved as historical evidence and is not the result of the finished application. The official marking rubric, word limit, and presentation duration were not in the repository. A presentation is required. Its length is unknown. The scenario PDF was not stored in the repository, so its title-page metadata were not re-checked for this final draft. The requirements used here are the scenario facts already established for this coursework: an email and spreadsheet support process; six request categories; case attributes covering identity, course, reference, description, dates, status, internal notes, and assigned staff; student and officer work; administrator oversight of records and users; and five analysis areas covering business requirements, data sensitivity, STRIDE, professional practice, and critical evaluation.

The three architecture diagrams in `docs/diagrams/` were compared with `app/models.py` and the route blueprints. They still describe the roles, the six stored entities, and the trust boundaries. They do not depict page layout. No demonstration screenshot has been captured. Automated tests, a manual browser demonstration, and an independent penetration test are different kinds of evidence. Only the automated suite has been run for the figure above.

## 1. Introduction and university problem context

The university Student Support Service receives Academic, Financial, Wellbeing, Disability, Accommodation, and Other requests by email and tracks them in spreadsheets. That process makes it difficult to know who has seen a request, whether a file belongs to the student who sent it, or what changed after a case was opened. The security problem is not only that the information is sensitive. The same information is copied across inboxes and workbooks without an access boundary or an audit trail.

UniSupport is a local Flask prototype that keeps the request, its evidence, the officer's notes, and the student-officer conversation in one application. A student sees their own cases. An officer sees cases assigned to them. An administrator oversees users, assignment, and the audit log without being shown note or message text. A passing test suite shows that the implemented controls behave as coded in isolated tests. It does not show that the system is ready to store real student records, and it is not a penetration test.

## 2. Business requirements, stakeholders and workflows

Three roles have different work. A student needs to submit a request, see its status, supply evidence, and receive a reply without exposing that request to other students. An assigned officer needs the description, the evidence, a way to change status, a private note, and a way to contact the student. An administrator needs to see whether work is unassigned, to give an active officer a case, to create and disable officer accounts, and to review what changed. The scenario asks for that oversight of records and users. The particular administrator screens, public registration, and the choice of in-app messages rather than email are implementation decisions. They should be judged as design choices, not as wording copied from the scenario.

The workflow is short. The student submits a case in status New, optionally with up to five evidence files in the same submission. Nobody is assigned yet, and the student cannot send a message until an officer is assigned. An administrator, or the local `assign-case` command for a first assignment, gives the case to an active officer. The officer updates the status, adds notes, and exchanges messages. Setting the status to Closed stops new messages. It does not archive, export, or delete the case. Notes and status changes remain available to the assigned officer.

The requirements fall into three groups.

- Explicit scenario requirements: the six categories; the recorded case attributes, including identity, course, reference, description, dates, status, internal notes, and assigned staff; student and officer work; administrator oversight of records and users; and this written analysis.
- Requirements already recorded from the coursework material in this repository: a Python and Flask application using SQLite or MongoDB; authentication and authorisation sufficient to enforce the role split; validation; safer storage of evidence; password hashing; secrets kept out of Git; and an audit trail because the spreadsheet process lacks one.
- Implementation choices: public self-registration for students only; officer and administrator accounts created from the local command line; encrypted in-app messages as the contact channel; separate encryption of staff notes; login throttling; browser response headers; a combined case-and-evidence submission; and the exact administrator pages for users, case metadata, assignment, and a read-only audit viewer.

## 3. Functional and non-functional requirements

The stories below are the behaviour present in the routes, not a backlog of unused features.

- As a student, I register and sign in so that later requests are tied to my account rather than to a typed name.
- As a student, I submit one request with a supported category and a description of 10 to 4000 characters, and I receive a public reference that is not the database's sequential id. I may attach up to five PDF, JPEG, or PNG files with that submission.
- As a student, I list and open only my cases, add further evidence one file at a time, and download those files.
- As a student, I read and send messages once an officer is assigned, and I cannot send one when the case is unassigned or closed. I do not see internal notes.
- As an officer, I see only my assigned cases, change status, add notes, download evidence, and message the student. I cannot open another officer's case by guessing a reference.
- As an administrator, I see counts and safe case metadata, create and enable or disable officer accounts, assign or reassign cases, and read audit events. I cannot deactivate my own administrator account or a student through these screens.

Forged form fields do not change the signed-in user, the sender of a message, or the role of a new officer. The server sets those values.

The non-functional requirements follow from the sensitivity of the work rather than from a performance target. Confidentiality requires that one student cannot read another's case and that staff notes stay off the student page. Integrity requires that a file, a role, and an assignment match what the server accepted, not what the browser claimed. Availability, for this prototype, means one local process on `127.0.0.1`. Accountability requires an audit row for the changes that matter to a later dispute. These are security requirements. They are not service-level targets for a hosted university system.

## 4. Data sensitivity classification

Disclosure does not have the same consequence for every field. Disability, Wellbeing, and Financial categories can reveal a need even before the description is read. That is why category is treated as contextual personal data rather than as a harmless label.

| Data | Where it is stored | Sensitivity | What a disclosure would mean |
| --- | --- | --- | --- |
| Name, email, course, and external id | `users`, and some of these values on administrator pages | Personal | Identifies a student and their course. An email is also an account name. |
| Category | `cases.category` and some audit details | Contextual personal data | Academic is less revealing than Disability, Wellbeing, or Financial, but the category alone can imply a need. |
| Description | `cases.description`, plaintext | Highly sensitive | Can contain health, money, or housing detail in the student's own words. |
| Evidence bytes and original filename | Files in the upload directory, with metadata in `evidence` | Highly sensitive | May be medical, financial, or accommodation documents. |
| Internal notes | `notes.body`, Fernet ciphertext under `NOTES_FERNET_KEY` | Highly sensitive | Staff judgement that the student is not meant to see. |
| Messages | `messages.body`, Fernet ciphertext under `MESSAGES_FERNET_KEY` | Highly sensitive | The support conversation. A separate key limits the effect of losing the note key. |
| Password hashes | `users.password_hash` | Secret | A hash is not the password, but it must not be rendered or logged. |
| `SECRET_KEY` and the two Fernet keys | Environment only, loaded by `app/config.py` | Secret | The session key forges cookies if disclosed. A lost Fernet key makes the matching rows unreadable. |
| Audit action, record id, and details | `audit_logs` | Operational, sometimes personal | Shows who changed a case. Details are limited to a category, a file extension and size, a status change, external ids, or an empty string. |
| IP address | `audit_logs.ip_address` | Personal | Stored for accountability and not shown in the audit viewer. There is no retention limit. |

## 5. Confidentiality, integrity and availability

Confidentiality is enforced mainly by role checks and, for notes and messages, by encryption. Integrity is enforced by hashed passwords, CSRF, server-side field assignment, file-signature checks, and conditional assignment updates. Availability is limited to one local process and one SQLite file. Authentication is the email and password login. Authorisation is the role decorator plus case ownership or assignment. Session control is a 30-minute cookie without a remember-me flag. Encryption is applied to notes and messages only.

The decision to leave descriptions and evidence in plaintext is a residual risk, not an undocumented accident. Encrypting those fields would protect a copied database and upload directory. It would also make ordinary case viewing depend on another key, with no recovery path in this prototype. Section 13 treats that trade-off as acceptable only for fictional coursework data.

The default request cap is one evidence file plus 64 KiB of multipart overhead. Creating a case is the exception: that one POST may carry up to five files, each still limited to 5 MiB, plus the same overhead per file. The later evidence route keeps the smaller cap and accepts one file. A signature check rejects a file whose bytes do not match a PDF, JPEG, or PNG. It does not decide whether the document is appropriate, and it does not detect malware.

## 6. System architecture and trust boundaries

`create_app` builds one Flask application. It refuses to start when `SECRET_KEY` is missing, places a relative SQLite file in the instance directory, and rejects an upload directory inside `app/static` or `app/templates`. Blueprints separate the public pages, authentication, student cases, officer work, dashboards, and administrator work. SQLAlchemy models are `User`, `Case`, `Note`, `Message`, `Evidence`, and `AuditLog`. Templates are rendered on the server and escaped by Jinja. Small local scripts in `app/static/` improve navigation, the new-request file list, and success messages. They are same-origin files. The templates do not use inline scripts, remote fonts, or a content-delivery network. There is no separate front-end application.

Flask and SQLite fit a scoped prototype: the coursework allows either SQLite or MongoDB, the data is relational, and one developer can run the system without another service. That choice does not provide concurrent write throughput, managed backups, or a second instance. SQLite queues writers on this one file. The queue does not make a read-then-write check atomic, so it is not proof that the five-file upload race in section 8 cannot happen. If this process stops, the service stops. The tests use temporary database files so a test run does not write the development database.

Figure 1 shows the implemented local architecture. The source file is `docs/diagrams/system_architecture.mmd`. Browsers reach only the Flask process, on local HTTP. Administrator routes provide oversight of counts, assignment, and audit metadata. They do not receive case descriptions, note plaintext, or message plaintext.

```mermaid
flowchart TB
  subgraph browsers [Browsers]
    student[Student browser]
    officer[Support officer browser]
    admin[Administrator browser]
  end
  flask[Flask application on local HTTP]
  session[Authentication and session]
  access[Role and case checks]
  routes[Routes and business logic]
  oversight[Administrator oversight of counts assignment and audit metadata]
  orm[SQLAlchemy]
  db[(SQLite database)]
  uploads[Private evidence directory]
  notes[Staff note encryption with NOTES_FERNET_KEY]
  messages[Message encryption with MESSAGES_FERNET_KEY]
  env[Environment secret configuration]

  student --> flask
  officer --> flask
  admin --> flask
  flask --> session --> access --> routes
  routes --> oversight
  routes --> orm --> db
  routes --> uploads
  routes -->|"Officer staff notes"| notes
  routes -->|"Student and assigned officer"| messages
  notes --> db
  messages --> db
  env --> flask
```

Figure 1. Implemented local coursework architecture. The three browsers talk only to Flask. Database access and evidence files stay on the server. Notes and messages use different Fernet keys. Administrator oversight does not include confidential case text.

Figure 2 is the stored model from `app/models.py`. The source file is `docs/diagrams/database_erd.mmd`. The public case reference is unique and is not the numeric primary key. Note and message bodies are ciphertext. The case description is plaintext. Evidence bytes are not a database column. They are plaintext files named by `stored_name`.

```mermaid
erDiagram
  User ||--o{ Case : "submits through student_id"
  User |o--o{ Case : "may be assigned through assigned_officer_id"
  Case ||--o{ Note : "contains"
  User ||--o{ Note : "authors"
  Case ||--o{ Message : "contains"
  User ||--o{ Message : "sends"
  Case ||--o{ Evidence : "has metadata for"
  User ||--o{ Evidence : "uploads"
  User |o--o{ AuditLog : "may perform"

  User {
    int id PK
    string external_id UK
    string name
    string email UK
    string course "nullable"
    string role
    string password_hash
    bool active
    datetime created_at
  }
  Case {
    int id PK "internal"
    string reference UK "public 16 hex"
    int student_id FK "required"
    string category
    text description "plaintext"
    string status
    int assigned_officer_id FK "nullable"
    datetime created_at
    datetime updated_at
  }
  Note {
    int id PK
    int case_id FK
    int author_id FK
    text body "Fernet ciphertext"
    datetime created_at
  }
  Message {
    int id PK
    int case_id FK
    int sender_id FK
    text body "Fernet ciphertext"
    datetime created_at
  }
  Evidence {
    int id PK
    int case_id FK
    string stored_name UK "points to a plaintext file"
    string original_name "plaintext"
    int size_bytes
    int uploaded_by_id FK
    datetime created_at
  }
  AuditLog {
    int id PK
    int user_id FK "nullable"
    string action
    string record_type
    string record_id "nullable"
    string ip_address "nullable"
    string details
    datetime created_at
  }
```

Figure 2. Six persisted entities. A case must have a student and may have one assigned officer. Audit events may have no user, which covers local commands that record an action without a signed-in account.

The browser is untrusted. It sends credentials, case text, and files. The Flask process is the trust boundary that checks the session, the role, the case relationship, the CSRF token, and the file bytes before anything is stored. SQLite and the upload directory are trusted only to the extent that the host is trusted. Anyone who can copy those files can read descriptions and evidence. The Fernet keys sit outside the database, in the environment, so a database copy alone does not decrypt notes or messages. A copy of `.env` together with the database does.

A student request flows from the form to a `Case` row, any accepted evidence files, and the matching audit rows in one transaction. A later upload flows to a temporary file, then to a random final name, then to an `Evidence` row. If the database commit fails, the new file is removed. A note or message is encrypted in the Flask process before the row is constructed. That is server-side encryption, not end-to-end encryption: the server sees the plaintext in the request. The database receives ciphertext, or it receives nothing when the key is missing or invalid. Administrator assignment is an `UPDATE` that changes a row only when the officer is still active and the assignee is still the one shown on the form.

Figure 3 places those flows on the trust boundaries. The source file is `docs/diagrams/data_flow_trust_boundaries.mmd`. The browser does not open SQLite or `.env`. The link from the browser to Flask is local HTTP. HTTPS is not configured.

```mermaid
flowchart TB
  subgraph client [Boundary A Untrusted browser]
    browser[Student officer or administrator browser]
  end
  subgraph server [Boundary B Flask application]
    csrf[CSRF input and file checks]
    login[Authentication and password hash check]
    roles[Role ownership and assignment checks]
    noteKey[Encrypt staff note with NOTES_FERNET_KEY]
    messageKey[Encrypt message with MESSAGES_FERNET_KEY]
    auditWrite[Write the audit row with the change]
  end
  subgraph storage [Boundary C Local persistent storage]
    database[(SQLite case description stored as plaintext)]
    files[Evidence files stored as plaintext]
  end
  subgraph secrets [Boundary D Local secret configuration]
    environment[Local environment file SECRET_KEY and two Fernet keys]
  end

  browser -->|"1 Credentials, then case text and files, over local HTTP"| csrf
  csrf --> login
  login -->|"2 Authentication and role checks"| roles
  roles -->|"3 Student support request"| database
  roles -->|"4 Case metadata and plaintext description"| database
  roles -->|"5 Evidence upload and controlled download"| files
  roles -->|"6 Officer status change, plaintext"| database
  roles --> noteKey
  roles --> messageKey
  noteKey -->|"7 Staff note ciphertext"| database
  messageKey -->|"8 Message ciphertext, server-side"| database
  roles -->|"9 Administrator assignment"| database
  roles --> auditWrite
  auditWrite -->|"10 Audit event"| database
  environment -->|"SECRET_KEY signs the session"| login
  environment --> noteKey
  environment --> messageKey
```

Figure 3. Trust boundaries of the local prototype. Controls sit in the Flask process. Descriptions and evidence remain plaintext at rest. Message encryption is not end-to-end.

## 7. STRIDE threat modelling

Microsoft uses STRIDE to group threats into spoofing, tampering, repudiation, information disclosure, denial of service, and elevation of privilege, so that a design review asks a specific question of each component rather than a general question about security (Microsoft, n.d.). The rows below apply those categories to this scenario. Likelihood and impact in the next section use Low, Moderate, and High for this prototype only. They are judgements about one local process, not measurements from an external test.

| Threat | Component | Scenario | Business impact | Mitigation in this prototype | Evidence | Residual risk |
| --- | --- | --- | --- | --- | --- | --- |
| Spoofing | Login, registration, and messages | An attacker uses another person's password, posts a role field to become an officer, or posts another user's id as the message sender. | A case or a message would be attributed to the wrong person. | Registration forces the student role. Passwords are hashed. Login uses one failure message. Inactive users are rejected by login and by the user loader. The message sender is the signed-in user. A posted sender id is ignored. | `app/routes/auth.py`, `app/security.py`, `app/routes/cases.py`, `app/routes/officer.py`, `tests/test_auth.py`, `tests/test_auth_rules.py`, `tests/test_messages.py` | Registration still says when an email is already registered. There is no second factor. |
| Tampering | Cases, uploads, assignment | A student posts another user's id, a file claims to be a PDF, or a second administrator overwrites a new assignment with an old form. | The record or the file would no longer match the real request. | The server sets the case's student and the new officer's role. Uploads must match a PDF, JPEG, or PNG signature. Assignment updates only the expected current assignee and requires one changed row. | `app/routes/cases.py`, `app/files.py`, `app/routes/admin.py`, `tests/test_student_cases.py`, `tests/test_evidence.py`, `tests/test_case_submission.py`, `tests/test_admin.py` | The five-file count is not a database constraint. Two overlapping uploads can both succeed. SQLite queuing writers does not remove that race. |
| Repudiation | Audit log | A user denies changing a status, uploading a file, or assigning a case. | The service could not explain who changed a record. | Those actions write an audit row in the same transaction. The viewer is read-only and hides IP addresses. | `app/audit.py`, `app/routes/admin.py`, `tests/test_admin.py`, `tests/test_evidence.py`, `tests/test_officer_cases.py` | Login, logout, and downloads are not audited. The local `create-officer` and `create-admin` commands do not write audit events. |
| Information disclosure | Cases, notes, messages, evidence | Another student guesses a reference, or a stolen database is opened. | Support details, including disability or financial information, would be exposed. | Other students and unassigned officers receive the same not-found response. Notes and messages are encrypted with different keys and are not rendered as ciphertext. Administrator list queries omit descriptions, note bodies, and message bodies. | `app/access.py`, `app/crypto.py`, `app/message_crypto.py`, `tests/test_student_cases.py`, `tests/test_officer_cases.py`, `tests/test_messages.py`, `tests/test_admin.py` | Descriptions and evidence bytes are plaintext. A student can open their own case by its numeric id. |
| Denial of service | Login, uploads, local process | Repeated login attempts, a very large request, or loss of the one process. | Students could be locked out briefly, or the whole prototype could stop. | Login is limited to 5 per minute per address. Each file is capped at 5 MiB. Most requests use the one-file body cap. Only case creation may carry five files. | `app/routes/auth.py`, `app/config.py`, `app/__init__.py`, `tests/test_auth.py`, `tests/test_evidence.py`, `tests/test_case_submission.py` | The limit lives in process memory. There is no second server. This is availability for a prototype, not a hosted service. |
| Elevation of privilege | Roles and officer status | A student opens an administrator page, or a deactivated officer keeps using an old session. | They would manage other people's cases or accounts. | Role checks run before the view. Officer deactivation is refused for students and administrators. The user loader drops an inactive account on the next request. | `app/access.py`, `app/routes/admin.py`, `tests/test_admin.py`, `tests/test_auth.py` | A case can remain assigned to an officer who is deactivated after the assignment commits. |

The six STRIDE categories are all represented by a scenario-specific abuse, not by a generic web example. Controls in the mitigation column are those the tests exercise. Residual risks are not described as closed.

## 8. Threat-to-control traceability and risk treatment

The scale is qualitative and limited to this prototype. High impact means a support disclosure or a lasting loss of notes. Moderate impact means a wrong assignment, a bypassed file limit, or a gap in accountability. Low impact means a misleading message or a local command inconsistency. Likelihood is higher when the condition can occur in ordinary local use, and lower when it needs a stolen file or a precise race.

| Risk | Likelihood | Impact | Condition | Treatment in this prototype |
| --- | --- | --- | --- | --- |
| Plaintext descriptions | Low | High | Someone copies the SQLite file. Ordinary use through the application still applies the role checks. | Accepted for the prototype. |
| Plaintext evidence, with no malware scan | Low | High | Someone copies the upload directory, or a student uploads a hostile file that passes the signature check. | Accepted. Signature checks and private storage limit path escape. They do not detect malware. |
| Loss of a Fernet key | Low | High | `.env` is replaced or the key value is lost. | Accepted and documented. The application does not invent a replacement key. |
| Five-file limit lost under two overlapping uploads | Low | Low | Two uploads both read a count below five before either commits. Queued SQLite writes do not make that check atomic. | Accepted for the prototype. A deployment would need a constraint or one critical section. |
| Login limit stored in memory | Moderate | Moderate | The process restarts, or more than one process accepts logins. | Accepted locally. A deployment would use a shared limit store. |
| Login, logout, and downloads are not audited | Moderate | Moderate | Those actions occur in ordinary use and leave no audit row. Case changes still do. | Accepted for the prototype. |
| No retention or deletion procedure | Certain | High | Real student records are stored. The missing control already exists. The impact appears when the data are real. | Accepted only for fictional coursework data. It is a deployment blocker for real records. |
| Officer deactivated after assignment | Low | Moderate | Deactivation commits after the assignment statement. | Accepted and documented. The assignment statement itself rechecks that the officer is active. |
| Local HTTP without the Secure cookie or HTTPS | Certain | High | A client reaches the process without HTTPS. On this prototype that client is the local user, because the server listens on 127.0.0.1. | Accepted locally so sign-in works. HTTPS and `SESSION_COOKIE_SECURE=1` are required before a real deployment. |
| Static-analysis evidence is incomplete | Certain | Moderate | Bandit 1.8.6 cannot finish a scan on this Python version. This is a gap in evidence, not a demonstrated defect. | Reported as testing limitation V1. Dependencies were not changed to force a pass. |

The deployment blockers are real student data, missing retention and erasure, unprotected descriptions and evidence, key management, and serving the application over plain HTTP. The other rows are accepted limits of a single-process coursework system. They are not claimed to be harmless in a live service.

Appendix A traces each requirement to the code and the tests. That table is the requirement-to-test record. The STRIDE table above is the threat-to-control record. A control that appears in only one of them is not fully justified.

## 9. Secure development method and history

NIST's Secure Software Development Framework recommends a core set of practices that can be added to an existing life cycle so that producers reduce the number of vulnerabilities, limit the harm of those that remain, and address their causes (Souppaya, Scarfone and Dodson, 2022). This prototype used a reduced form of that idea. Security requirements were stated before each stage, secrets were kept out of Git, each stage was tested before the next, and unresolved risks were written down instead of being closed by altering a scanner. That is not a claim that the project conforms to SP 800-218.

The work was built in small reviewed stages rather than as one release. The local history is the evidence:

- `e415e4c` initialised the repository, ignore rules, and the first document outline.
- `3a2fdb0` recorded the initial project setup.
- `a32a587` added authentication and student case management.
- `f578a4b` added evidence uploads.
- `3082a79` added officer case management.
- `ddb9fc0` added encrypted student-officer messaging.
- `98686d1` added administrator management.
- `404c8e8` added the HTTP response headers.
- `f8ec21e` recorded the interface used for demonstration and the combined case-and-evidence submission.

`docs/DEVELOPMENT_LOG.md` records what each stage implemented and the pytest command that was actually run at that time. Later stages did not rewrite those historical results. Read-only reviews during development are not an external certification. No penetration test, code-signing process, or production change board was used. Maintenance, in this prototype, means keeping the development log accurate, not rotating keys without a recovery plan, and not describing a failed scanner run as a pass.

The OWASP Application Security Verification Standard is a basis for testing technical controls and for judging how much trust a web application deserves (OWASP Foundation, 2025). Version 5.0.0 was published on 30 May 2025. This report uses that purpose as a comparison, not as a score. No ASVS level is claimed, and no numbered requirement from the 5.0.0 text is marked as verified, because this draft did not check the standard clause by clause.

## 10. Implemented security controls

Each control below states the business risk, the implementation, the verification, and the limit that remains. Verification means an automated test in `tests/`, unless the row says otherwise. It does not mean a manual browser demonstration or a penetration test.

| Control | Business risk addressed | Implementation | Verification | Limitation that remains |
| --- | --- | --- | --- | --- |
| Password hashing and policy | A copied account table would otherwise reveal passwords, and a weak password would make spoofing easy. | Werkzeug hashes in `app/models.py`. The policy in `app/security.py` requires 12 characters with upper, lower, digit, and symbol. Web forms and `create-admin` also cap the password at 128 characters. | `tests/test_auth.py`, `tests/test_auth_rules.py` | `create-officer` does not apply the 128-character cap. There is no second factor. |
| Session control | A long-lived or shared browser session would keep a finished support session open. | A 30-minute permanent session, refreshed on use, with no remember-me cookie. The cookie is HttpOnly and SameSite=Lax. | `tests/test_auth.py`, `tests/test_auth_rules.py` | Login does not clear an existing session. The Secure flag stays off on local HTTP. |
| Login message and throttle | Distinct errors would tell an attacker which accounts exist, and an unthrottled form would allow guessing. | One failure message for an unknown email, a wrong password, and an inactive account. Five attempts per minute per address, in memory. | `tests/test_auth.py` | Registration still reveals a duplicate email. The limit is lost on restart and is not shared across processes. |
| CSRF | A signed-in browser could be induced to submit a case, message, note, or assignment. | Flask-WTF on state-changing forms, including logout. | Missing-token tests for authentication, cases, evidence, notes, messages, and administrator actions | A test that omits a token does not prove every future form will include one. |
| Role, ownership, and assignment checks | Another student, or an unassigned officer, could read a disability or financial request. | `role_required` runs before the view. Student and officer access then checks ownership or assignment. Unknown and forbidden cases both return not found. Administrator routes do not load the description, notes, or messages. | `tests/test_student_cases.py`, `tests/test_officer_cases.py`, `tests/test_admin.py`, `tests/test_messages.py` | A student can still open their own case by its numeric id. A deactivated officer can remain the assignee until the case is reassigned. |
| Server-side assignment of identity | A posted user id, role, or sender could falsify the record. | The server sets the student, the officer role, and the message sender. Queries use SQLAlchemy expressions. | Forged-field tests in the student, message, and administrator modules | The tests cover the fields they send. They are not a general proof against every future parameter. |
| Evidence handling | A mislabelled file could be stored in a public directory, or a failed save could leave an orphan file. | Extension and signature checks, a 5 MiB file cap, a random stored name, private storage, and deletion of a new file if the commit fails. Case creation accepts up to five files in one transaction. The later route accepts one. Downloads use an attachment response, `nosniff`, and `Cache-Control: private, no-store`. | `tests/test_evidence.py`, `tests/test_case_submission.py`, `tests/test_security_headers.py` | The bytes are not encrypted. There is no malware scan. The five-file count can be passed by two overlapping uploads. |
| Note and message encryption | A copied database would expose staff judgement and the support conversation. | Fernet encryption before insert, with separate keys. A missing or invalid key stores nothing. A row that cannot be decrypted is shown as unreadable text. | `tests/test_officer_cases.py`, `tests/test_messages.py` | The server sees the plaintext in the request. Descriptions and evidence are not encrypted. There is no key recovery. |
| Conditional assignment and audit | A stale form could overwrite a newer officer, and a later dispute would have no record of the change. | The web assignment updates one row only when the officer is active and the expected assignee is still current. The data change and the audit row commit together. The viewer is read-only and hides IP addresses. | `tests/test_admin.py`, `tests/test_officer_cases.py` | Login, logout, downloads, and the local account-creation commands are not audited. Audit rows have no retention limit. |
| Response headers | A framed page or a sniffed upload could be misused in the browser. | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`. | `tests/test_security_headers.py` | HSTS is not set. The policy was not reviewed in a browser console for this report. |

## 11. Testing and verification

The current automated result is:

```text
.\venv\Scripts\python.exe -m pytest -q
167 passed in 74.71s
```

No failed, skipped, or error count was printed on that summary line. Fixtures point at temporary SQLite files. Tests that write files use a temporary upload directory and check that the project upload directory is unchanged. This figure replaces 152 as the result for the finished application. It does not rewrite the Stage 9 log. A pass is not proof that no vulnerability exists.

The Stage 9 historical result, kept in `docs/DEVELOPMENT_LOG.md` and Appendix B, is `152 passed in 61.16s`. The interface and combined-submission work came after that run. Intermediate log entries record 165, 166, and an earlier 167-pass run of 65.58 seconds. The 74.71-second run is the one this report uses, because it was the full-suite result verified against the finished tree.

The dependency check recorded with Stage 9, and again during the release inspection on 6 November 2026, was `No broken requirements found.` This documentation pass did not repeat that command.

Bandit 1.8.6 did not complete a usable scan. On this Python 3.15 environment it fails inside its own `ast.Num` handling and then skips the application files. There is no Bandit finding count, and this report does not say that Bandit reported zero issues. That gap is testing limitation V1. It is not an application security requirement.

No page was exercised in a browser as evidence for this report. The evidence register in Appendix D remains NOT CAPTURED. No independent penetration test was commissioned. Those absences are stated so that the automated result is not asked to carry evidence it cannot carry.

Representative tests, all present in `tests/`, are:

- `test_student_can_register_and_password_is_hashed` and `test_set_password_stores_a_hash_and_rejects_weak_passwords` for hashing and the password policy.
- `test_login_rate_limit_blocks_repeated_attempts` for throttling.
- `test_csrf_protection_rejects_posts_without_a_token`, plus the missing-token tests for cases, evidence, notes, messages, and administrator actions.
- `test_students_cannot_see_another_students_case` and `test_assigned_officer_sees_only_assigned_cases` for access control.
- `test_valid_pdf_upload_is_private_and_audited`, `test_database_commit_failure_deletes_the_file`, and the combined-submission tests for evidence.
- `test_note_is_encrypted_and_hidden_from_the_student` and `test_message_key_is_separate_and_fail_closed` for encryption.
- `test_stale_same_officer_form_asks_for_refresh` and `test_assignment_commit_failure_rolls_back` for assignment.
- `test_audit_viewer_filters_pages_and_hides_ip_addresses` for the audit viewer.
- `test_login_page_has_security_headers` and `test_evidence_download_keeps_private_cache_headers` for response headers.
- `test_local_http_requests_are_not_redirected_to_https` for the decision not to force HTTPS on the local server.

## 12. Professional ethics and UK data protection

Support data can describe disability, health, money, and housing. The professional duty is to collect less of it, show it to fewer people, and be able to explain who changed it. The prototype follows that duty inside the application by separating roles, hiding notes from students, hiding descriptions from administrator list pages, and recording case changes. It does not follow it for the full life of the data. There is no stated purpose beyond the coursework scenario, no retention period, no erasure function, and no process for a subject-access request.

The Information Commissioner's Office publishes seven data-protection principles for UK GDPR: lawfulness, fairness and transparency; purpose limitation; data minimisation; accuracy; storage limitation; integrity and confidentiality; and accountability (Information Commissioner's Office, n.d.). This prototype is not a compliant university service under those principles. The comparison is an evaluation, not a legal opinion, and this report does not quote the statute.

| Principle | What the prototype does | Why that is not enough |
| --- | --- | --- |
| Lawfulness, fairness and transparency | Access is limited to a role. There is no privacy notice and no recorded lawful basis. | A real service would need both before any student was asked to upload evidence. |
| Purpose limitation | Case data are used to handle that case. | Nothing stops a later operator from reusing the database for another purpose. The application has no purpose record. |
| Data minimisation | Administrator lists omit the description, notes, and messages. | The free-text description and the uploaded file can still contain more than the service needs. The category itself can be sensitive. |
| Accuracy | The student writes the request and the officer can change status. | There is no rectification process and no way for a student to correct a closed record. |
| Storage limitation | Closed is only a status. | Records, files, and audit IP addresses are kept without a limit. This principle is not met. |
| Integrity and confidentiality | Roles, hashing, CSRF, and encryption of notes and messages are implemented and tested. | Descriptions and evidence remain plaintext. Integrity of the file count is not atomic. |
| Accountability | Some changes write an audit row that an administrator can read. | Login, logout, and downloads are absent. There is no data-protection impact assessment and no record of processing. |

Demonstration accounts, case text, and any later screenshots should be fictional. Real evidence files already stored for development must not be opened or included in the submission. Secrets in `.env` must not appear in the report or the repository.

## 13. Residual risk, limitations and critical evaluation

The risks in section 8 remain after 167 passing tests. The application still stores descriptions and evidence in plaintext, does not scan files, can lose notes or messages with a key, can exceed five files under an overlapping upload, limits logins only inside one process, does not audit every security-relevant action, keeps audit data without a retention rule, and can leave a case with an officer who was deactivated after assignment. A student can also request their own case by numeric id. `create-officer` does not apply the 128-character password cap. Bandit did not scan the source. None of these points is presented as a critical defect in a fictional local prototype. Several are blockers before any deployment that holds real student support data.

The evaluation has to separate what the scenario needed from what the prototype chose. The role boundary, the private evidence store, and the audit row written with the change answer the spreadsheet problem directly, and those behaviours are tested. Encryption of notes and messages is a justified extra control because those fields are the ones a student must not see and the ones a copied database would otherwise expose. It is also incomplete: the description, which is often the most sensitive sentence in the case, is left readable. That is the central design weakness. It was accepted so that case viewing would not depend on a third key with no recovery procedure. It would have to be reopened before real data were stored.

In-app messages were chosen instead of email so that contact stays inside the same access check and can be encrypted. The scenario requires the officer to contact the student. The material available here does not require an external mailbox. Closing a case stops new messages. It is not an archive, and it does not meet a storage-limitation duty.

Public registration is convenient for a demonstration and is a larger attack surface than accounts issued by staff. The form cannot choose a role. It still reveals whether an email is registered. Login does not make that distinction. The difference is intentional, and it remains a small information leak.

The header policy matches the current templates and is safe on local HTTP. Turning on HSTS or the Secure cookie flag here would break local sign-in without adding a certificate. That is a development choice, not a claim that HTTP is appropriate in production.

Future work, if the prototype were taken towards a real service, would be ordered by the deployment blockers rather than by interface polish: a retention and erasure design; encryption or equivalent protection for descriptions and evidence, with key backup; malware scanning; an atomic file-count control; HTTPS; a shared login-limit store; audit events for login, logout, and download; removal of numeric case ids from student URLs; and a static-analysis tool that can finish on the language version in use. Those items are recommendations. They are not implemented.

## 14. Conclusion

UniSupport meets the scenario's operational aim inside a local prototype. Students submit and follow their own requests, officers work only on assigned cases and can contact the student, and administrators oversee users, assignment, and an audit log. The sensitive split between student-visible information and staff notes is enforced in the interface and, for notes and messages, at rest. The evidence for those controls is the automated suite of 167 passed tests in 74.71 seconds, read together with the traceability tables. The historical Stage 9 suite of 152 passed tests remains the record of the application before the interface and combined-submission work.

The same system is not a production support service and it is not UK GDPR compliant. Its most important records, the description and the evidence file, remain readable to anyone with the database and the upload directory. It has no retention model, no key recovery, no completed static scan, and no penetration test. Those limits are acceptable only while the data are fictional and the audience is the assessment. They would not be acceptable for the live email-and-spreadsheet problem the scenario describes.

## 15. References

Information Commissioner's Office (n.d.) *A guide to the data protection principles*. Available at: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/data-protection-principles/a-guide-to-the-data-protection-principles/ (Accessed: 6 November 2026).

Leeds Trinity University (n.d.) *COM7033 Student Support Case Management System scenario*. Course material. The PDF was not in this repository when the report was finalised, so title-page metadata were not re-verified.

Microsoft (n.d.) *Threats*. Microsoft Threat Modeling Tool. Available at: https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats (Accessed: 6 November 2026).

OWASP Foundation (2025) *OWASP Application Security Verification Standard*. Version 5.0.0, 30 May. Available at: https://owasp.org/www-project-application-security-verification-standard/ (Accessed: 6 November 2026).

Souppaya, M., Scarfone, K. and Dodson, D. (2022) *Secure Software Development Framework (SSDF) Version 1.1: Recommendations for mitigating the risk of software vulnerabilities*. NIST Special Publication 800-218. Gaithersburg: National Institute of Standards and Technology. Available at: https://doi.org/10.6028/NIST.SP.800-218 (Accessed: 6 November 2026).

## Appendix A. Requirements traceability

Functional requirements are numbered F1 to F9. Security requirements are numbered S1 to S11, then S13. S12 is unused on purpose. An earlier draft had placed Bandit at S12. Bandit is a static-analysis tool, so the incomplete scan is verification limitation V1. S13 was not renumbered. It remains the missing retention, erasure, and archive requirement.

| ID | Requirement and source | Implementation | Tests | Status |
| --- | --- | --- | --- | --- |
| F1 | Student submits and views only their own case. Scenario and coursework record. | `app/routes/cases.py`, `app/access.py` | `tests/test_student_cases.py` | Implemented and tested |
| F2 | Six categories and four statuses. Scenario. | `app/models.py` | `tests/test_student_cases.py`, `tests/test_officer_cases.py` | Implemented and tested |
| F3 | Case attributes: identity, course, reference, category, description, dates, status, notes, assigned staff. Scenario. | `app/models.py` | Student and officer tests display the fields those roles may see. Administrator tests check that descriptions, notes, and message bodies are absent. | Implemented. Description and evidence are plaintext. Administrator screens omit confidential case text. |
| F4 | Student evidence upload, including up to five files with the new request. Coursework record and later design. | `app/files.py`, `app/routes/cases.py` | `tests/test_evidence.py`, `tests/test_case_submission.py` | Implemented and tested. No malware scan. |
| F5 | Officer views assigned cases and updates status. Scenario. | `app/routes/officer.py` | `tests/test_officer_cases.py` | Implemented and tested |
| F6 | Officer contacts the student. Scenario. Chosen design: in-app messages. | `app/routes/cases.py`, `app/routes/officer.py`, `app/message_crypto.py` | `tests/test_messages.py` | Implemented and tested. Email is not implemented. |
| F7 | Internal staff notes. Scenario. | `app/routes/officer.py`, `app/crypto.py` | `tests/test_officer_cases.py` | Implemented, encrypted, and hidden from the student page |
| F8 | Administrator oversight of records and users. Scenario. Exact screens are a design choice. | `app/routes/admin.py`, `app/cli.py` | `tests/test_admin.py` | Implemented and tested. Not a separate archive. |
| F9 | Written analysis of the five scenario areas. Scenario. | This report | Not a software test | Drafted in this document. Rubric, word limit, and presentation duration are unverified. |
| S1 | Password hashing and policy. Needed to enforce accounts. | `app/models.py`, `app/security.py` | `tests/test_auth.py`, `tests/test_auth_rules.py` | Tested |
| S2 | Session control without remember-me. Design of the authentication stage. | `app/security.py`, `app/config.py` | `tests/test_auth.py`, `tests/test_auth_rules.py` | Tested. Login does not clear an existing session. |
| S3 | CSRF on state-changing requests. | `app/extensions.py` and the forms | Auth, case, evidence, note, message, and admin tests | Tested on those posts |
| S4 | Login throttling. Implementation choice. | `app/routes/auth.py` | `tests/test_auth.py` | Tested. Memory store only. |
| S5 | Role and ownership checks. Required to enforce the scenario roles. | `app/access.py` | `tests/test_student_cases.py`, `tests/test_officer_cases.py`, `tests/test_admin.py` | Tested |
| S6 | Parameterised queries and server-side roles. | Route and form modules | Forged-field tests in the student, message, and admin modules | Tested for the forged fields those tests send |
| S7 | Private evidence storage. | `app/files.py` | `tests/test_evidence.py`, `tests/test_case_submission.py` | Tested. Bytes are not encrypted. |
| S8 | Encryption of notes and messages. Implementation choice. | `app/crypto.py`, `app/message_crypto.py` | `tests/test_officer_cases.py`, `tests/test_messages.py` | Tested. Descriptions are not encrypted. |
| S9 | Audit trail. Needed because the spreadsheet process has none. | `app/audit.py`, `app/routes/admin.py` | Admin, evidence, officer, and message tests | Partial. Case changes are tested. Login and downloads are not events. |
| S10 | Conditional assignment. Design of the administrator stage. | `app/routes/admin.py`, `app/cli.py` | `tests/test_admin.py`, `tests/test_officer_cases.py` | Tested. Deactivation after commit remains possible. |
| S11 | Response headers. Implementation choice approved for Stage 9. | `app/__init__.py` | `tests/test_security_headers.py` | Tested. No HSTS on local HTTP. |
| S13 | Retention, erasure, and a separate archive. Not implemented. | No route or command deletes cases or sets a retention date | None | Not implemented. Closed is only a status. |
| V1 | Testing limitation: a completed Bandit scan. This is evidence about the test tools, not an application control. | Bandit 1.8.6 is pinned in `requirements.txt` and did not scan the application on Python 3.15 | The Stage 9 development-log entry records the failed run | Not completed. Not evidence of zero findings. |

## Appendix B. Recorded commands

The current result for the finished application is:

- `.\venv\Scripts\python.exe -m pytest -q` resulted in `167 passed in 74.71s` on 6 November 2026.

The Stage 9 historical result is preserved and was not produced again for this draft:

- `.\venv\Scripts\python.exe -m pytest -q` resulted in `152 passed in 61.16s`.
- `.\venv\Scripts\python.exe -m pip check` resulted in `No broken requirements found.` The same sentence was reported by the release inspection on 6 November 2026. This documentation pass did not run the command again.
- Bandit 1.8.6 did not complete a scan on Python 3.15 because it uses the removed `ast.Num` API and then skips the source files.

## Appendix C. Diagrams

The diagram sources are:

- `docs/diagrams/system_architecture.mmd`, reproduced as Figure 1.
- `docs/diagrams/database_erd.mmd`, reproduced as Figure 2.
- `docs/diagrams/data_flow_trust_boundaries.mmd`, reproduced as Figure 3.

They were checked against the models and routes at revision `f8ec21e`. They describe structure and trust boundaries. They are not interface mock-ups. At the time of this draft they were present in the working tree. Whether they are inside commit `f8ec21e` depends on that commit's file list; the submission checklist should confirm they travel with the report.

## Appendix D. Supporting evidence status

Screenshots are not stated as mandatory in the scenario material available here. They are useful only where a still image shows something the test suite does not: the role-specific screen, the absence of confidential text on an administrator page, and the response headers in a real browser. Until a file exists under `docs/evidence/` and has been checked, it is not evidence. Nothing in this table has been captured.

| Evidence | Planned file | Why it would help | Status |
| --- | --- | --- | --- |
| E01 | `docs/evidence/E01_student_case.png` | Shows the student case attributes. It does not prove that another student is refused access. | NOT CAPTURED |
| E03 | `docs/evidence/E03_officer_case.png` | Shows status update and an internal note for the assigned officer. | NOT CAPTURED |
| E05 | `docs/evidence/E05_admin_assignment.png` | Shows assignment from metadata, without the description. | NOT CAPTURED |
| E06 | `docs/evidence/E06_admin_audit.png` | Shows the read-only audit page and the absence of an IP column. | NOT CAPTURED |
| E07 | `docs/evidence/E07_pytest_results.png` | Must show the terminal line from the run being submitted, not a typed copy of `167 passed in 74.71s`. | NOT CAPTURED |
| E09 | `docs/evidence/E09_security_headers.png` | Shows the four response headers on one document response. Crop any cookie. | NOT CAPTURED |

E02, E04, and E08 remain in `docs/EVIDENCE_REGISTER.md` as optional. E02 and E04 repeat behaviour the tests already cover. E08, a commit list, does not show that a control works. The register's privacy rules still apply to any image that is taken later.
