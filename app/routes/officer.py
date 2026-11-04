from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    send_from_directory,
    url_for,
)
from flask_login import current_user
from sqlalchemy import select

from app.access import (
    cases_for_current_officer,
    get_case_for_current_user_by_reference,
    get_evidence_for_current_user,
    role_required,
)
from app.audit import record_audit
from app.crypto import decrypt_note, encrypt_note
from app.extensions import db
from app.files import content_type_for
from app.forms import CaseStatusForm, MessageForm, StaffNoteForm
from app.message_crypto import encrypt_message, message_view
from app.models import Evidence, Message, Note, utcnow

bp = Blueprint("officer", __name__)

_NOTE_KEY_ERROR = "Notes cannot be saved until a valid encryption key is configured."
_MESSAGE_KEY_ERROR = "Messages cannot be saved until a valid encryption key is configured."
_CLOSED_MESSAGE = "This request is closed, so a message cannot be sent."


@bp.get("/officer/cases")
@role_required("officer")
def case_list():
    return render_template("officer/list.html", cases=cases_for_current_officer())


@bp.get("/officer/cases/<case_ref>")
@role_required("officer")
def case_detail(case_ref):
    case = _assigned_case_or_404(case_ref)
    return _detail_response(case, _status_form(case), StaffNoteForm())


@bp.post("/officer/cases/<case_ref>/status")
@role_required("officer")
def update_status(case_ref):
    case = _assigned_case_or_404(case_ref)
    form = CaseStatusForm()
    if not form.validate_on_submit():
        return _detail_response(case, form, StaffNoteForm(), 400)
    old_status = case.status
    try:
        case.status = form.status.data
        case.updated_at = utcnow()
        record_audit(
            "status_updated",
            "case",
            case.reference,
            f"{old_status} -> {case.status}",
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("The case could not be updated.", "error")
        return _detail_response(case, form, StaffNoteForm(), 400)
    flash("Status updated.", "success")
    return redirect(url_for("officer.case_detail", case_ref=case.reference))


@bp.post("/officer/cases/<case_ref>/notes")
@role_required("officer")
def add_note(case_ref):
    case = _assigned_case_or_404(case_ref)
    form = StaffNoteForm()
    status_form = CaseStatusForm()
    status_form.status.data = case.status
    if not form.validate_on_submit():
        return _detail_response(case, status_form, form, 400)
    try:
        ciphertext = encrypt_note(form.body.data)
    except (RuntimeError, ValueError):
        flash(_NOTE_KEY_ERROR, "error")
        return _detail_response(case, status_form, form, 400)
    try:
        note = Note(
            case_id=case.id,
            author_id=current_user.id,
            body=ciphertext,
        )
        db.session.add(note)
        case.updated_at = utcnow()
        db.session.flush()
        record_audit("note_created", "note", note.id, "")
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("The note could not be saved.", "error")
        return _detail_response(case, status_form, form, 400)
    flash("Internal note added.", "success")
    return redirect(url_for("officer.case_detail", case_ref=case.reference))


@bp.post("/officer/cases/<case_ref>/messages")
@role_required("officer")
def add_message(case_ref):
    case = _assigned_case_or_404(case_ref)
    if case.status == "Closed":
        flash(_CLOSED_MESSAGE, "error")
        return _detail_response(case, _status_form(case), StaffNoteForm(), 400)
    form = MessageForm()
    if not form.validate_on_submit():
        return _detail_response(case, _status_form(case), StaffNoteForm(), 400, message_form=form)
    try:
        ciphertext = encrypt_message(form.body.data)
    except (RuntimeError, ValueError):
        flash(_MESSAGE_KEY_ERROR, "error")
        return _detail_response(case, _status_form(case), StaffNoteForm(), 400, message_form=form)
    try:
        message = Message(
            case_id=case.id,
            sender_id=current_user.id,
            body=ciphertext,
        )
        db.session.add(message)
        case.updated_at = utcnow()
        db.session.flush()
        record_audit("message_created", "message", message.id, "")
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("The message could not be sent.", "error")
        return _detail_response(case, _status_form(case), StaffNoteForm(), 400, message_form=form)
    flash("Message sent.", "success")
    return redirect(url_for("officer.case_detail", case_ref=case.reference, _anchor="messages"))


@bp.get("/officer/cases/<case_ref>/evidence/<stored_name>")
@role_required("officer")
def download_evidence(case_ref, stored_name):
    case = get_case_for_current_user_by_reference(case_ref)
    if case is None:
        abort(404)
    evidence = get_evidence_for_current_user(case.reference, stored_name)
    if evidence is None:
        abort(404)
    content_type = content_type_for(evidence.stored_name)
    if content_type is None:
        abort(404)
    response = send_from_directory(
        current_app.config["UPLOAD_FOLDER"],
        evidence.stored_name,
        as_attachment=True,
        download_name=evidence.original_name,
        mimetype=content_type,
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _assigned_case_or_404(case_ref):
    case = get_case_for_current_user_by_reference(case_ref)
    if case is None:
        abort(404)
    return case


def _status_form(case):
    form = CaseStatusForm()
    form.status.data = case.status
    return form


def _detail_response(case, status_form, note_form, status=200, message_form=None):
    evidence_items = db.session.scalars(
        select(Evidence)
        .where(Evidence.case_id == case.id)
        .order_by(Evidence.created_at.asc(), Evidence.id.asc())
    ).all()
    notes = db.session.scalars(
        select(Note)
        .where(Note.case_id == case.id)
        .order_by(Note.created_at.asc(), Note.id.asc())
    ).all()
    stored_messages = db.session.scalars(
        select(Message)
        .where(Message.case_id == case.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    ).all()
    if message_form is None:
        message_form = MessageForm()
    body = render_template(
        "officer/detail.html",
        case=case,
        status_form=status_form,
        note_form=note_form,
        evidence_items=evidence_items,
        notes=_readable_notes(notes),
        messages=[message_view(item) for item in stored_messages],
        message_form=message_form,
        message_block_reason=_CLOSED_MESSAGE if case.status == "Closed" else None,
    )
    if status == 200:
        return body
    return body, status


def _readable_notes(notes):
    """Decrypt notes for display. A failed note never exposes its ciphertext."""
    readable = []
    for note in notes:
        author = note.author.name if note.author is not None else "Support officer"
        try:
            text = decrypt_note(note.body)
        except (RuntimeError, ValueError):
            text = None
        readable.append(
            {
                "author": author,
                "created_at": note.created_at,
                "text": text,
            }
        )
    return readable
