"""Private evidence files. Names generated here are never taken from the browser."""

import os
import secrets

from werkzeug.exceptions import HTTPException

SIGNATURES = {
    ".pdf": b"%PDF",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG",
}
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
_READ_CHUNK = 64 * 1024


class UploadRejected(Exception):
    """The upload was refused. The message is safe to show to the student."""


def resolve_upload_folder(configured, project_root):
    """Return an absolute upload directory outside the public template folders."""
    raw = configured.strip() if isinstance(configured, str) else ""
    if not raw:
        raw = "uploads"
    if os.path.isabs(raw):
        candidate = os.path.abspath(raw)
    else:
        candidate = os.path.abspath(os.path.join(project_root, raw))
    static_dir = os.path.join(project_root, "app", "static")
    templates_dir = os.path.join(project_root, "app", "templates")
    if _is_inside(static_dir, candidate) or _is_inside(templates_dir, candidate):
        raise RuntimeError(
            "UPLOAD_FOLDER must be outside the application's static files and templates."
        )
    return candidate


def content_type_for(stored_name):
    return CONTENT_TYPES.get(_extension(stored_name))


def remove_upload(upload_dir, name):
    """Delete one file in the upload directory. Ignore anything that could escape it."""
    path = _path_inside(upload_dir, name)
    if path is not None and os.path.isfile(path):
        os.remove(path)


def write_validated_file(stream, original_name, upload_dir, max_bytes):
    """Stream one file to a private name. Raise UploadRejected and leave nothing behind."""
    extension = _extension(original_name)
    if extension not in SIGNATURES:
        raise UploadRejected("Choose a PDF, JPEG, or PNG file.")
    os.makedirs(upload_dir, exist_ok=True)
    stored_name = secrets.token_hex(16) + extension
    partial_name = stored_name + ".partial"
    partial_path = _path_inside(upload_dir, partial_name)
    final_path = _path_inside(upload_dir, stored_name)
    if partial_path is None or final_path is None:
        raise UploadRejected("This file could not be accepted.")
    handle = None
    header = b""
    size = 0
    try:
        try:
            stream.seek(0)
        except Exception:
            pass
        handle = open(partial_path, "wb")
        while True:
            chunk = stream.read(_READ_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise UploadRejected("The file is larger than the allowed size.")
            if len(header) < 8:
                header += chunk[: 8 - len(header)]
            handle.write(chunk)
        handle.close()
        handle = None
        if size == 0:
            raise UploadRejected("The file is empty.")
        if not header.startswith(SIGNATURES[extension]):
            raise UploadRejected("The file contents do not match its extension.")
        # A crash after this rename and before the database commit can leave an
        # orphan file. This stage does not add a cleanup job.
        os.replace(partial_path, final_path)
    except UploadRejected:
        if handle is not None:
            handle.close()
        remove_upload(upload_dir, partial_name)
        remove_upload(upload_dir, stored_name)
        raise
    except HTTPException:
        if handle is not None:
            handle.close()
        remove_upload(upload_dir, partial_name)
        remove_upload(upload_dir, stored_name)
        raise
    except Exception:
        if handle is not None:
            handle.close()
        remove_upload(upload_dir, partial_name)
        remove_upload(upload_dir, stored_name)
        raise UploadRejected("This file could not be accepted.") from None
    return stored_name, clean_display_name(original_name, extension), size, extension[1:]


def clean_display_name(original_name, extension):
    """Return a basename safe to show and to place in Content-Disposition."""
    raw = original_name if isinstance(original_name, str) else ""
    base = os.path.basename(raw.replace("\\", "/").replace("\x00", "")).strip()
    cleaned = "".join(
        character for character in base if character >= " " and character not in {'"', "'", "`"}
    ).strip()
    cleaned = cleaned.lstrip(".")
    if cleaned in {"", ".", ".."}:
        cleaned = "evidence" + extension
    return cleaned[:255]


def evidence_limit_label(num_bytes):
    mebibyte = 1024 * 1024
    if isinstance(num_bytes, int) and num_bytes > 0 and num_bytes % mebibyte == 0:
        return f"{num_bytes // mebibyte} MiB"
    return f"{num_bytes} bytes"


def _extension(filename):
    base = os.path.basename(str(filename or "").replace("\\", "/"))
    return os.path.splitext(base)[1].lower()


def _is_inside(parent, child):
    parent_path = os.path.normcase(os.path.abspath(parent))
    child_path = os.path.normcase(os.path.abspath(child))
    try:
        common = os.path.normcase(os.path.commonpath([parent_path, child_path]))
    except ValueError:
        return False
    return common == parent_path


def _path_inside(upload_dir, name):
    if not isinstance(name, str) or not name:
        return None
    if any(separator in name for separator in ("/", "\\", "\x00")) or ".." in name:
        return None
    root = os.path.abspath(upload_dir)
    path = os.path.abspath(os.path.join(root, name))
    if not _is_inside(root, path):
        return None
    return path
