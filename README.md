# newsletter-automation

Draft-first pipeline for Kigan's newsletter: sourcing → branded copy → charts and AI imagery → HTML build → Gmail draft. Direct sending is blocked unless the exact draft ID, sender account, and recipient digest are approved.

Runs on the **WAT framework** (Workflows / Agents / Tools, see `CLAUDE.md`): markdown SOPs in `workflows/` define what to do, an agent orchestrates, and deterministic Python scripts in `tools/` do the actual work. Splitting reasoning from execution this way keeps a multi-step pipeline reliable instead of compounding errors at each step.

## Pipeline (`workflows/send_newsletter.md`)

1. Research the given topic
2. Write branded copy (`tools/brand.py` is the single source of truth for colors, fonts, voice)
3. Generate supporting data charts and AI concept imagery (`tools/generate_chart.py`, `tools/generate_image.py`)
4. Assemble an email-safe HTML newsletter with real inline images (`tools/build_newsletter_html.py`, `tools/templates/newsletter.html.j2`)
5. Create a Gmail draft for review (`tools/send_gmail_draft.py`)

## A production bug worth noting

The connected Gmail MCP connector silently strips every `<img>` tag from HTML email bodies — confirmed by inspecting the raw MIME of a delivered test message, independent of image host or generation model. The fix was to bypass the connector and talk to the real Gmail API directly via OAuth, building the raw MIME message ourselves (`multipart/related`, inline image parts with matching `Content-ID`/`cid:` references) — the standard way HTML email clients embed images. `tools/send_gmail_draft.py` does this and attaches images directly from disk.

## Setup

```bash
pip install -r requirements.txt
# Gmail OAuth: place credentials.json, generate token.json on first run
# Brand assets: Branding/
```

## Tools

| Script | Purpose |
|---|---|
| `tools/brand.py` | Brand tokens: colors, fonts, chart palette, voice |
| `tools/generate_chart.py` | Data chart generation |
| `tools/generate_image.py` | AI concept imagery |
| `tools/build_newsletter_html.py` | Assembles the branded HTML email |
| `tools/upload_image.py` | Image hosting |
| `tools/send_gmail_draft.py` | Sends the assembled newsletter to Gmail as a draft via direct OAuth |
| `tools/send_gmail_now.py` | Direct send, blocked unless the caller confirms the exact draft ID, sender account, and recipient digest |


## Send safety

Draft creation is the default. `tools/send_gmail_draft.py` returns a `draft_id`, `sender_account`, recipient list, and `recipient_digest`. Direct sending with `tools/send_gmail_now.py` requires those values to be supplied back explicitly via `--confirm-draft-id`, `--approved-sender`, and `--approved-recipient-digest`.

Bulk or commercial sending is not approved until consent, suppression-list, unsubscribe, recipient-validation, audit-log, delivery-monitoring, and cancel-path controls are implemented and reviewed.
