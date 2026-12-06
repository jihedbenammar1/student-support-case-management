# Evidence register

This register plans the Stage 10C demonstration files. It is not evidence that those files exist.

Every screenshot below is **NOT CAPTURED**. A planned filename does not show that a requirement was demonstrated. The assessment report must not link to an image until the file is present under `docs/evidence/` and the image has been checked against this register.

No image file was created with this register. `docs/evidence/` is not part of the repository yet.

The application address for browser evidence is `http://127.0.0.1:5000`. Use fictional accounts and fictional case text that are already available for this prototype. This stage does not create users, cases, or uploads. Do not open `.env`. Do not photograph a password, a Fernet key, a session cookie, or the contents of an evidence file. Crop any password manager prompt and any other browser tab.

The current verified full-suite result is `167 passed in 74.71s`, recorded on 6 November 2026. The Stage 9 result `152 passed in 61.16s` is historical and must not be presented as the result for the finished application. Do not type either sentence into a screenshot. If the command is run again, the image and any later report text must show the output of that run.

## Register

| Evidence ID | Screenshot filename | Purpose | Related requirement | Relevant implementation | Relevant tests | Status | Privacy precautions |
| --- | --- | --- | --- | --- | --- | --- | --- |
| E01 | `docs/evidence/E01_student_case.png` | Show a student view of an authorised case: public reference, category, status, dates, course, and description. | F1, F3, S5 | `app/routes/cases.py`, `app/templates/cases/detail.html` | `tests/test_student_cases.py` | NOT CAPTURED | Fictional case only. Crop messages and the evidence file link if they are not part of this shot. No password and no `.env`. |
| E02 | `docs/evidence/E02_evidence_upload.png` | Show the student evidence control and the stored file's original name, without opening the file. | F4, S7 | `app/routes/cases.py`, `app/files.py`, `app/templates/cases/detail.html` | `tests/test_evidence.py` | NOT CAPTURED | Do not open or preview the PDF, JPEG, or PNG. A fictional filename is enough. |
| E03 | `docs/evidence/E03_officer_case.png` | Show an assigned officer's case, including status update and internal notes. | F5, F7, S5, S8 | `app/routes/officer.py`, `app/crypto.py`, `app/templates/officer/detail.html` | `tests/test_officer_cases.py` | NOT CAPTURED | Fictional note text only. Crop the message thread if E04 will show it. No evidence-file preview. |
| E04 | `docs/evidence/E04_messaging.png` | Show an in-app message between the student and the assigned officer. | F6, S8 | `app/routes/cases.py`, `app/routes/officer.py`, `app/message_crypto.py` | `tests/test_messages.py` | NOT CAPTURED | Fictional message text only. This view is decrypted in the browser. It does not prove end-to-end encryption. |
| E05 | `docs/evidence/E05_admin_assignment.png` | Show administrator assignment using case metadata and an active officer. | F8, S10 | `app/routes/admin.py`, `app/templates/admin/assignment.html` | `tests/test_admin.py` | NOT CAPTURED | This page has no description, note, or message body. Do not open another admin page that contains a password field. |
| E06 | `docs/evidence/E06_admin_audit.png` | Show the read-only audit viewer with action, actor, record, and details. | F8, S9 | `app/routes/admin.py`, `app/audit.py`, `app/templates/admin/audit.html` | `tests/test_admin.py`, `tests/test_evidence.py`, `tests/test_officer_cases.py` | NOT CAPTURED | The page does not show IP addresses. Do not query the database to add them. Details must stay within fictional records. |
| E07 | `docs/evidence/E07_pytest_results.png` | Show the actual isolated pytest summary. | Section 11 and Appendix B | Test suite under `tests/` | The run that is photographed | NOT CAPTURED | Run `.\venv\Scripts\python.exe -m pytest -q` from the project directory. Photograph that output only. |
| E08 | `docs/evidence/E08_git_history.png` | Show recent commit subjects as a record of iterative development. | Section 9 | Git history of this repository | Not a security test | NOT CAPTURED | Run `git log --oneline -10`. Commit subjects are enough. This does not prove that a control works. |
| E09 | `docs/evidence/E09_security_headers.png` | Show the four response headers on one document response. | S11 | `app/__init__.py` | `tests/test_security_headers.py` | NOT CAPTURED | Crop `Set-Cookie` and any cookie value. Do not change the Content-Security-Policy. Record any console CSP warning with its resource URL before judging it. |

