"""Create a Gmail draft with real inline images via the actual Gmail API.

Replaces the connected claude.ai Gmail MCP connector's create_draft tool,
which was found (via inspection of a delivered message's raw MIME source)
to silently strip every <img> tag from htmlBody before delivery -- true
regardless of image host or model, so no amount of changing what's inside
the <img> tag could ever have fixed it. Talking to the Gmail API directly
gives full control over the MIME structure, so real multipart/related
inline images (matched by cid:<id> / Content-ID) work correctly.

Every inline image needs a fresh, globally-unique Content-ID, not just its
filename. Reusing predictable filenames (e.g. "logo.png") as the Content-ID
across multiple sends to the same recipient was observed, via a delivered
.eml, to cause Microsoft Exchange to cross-wire which image lands under
which cid -- scrambling the result even though our own message was built
correctly. tools/build_newsletter_html.py already generates a unique cid
per attachment and writes it into attachments_manifest.json; --attach does
the same inline for ad-hoc use.

Usage:
    python tools/send_gmail_draft.py --html final.html --body body.txt --subject "<text>" \
        --to a@example.com [--to b@example.com ...] [--cc ...] [--bcc ...] \
        [--attach charts/chart-01.png] [--attach images/leaf-hero.png]

    # Or consume tools/build_newsletter_html.py's manifest directly:
    python tools/send_gmail_draft.py --html final.html --body body.txt --subject "<text>" \
        --to a@example.com --attachments-manifest attachments_manifest.json

Auth: reads credentials.json (Desktop-app OAuth client, project root).
First run opens a browser for one-time consent and saves a refresh token
to token.json (gitignored) for silent reuse afterward. Scope is
gmail.compose only -- this tool can create/update drafts, never send.

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "draft_id": "...", "sender_account": "...",
     "recipient_count": 1, "recipients": ["..."], "recipient_digest": "..."}
Exit 1 on genuine setup failure (missing credentials.json, OAuth failure,
attachment file not found).
"""

import argparse
import base64
import json
import mimetypes
import os
import sys
import uuid
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from tools.send_safety import recipient_approval_payload, recipient_list_from_args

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


def build_message(args) -> MIMEMultipart:
    root = MIMEMultipart("related")
    root["To"] = ", ".join(args.to)
    if args.cc:
        root["Cc"] = ", ".join(args.cc)
    if args.bcc:
        root["Bcc"] = ", ".join(args.bcc)
    root["Subject"] = args.subject

    with open(args.body, "r", encoding="utf-8") as f:
        body_text = f.read()
    with open(args.html, "r", encoding="utf-8") as f:
        html_text = f.read()

    alternative = MIMEMultipart("alternative")
    alternative.attach(MIMEText(body_text, "plain"))
    alternative.attach(MIMEText(html_text, "html"))
    root.attach(alternative)

    # (path, cid) pairs. --attach entries get a fresh unique cid generated
    # here (see module docstring for why filenames alone aren't safe to
    # reuse as a Content-ID); manifest entries already carry a unique cid
    # assigned by tools/build_newsletter_html.py.
    attachments = []
    for path in args.attach or []:
        attachments.append((path, f"{os.path.splitext(os.path.basename(path))[0]}-{uuid.uuid4().hex[:8]}"))
    if args.attachments_manifest:
        with open(args.attachments_manifest, "r", encoding="utf-8") as f:
            for item in json.load(f):
                attachments.append((item["path"], item["cid"]))

    for path, cid in attachments:
        if not os.path.isfile(path):
            print(f"Attachment not found: {path}", file=sys.stderr)
            sys.exit(1)
        filename = os.path.basename(path)
        mime_type, _ = mimetypes.guess_type(filename)
        subtype = mime_type.split("/")[1] if mime_type else "png"
        with open(path, "rb") as f:
            image_part = MIMEImage(f.read(), _subtype=subtype)
        image_part.add_header("Content-ID", f"<{cid}>")
        image_part.add_header("Content-Disposition", "inline", filename=filename)
        root.attach(image_part)

    return root


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", required=True)
    parser.add_argument("--body", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--to", action="append", required=True)
    parser.add_argument("--cc", action="append")
    parser.add_argument("--bcc", action="append")
    parser.add_argument("--attach", action="append")
    parser.add_argument("--attachments-manifest")
    args = parser.parse_args()

    creds = get_credentials()
    service = build("gmail", "v1", credentials=creds)
    profile = service.users().getProfile(userId="me").execute()

    message = build_message(args)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    approval = recipient_approval_payload(recipient_list_from_args(args))

    try:
        result = service.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    except Exception as exc:
        print(f"Gmail API error: {exc}", file=sys.stderr)
        sys.exit(1)

    emit({
        "ok": True,
        "draft_id": result["id"],
        "sender_account": profile.get("emailAddress"),
        **approval,
    })


if __name__ == "__main__":
    main()
