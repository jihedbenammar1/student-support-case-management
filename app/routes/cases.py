from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user
from sqlalchemy import func, select
from werkzeug.exceptions import HTTPException

from app.access import (
    cases_for_current_student,
    get_case_for_current_user,
    get_case_for_current_user_by_reference,
    get_evidence_for_current_user,
    role_required,
)
from app.audit import record_audit
from app.extensions import db
from app.message_crypto import encrypt_message, message_view
from app.files import (
    UploadRejected,
    content_type_for,
    evidence_limit_label,
    remove_upload,
    write_validated_file,
)
from app.forms import CaseRequestForm, EvidenceForm, MessageForm
from app.models import Case, Evidence, Message, utcnow

bp = Blueprint("cases", __name__)

_MESSAGE_KEY_ERROR = "Messages cannot be saved until a valid encryption key is configured."
_UNASSIGNED_MESSAGE = (
    "A support officer has not been assigned yet, so a message cannot be sent."
)
_CLOSED_MESSAGE = "This request is closed, so a message cannot be sent."


@bp.route("/cases/new", methods=["GET", "POST"])
@role_required("student")
def create_case():
    form = CaseRequestForm()
    if form.validate_on_submit():
        files = _selected_evidence_files()
        file_limit = current_app.config["MAX_EVIDENCE_FILES"]
        if len(files) > file_limit:
            flash("Attach at most five files.", "error")
            return _new_case_form(form), 400
        upload_dir = current_app.config["UPLOAD_FOLDER"]
        stored = []
        saved = False
        try:
            running_total = 0
            max_bytes = current_app.config["MAX_EVIDENCE_BYTES"]
            for item in files:
                stored_name, display_name, size, extension = write_validated_file(
                    item.stream,
                    item.filename,
                    upload_dir,
                    max_bytes,
                )
                stored.append((stored_name, display_name, size, extension))
                running_total += size
                if running_total > file_limit * max_bytes:
                    raise UploadRejected("The files are larger than the allowed total.")
            case = Case(
                student_id=current_user.id,
                category=form.category.data,
                description=form.description.data,
                status="New",
            )
            db.session.add(case)
            db.session.flush()
            record_audit("case_created", "case", case.reference, case.category)
            for stored_name, display_name, size, extension in stored:
                evidence = Evidence(
                    case_id=case.id,
                    stored_name=stored_name,
                    original_name=display_name,
                    size_bytes=size,
                    uploaded_by_id=current_user.id,
                )
                db.session.add(evidence)
                db.session.flush()
                record_audit(
                    "evidence_uploaded", "evidence", evidence.id, f"{extension} {size}"
                )
            db.session.commit()
            saved = True
        except UploadRejected as exc:
            db.session.rollback()
            flash(str(exc), "error")
            return _new_case_form(form), 400
        except HTTPException:
            db.session.rollback()
            raise
        except Exception:
            db.session.rollback()
            flash("Could not submit the request. Try again.", "error")
            return _new_case_form(form), 400
        finally:
            if not saved:
                _discard_stored_files(upload_dir, stored)
        flash("Support request submitted.", "success")
        return redirect(url_for("cases.case_detail", case_ref=case.reference))
    status = 400 if request.method == "POST" else 200
    return _new_case_form(form), status


@bp.get("/cases")
@role_required("student")
def case_list():
    return render_template("cases/list.html", cases=cases_for_current_student())


@bp.get("/cases/<case_ref>")
@role_required("student")
def case_detail(case_ref):
    case = _student_case_or_404(case_ref)
    return _detail_response(case, EvidenceForm())


@bp.post("/cases/<case_ref>/evidence")
@role_required("student")
def upload_evidence(case_ref):
    case = _student_case_or_404(case_ref)
    form = EvidenceForm()
    if len(_named_file_parts()) > 1:
        flash("Send one file at a time.", "error")
        return _detail_response(case, form, 400)
    if _evidence_count(case.id) >= current_app.config["MAX_EVIDENCE_FILES"]:
        flash("This request already has five files.", "error")
        return _detail_response(case, form, 400)
    if not form.validate_on_submit():
        return _detail_response(case, form, 400)
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    stored_name = None
    try:
        stored_name, display_name, size, extension = write_validated_file(
            form.evidence.data.stream,
            form.evidence.data.filename,
            upload_dir,
            current_app.config["MAX_EVIDENCE_BYTES"],
        )
        evidence = Evidence(
            case_id=case.id,
            stored_name=stored_name,
            original_name=display_name,
            size_bytes=size,
            uploaded_by_id=current_user.id,
        )
        db.session.add(evidence)
        db.session.flush()
        if _evidence_count(case.id) > current_app.config["MAX_EVIDENCE_FILES"]:
            raise UploadRejected("This request already has five files.")
        record_audit("evidence_uploaded", "evidence", evidence.id, f"{extension} {size}")
        db.session.commit()
        stored_name = None
    except HTTPException:
        db.session.rollback()
        _discard_stored_file(upload_dir, stored_name)
        raise
    except UploadRejected as exc:
        db.session.rollback()
        _discard_stored_file(upload_dir, stored_name)
        flash(str(exc), "error")
        return _detail_response(case, form, 400)
    except Exception:
        db.session.rollback()
        _discard_stored_file(upload_dir, stored_name)
        flash("This file could not be accepted.", "error")
        return _detail_response(case, form, 400)
    flash("Evidence uploaded.", "success")
    return redirect(url_for("cases.case_detail", case_ref=case.reference))


