from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


def _fernet():
    key = current_app.config.get("NOTES_FERNET_KEY")
    if not key:
        raise RuntimeError("NOTES_FERNET_KEY is not set")
    if isinstance(key, str):
        key = key.encode()
    return Fernet(key)


def encrypt_note(plaintext):
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_note(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Staff note could not be decrypted") from exc
