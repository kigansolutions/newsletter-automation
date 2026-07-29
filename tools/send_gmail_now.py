"""Send an already-created Gmail draft as-is, bypassing Gmail's compose UI.

Why this exists: a draft created via tools/send_gmail_draft.py is correct
raw MIME (verified by inspecting it directly). But if a human opens that
draft in Gmail's web UI and clicks Send, Gmail loads it into its
contentEditable compose editor and sends *that* editor's re-serialized
DOM, not the original raw MIME -- confirmed by diffing a delivered .eml
against what was actually sent: <head>, all <meta>/<style> content, and
every class="" attribute were gone, leaving only inline style="" and
bgcolor="" attributes. That silently defeats anything that has to live in
<head> (e.g. the dark-mode-opt-out meta tags), no matter how correct the
original draft was.

This tool calls the Gmail API's drafts.send directly, which transmits the
draft's stored raw MIME unchanged -- no compose-editor round-trip. It does
NOT change the review model: still call this only after the user has
explicitly told you to send a specific draft (by reviewing the rendered
final.html, or the draft content, in conversation) and repeated the draft ID,
sender account, and recipient digest emitted by tools/send_gmail_draft.py.
Never chain this automatically after tools/send_gmail_draft.py.

Scope note: this does not need a broader OAuth grant. drafts.send accepts
the gmail.compose scope already in use (confirmed via the Gmail API
reference) -- no new consent screen, no token.json changes.

Usage:
    python tools/send_gmail_now.py --draft-id <id> \
        --confirm-draft-id <id> \
        --approved-sender sender@example.com \
        --approved-recipient-digest <sha256>

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "message_id": "...", "thread_id": "..."}
Exit 1 on genuine failure (bad/missing draft id, OAuth failure).
"""

import argparse
import json
import os
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from tools.send_safety import (
    assert_expected,
    parse_raw_message,
    recipient_approval_payload,
    recipient_list_from_message,
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS_PATH = os.path.join(PROJECT_ROOT, "credentials.json")
TOKEN_PATH = os.path.join(PROJECT_ROOT, "token.json")
SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]


def emit(result: dict, exit_code: int = 0):
    print(json.dumps(result))
    sys.exit(exit_code)


def get_credentials() -> Credentials:
    if not os.path.isfile(CREDENTIALS_PATH):
        print(f"credentials.json not found at {CREDENTIALS_PATH}", file=sys.stderr)
        sys.exit(1)

    creds = None
    if os.path.isfile(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            try:
                creds = flow.run_local_server(port=0)
            except Exception:
                creds = flow.run_console()
        with open(TOKEN_PATH, "w", encoding="utf-8") as f:
            f.write(creds.to_json())

    return creds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft-id", required=True)
    parser.add_argument("--confirm-draft-id", required=True)
    parser.add_argument("--approved-sender", required=True)
    parser.add_argument("--approved-recipient-digest", required=True)
    args = parser.parse_args()

    if args.confirm_draft_id != args.draft_id:
        emit({"ok": False, "error": "draft_id_confirmation_mismatch"}, exit_code=2)

    creds = get_credentials()
    service = build("gmail", "v1", credentials=creds)

    try:
        profile = service.users().getProfile(userId="me").execute()
        assert_expected(profile.get("emailAddress", ""), args.approved_sender, "sender_account")

        draft = service.users().drafts().get(userId="me", id=args.draft_id, format="raw").execute()
        message = parse_raw_message(draft["message"]["raw"])
        approval = recipient_approval_payload(recipient_list_from_message(message))
        if approval["recipient_digest"] != args.approved_recipient_digest:
            emit({
                "ok": False,
                "error": "recipient_digest_mismatch",
                **approval,
            }, exit_code=2)

        result = service.users().drafts().send(userId="me", body={"id": args.draft_id}).execute()
    except ValueError as exc:
        emit({"ok": False, "error": str(exc)}, exit_code=2)
    except Exception as exc:
        print(f"Gmail API error: {exc}", file=sys.stderr)
        sys.exit(1)

    emit({"ok": True, "message_id": result["id"], "thread_id": result.get("threadId")})


if __name__ == "__main__":
    main()