@bp.post("/cases/<case_ref>/messages")
@role_required("student")
def add_message(case_ref):
    case = _student_message_case_or_404(case_ref)
    reason = _message_block_reason(case)
    if reason is not None:
        flash(reason, "error")
        return _detail_response(case, EvidenceForm(), 400)
    form = MessageForm()
    if not form.validate_on_submit():
        return _detail_response(case, EvidenceForm(), 400, message_form=form)
    try:
        ciphertext = encrypt_message(form.body.data)
    except (RuntimeError, ValueError):
        flash(_MESSAGE_KEY_ERROR, "error")
        return _detail_response(case, EvidenceForm(), 400, message_form=form)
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
        return _detail_response(case, EvidenceForm(), 400, message_form=form)
    flash("Message sent.", "success")
    return redirect(url_for("cases.case_detail", case_ref=case.reference, _anchor="messages"))


@bp.get("/cases/<case_ref>/evidence/<stored_name>")
@role_required("student")
def download_evidence(case_ref, stored_name):
    evidence = get_evidence_for_current_user(case_ref, stored_name)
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


def _new_case_form(form):
    return render_template(
        "cases/new.html",
        form=form,
        max_evidence_files=current_app.config["MAX_EVIDENCE_FILES"],
        max_evidence_bytes=current_app.config["MAX_EVIDENCE_BYTES"],
        evidence_limit_label=evidence_limit_label(current_app.config["MAX_EVIDENCE_BYTES"]),
    )


def _selected_evidence_files():
    selected = []
    for item in request.files.getlist("evidence"):
        if item is not None and getattr(item, "filename", ""):
            selected.append(item)
    return selected


def _discard_stored_files(upload_dir, stored):
    for item in stored:
        _discard_stored_file(upload_dir, item[0])


def _student_case_or_404(case_ref):
    case = get_case_for_current_user(case_ref)
    if case is None:
        abort(404)
    return case


def _student_message_case_or_404(case_ref):
    """Authorise a student message by public reference only."""
    case = get_case_for_current_user_by_reference(case_ref)
    if case is None:
        abort(404)
    return case


def _message_block_reason(case):
    if case.assigned_officer_id is None:
        return _UNASSIGNED_MESSAGE
    if case.status == "Closed":
        return _CLOSED_MESSAGE
    return None


def _detail_response(case, form, status=200, message_form=None):
    items = db.session.scalars(
        select(Evidence)
        .where(Evidence.case_id == case.id)
        .order_by(Evidence.created_at.asc(), Evidence.id.asc())
    ).all()
    stored_messages = db.session.scalars(
        select(Message)
        .where(Message.case_id == case.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    ).all()
    if message_form is None:
        message_form = MessageForm()
    body = render_template(
        "cases/detail.html",
        case=case,
        form=form,
        evidence_items=items,
        messages=[message_view(item) for item in stored_messages],
        message_form=message_form,
        message_block_reason=_message_block_reason(case),
        upload_limit_reached=len(items) >= current_app.config["MAX_EVIDENCE_FILES"],
        evidence_limit_label=evidence_limit_label(current_app.config["MAX_EVIDENCE_BYTES"]),
    )
    if status == 200:
        return body
    return body, status


def _evidence_count(case_id):
    return db.session.scalar(
        select(func.count()).select_from(Evidence).where(Evidence.case_id == case_id)
    )


def _named_file_parts():
    parts = []
    for key in request.files:
        for item in request.files.getlist(key):
            if item is not None and item.filename:
                parts.append(item)
    return parts


def _discard_stored_file(upload_dir, stored_name):
    if not stored_name:
        return
    remove_upload(upload_dir, stored_name)
    remove_upload(upload_dir, stored_name + ".partial")