## Capture order

Use one fictional case that the student owns and an officer can already open. Sign in at `http://127.0.0.1:5000/login`. Leave the password out of every image.

1. E01, then E02, on the student case page.
2. E05, from the administrator case list into that case's assignment page.
3. E03, on the assigned officer's case page.
4. E04, on the student case page after a fictional message exists. Crop to the messages region.
5. E06, on the administrator audit page.
6. E09, from the browser tools on one document request already loaded for the steps above.
7. E07, in the project terminal.
8. E08, in the project terminal.

## Pages

| Evidence | Role | Page |
| --- | --- | --- |
| E01 | Student | `http://127.0.0.1:5000/cases/<16-hex-reference>` after opening the case from `http://127.0.0.1:5000/cases` |
| E02 | Student | Same case page, Evidence section. Do not follow the download link. |
| E03 | Support officer | `http://127.0.0.1:5000/officer/cases/<16-hex-reference>` from `http://127.0.0.1:5000/officer/cases` |
| E04 | Student | Same student case page, Messages section. The officer compose form is on the officer case page and is not required in this one file. |
| E05 | Administrator | `http://127.0.0.1:5000/admin/cases/<16-hex-reference>/assignment` from `http://127.0.0.1:5000/admin/cases` |
| E06 | Administrator | `http://127.0.0.1:5000/admin/audit` |
| E09 | Any signed-in role, or the login document | The document request for the page being viewed. `http://127.0.0.1:5000/login` is suitable if the password box is not in the image. |

The reference is the 16-character public request id shown on the page. It is not the internal numeric primary key.

## What each browser image should prove

- E01 proves the student can see the authorised case attributes. It supports sections 2 and 3. It does not prove that another student is refused access. That refusal is covered by `tests/test_student_cases.py`.
- E02 proves the upload control and the private file's displayed name. It supports sections 4 and 10. It does not prove signature checking or the five-file race. Those are in `tests/test_evidence.py` and section 8.
- E03 proves the assigned officer can see the description, change status, and read a staff note. It supports sections 2 and 10. The note is decrypted for that officer. The image does not show the ciphertext.
- E04 proves the in-app contact channel. It supports section 6 and requirements F6 and S8. Server-side decryption means the image is not evidence of end-to-end encryption.
- E05 proves assignment from metadata. It supports sections 5 and 10. The visible fields are reference, category, status, dates, student id, and officer id. Absence of the description in that frame is part of what the image can show.
- E06 proves the audit page is readable and has no IP column. It supports section 10. It does not prove that login, logout, downloads, or the local account commands are audited. The report already says they are not.
- E09 proves the four headers on the photographed response: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and `Content-Security-Policy`. It supports section 10 and S11. It does not prove HTTPS or HSTS. This prototype is local HTTP.

## Header capture

In Microsoft Edge, open the page, then press F12. Choose Network. Reload the page. Select the document request, then Headers. Capture the response headers that show:

- `X-Content-Type-Options`
- `X-Frame-Options`
- `Referrer-Policy`
- `Content-Security-Policy`

Leave the policy as the application sends it. Do not add `unsafe-inline` or `unsafe-eval` for the screenshot. If the browser reports a Content-Security-Policy warning, keep the warning text and the blocked resource URL. Compare that resource with the template or stylesheet that requested it. Do not call the warning an application vulnerability, and do not discard it, until that source has been identified.

## Terminal capture

From the project directory:

```text
.\venv\Scripts\python.exe -m pytest -q
```

Save the summary line that the command actually prints. The verified summary for the finished application is `167 passed in 74.71s`. The Stage 9 summary `152 passed in 61.16s` is historical. A new run replaces the current figure only when its own output is the one in the screenshot.

```text
git log --oneline -10
```

The history supports the development narrative in section 9. A list of commits does not, by itself, show that authentication, authorisation, encryption, or the audit trail is effective.

## Report placement

Insert checked images only in Appendix D of `docs/ASSESSMENT_REPORT.md`. Do not repeat them in the body of the report. Until the file exists, Appendix D names the planned path and the status NOT CAPTURED, with no image link.
