"""Fernet encryption for student–officer messages.

This module uses MESSAGES_FERNET_KEY only. Staff notes stay on NOTES_FERNET_KEY.
"""

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app

_ROLE_LABELS = {
    "student": "Student",
    "officer": "Support officer",
}


def _fernet():
    key = current_app.config.get("MESSAGES_FERNET_KEY")
    if not key:
        raise RuntimeError("MESSAGES_FERNET_KEY is not set")
    if isinstance(key, str):
        key = key.encode()
    return Fernet(key)


def encrypt_message(plaintext):
    """Return Fernet ciphertext. Never returns the original plaintext."""
    if not isinstance(plaintext, str):
        raise RuntimeError("Message could not be encrypted")
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_message(token):
    """Return plaintext, or raise RuntimeError without including the token."""
    try:
        if not isinstance(token, str) or not token:
            raise RuntimeError("Message could not be decrypted")
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, UnicodeDecodeError, ValueError, TypeError, RuntimeError):
        raise RuntimeError("Message could not be decrypted") from None


def message_view(message):
    """A template-safe message. The ciphertext is not included."""
    sender = message.sender
    if sender is None:
        name = "Sender"
        role = "Sender"
    else:
        name = sender.name
        role = _ROLE_LABELS.get(sender.role, "Sender")
    try:
        text = decrypt_message(message.body)
    except (RuntimeError, ValueError):
        text = None
    return {
        "sender_name": name,
        "sender_role": role,
        "created_at": message.created_at,
        "text": text,
    }
