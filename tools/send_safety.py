"""Shared send-safety helpers for newsletter Gmail delivery.

The send path needs a technical approval binding, not just prose. These
helpers compute a stable digest over the exact recipient set in a MIME message
so the direct-send tool can require the user-approved digest before sending.
"""

import base64
import hashlib
import json
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses

RECIPIENT_HEADERS = ("to", "cc", "bcc")


def _decode_raw_message(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def parse_raw_message(raw: str):
    return BytesParser(policy=policy.default).parsebytes(_decode_raw_message(raw))


def normalize_email(value: str) -> str:
    return value.strip().lower()


def recipient_list_from_header_values(values) -> list[str]:
    recipients = []
    for _name, address in getaddresses([value for value in values if value]):
        normalized = normalize_email(address)
        if normalized:
            recipients.append(normalized)
    return sorted(set(recipients))


def recipient_list_from_args(args) -> list[str]:
    values = []
    for attr in ("to", "cc", "bcc"):
        values.extend(getattr(args, attr, None) or [])
    return recipient_list_from_header_values(values)


def recipient_list_from_message(message) -> list[str]:
    values = []
    for header in RECIPIENT_HEADERS:
        values.extend(message.get_all(header, []))
    return recipient_list_from_header_values(values)


def recipient_digest(recipients: list[str]) -> str:
    payload = json.dumps(sorted(set(recipients)), separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def recipient_approval_payload(recipients: list[str]) -> dict:
    normalized = sorted(set(recipients))
    return {
        "recipient_count": len(normalized),
        "recipients": normalized,
        "recipient_digest": recipient_digest(normalized),
    }


def assert_expected(value: str, expected: str, label: str):
    if normalize_email(value) != normalize_email(expected):
        raise ValueError(f"{label} mismatch: got {value!r}, expected {expected!r}")
