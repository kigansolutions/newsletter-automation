# Workflow: Send Newsletter

**Objective:** Given a topic (and a recipient list) from the user in chat, research it, write branded newsletter content, generate supporting infographics (data charts + AI concept images), assemble an email-safe HTML newsletter with real inline images, and create a Gmail draft for the user to review and send.

**Brand:** Kigan. Colors, fonts, and chart palette live in `tools/brand.py` — the single source of truth. Voice: quiet, unhurried, no marketing exclamation points.

## Platform constraints discovered the hard way — read before touching this pipeline

- **The connected claude.ai Gmail MCP connector (`mcp__claude_ai_Gmail__create_draft`) silently strips every `<img>` tag from `htmlBody`.** Confirmed by inspecting the raw MIME source of an actually-delivered test message: every `<img>` tag had been removed entirely, leaving empty `<td>` cells. This happened regardless of image host (Google Drive, then Cloudinary) or AI image model — neither was ever the problem, and no amount of changing what's inside the `<img>` tag could have fixed it. Almost certainly a deliberate anti-tracking-pixel/anti-abuse safeguard in the connector.
- **The fix**: talk to the **real Gmail API directly via OAuth**, using `tools/send_gmail_draft.py`. This bypasses the connector entirely and builds the raw MIME message ourselves (`multipart/related` with true inline image parts, each with a `Content-ID` header matched by `cid:<filename>` in the HTML) — the standard, correct way HTML emails embed images. Verified working: the `<img>` tag and its `Content-ID` attachment both survive intact, and the image renders.
- Since a Python script now attaches images directly from local disk, nobody has to hand-copy base64 image data through an LLM context window anymore — that used to be a real risk (a 77KB base64 payload once got silently corrupted mid-transcription when it had to be typed into a tool call by hand). This is also why image hosting (Drive, then Cloudinary) is no longer needed at all — real inline attachments work now, so there's nothing to host externally.
- `tools/upload_image.py` (Cloudinary) is left in the repo as a working, self-contained utility in case a "hosted public link" capability is ever wanted (e.g. a "view this newsletter online" link), but it is **not** part of the default send flow.
- **Never trust the Gmail *compose/draft editor* view as a rendering check.** It's a simplified rich-text editor, not a full HTML renderer, and can behave inconsistently. If something looks wrong there, check the actual delivered message (or the raw MIME via `service.users().drafts().get(..., format='raw')`) before concluding anything is broken.
- **If a human opens the draft in Gmail's UI and clicks Send, Gmail re-serializes the whole message through its own compose editor before delivery -- it does not send the original raw MIME.** Confirmed by diffing a delivered `.eml` against the draft we created: `<head>` was reduced to a bare charset meta, every `<meta>`/`<style>` block and every `class=""` attribute were gone. Only inline `style=""` and `bgcolor=""` attributes survive. This is why `@font-face` never worked (already known) and why a later attempt to fix Outlook's dark-mode auto-repaint via a `color-scheme` meta tag also silently failed -- the tag was correct in the draft, and just as correctly stripped before delivery.
- **The fix: send via `tools/send_gmail_now.py`, not by clicking Send in Gmail.** It calls `drafts().send()` directly, which transmits the draft's stored raw MIME unchanged -- no compose-editor round-trip, so `<head>`-level techniques (dark-mode opt-out, etc.) actually reach the recipient. This does **not** need a broader OAuth scope -- `drafts.send` is already covered by `gmail.compose` per the Gmail API reference, so `token.json` needs no re-consent. It also does **not** relax the review-before-send principle: only call `send_gmail_now.py` after the user has explicitly told you to send that specific draft (having reviewed the rendered content in conversation) and repeated the exact draft ID, sender account, and recipient digest emitted by `send_gmail_draft.py` -- never chain it automatically after `send_gmail_draft.py`. `send_gmail_draft.py` itself still only ever creates/updates drafts and cannot send anything on its own.
- **Every inline image needs a fresh, globally-unique Content-ID, not just its filename.** Reusing predictable filenames (e.g. `logo.png`) as the Content-ID across multiple sends to the same recipient was observed, via a delivered `.eml`, to cause Microsoft Exchange to cross-wire which image lands under which `cid` — scrambling the result even though the message we built was correct. Fix: `tools/build_newsletter_html.py`'s `unique_cid()` appends a fresh UUID suffix per attachment per run and writes `{"path": ..., "cid": ...}` pairs into `attachments_manifest.json` (not a flat path list); `tools/send_gmail_draft.py` reads `cid` straight from the manifest, and does the same UUID-suffix trick for ad-hoc `--attach` paths.
- **`background-color` CSS alone is not reliable across Outlook/Exchange reading panes.** Nested `<table>`/`<td>` backgrounds set only via inline CSS were observed to fail to render on at least one Exchange-routed inbox, leaving the inner card on the client's default white/grey canvas — which made the (correctly paper-colored) logo and chart PNGs look like they sat in a mismatched white rectangle, even though the images themselves were fine. Fix: `tools/templates/newsletter.html.j2` sets the old-school `bgcolor="..."` HTML attribute alongside `background-color` on every table/td that needs a brand fill (paper, paper_2, ink, deep_green) — belt-and-braces, since `bgcolor` is honored far more consistently than CSS across legacy/Exchange rendering engines.

## Required inputs (ask the user if not given)

- **Topic** — what the newsletter is about.
- **Recipients** — `to` (required), `cc`/`bcc` (optional), as plain email addresses.
- **Tone/angle notes** (optional).

## Step sequence

1. **Create the run folder.** `run_id = "<YYYY-MM-DD_HHMM>_<topic-slug>"`. Create:
   ```
   .tmp/newsletter/<run_id>/
     charts/
     images/
   ```

2. **Research directly** (WebSearch/WebFetch — this is a reasoning step, not a tool script). Aim for 5-10 sources. A chartable statistic is a bonus, not a requirement — never fabricate a number to force a chart.

3. **Write `content.json` directly** into the run folder, following this schema:
   ```json
   {
     "topic": "string", "subject_line": "string", "preheader": "string",
     "headline": "string", "headline_accent": "string|null",
     "intro_paragraphs": ["string"],
     "sections": [{
       "id": "slug", "label": "string", "heading": "string", "heading_accent": "string|null",
       "body_paragraphs": ["string"],
       "chart_ref": "chart_id|null", "image_ref": "image_id|null"
     }],
     "closing_paragraphs": ["string"],
     "cta": {"text": "string", "url": "string"} | null,
     "sources": [{"title": "string", "url": "string"}]
   }
   ```
   `headline_accent` / `heading_accent` render in italic deep-green — use for the phrase you want to land hardest. `chart_ref`/`image_ref` name the chart/image IDs that steps 4-5 will generate as local files (`charts/<chart_ref>.png`, `images/<image_ref>.png`) — leave `null` for sections without one.

4. **Generate charts.** For each section with a chart worth making, write `charts/<chart_id>.input.json`:
   ```json
   {
     "chart_type": "bar" | "horizontal_bar" | "line" | "single_stat" | "stat_cards",
     "title": "string", "unit": "string|null",
     "series": [{"label": "string", "value": 0.0}],
     "points": [{"x": "string", "y": 0.0}] | null,
     "highlight_index": 0 | null,
     "source_note": "string|null"
   }
   ```
   `stat_cards` is the preferred style for a "key indicators" row (2-4 stats side by side, each a rounded card with a bold value, a label, and a proportional progress bar) — user-approved visual reference in this project's history. It uses a different `series` shape: `[{"label": "string", "value": "string display text, e.g. '170M+'", "progress": 0.0-1.0}]` — `value` is display text, not a raw number, and `progress` is a subjective 0-1 fill fraction you choose to represent relative magnitude, not a computed ratio.

   Run:
   ```
   .venv/Scripts/python.exe -m tools.generate_chart --input charts/<chart_id>.input.json --output charts/<chart_id>.png
   ```
   `bar`/`horizontal_bar` need ≥2 `series` entries; `line` needs ≥2 `points`; `single_stat` needs exactly 1 `series` entry; `stat_cards` needs 2-4 `series` entries. Fewer/more than that returns `{"ok": false, "reason": "insufficient_data"}` (exit 0) — leave that section's `chart_ref` set (the build step checks file existence, so a missing file is enough to skip it cleanly) and move on. A non-zero exit is a real crash: read the traceback, try one fix, retry once, else skip.

5. **Generate AI concept images.** For each section that wants one, write a short prompt describing the *scene*, not the style (the tool appends the brand style suffix automatically). Run:
   ```
   .venv/Scripts/python.exe -m tools.generate_image --prompt "<scene description>" --output images/<image_id>.png
   ```
   On `{"ok": false, "reason": "rate_limited"}` (exit 0), wait briefly and retry once; if still rate-limited, or on `api_error`/`safety_block`, move on without that file — the build step's file-existence check handles the rest. Image failures must never block the rest of the newsletter. Note: the default model (`x-ai/grok-imagine-image-quality`) only documents 1K/2K output support (no 4K), which is why the tool defaults `--resolution` to `2K`; the image still gets downsized to 1200px on the long edge afterward regardless.

6. **Build the HTML.** Run:
   ```
   .venv/Scripts/python.exe -m tools.build_newsletter_html --content content.json --charts-dir charts/ --images-dir images/ \
     --output final.html --body-output body.txt --manifest-output attachments_manifest.json
   ```
   Any section whose referenced chart/image PNG doesn't exist on disk is silently omitted from the HTML — this is what makes skip-and-continue from steps 4-5 safe. The result reports `sections_skipped_chart`/`sections_skipped_image` so nothing vanishes without being noticed.

7. **Create the Gmail draft.** Run:
   ```
   .venv/Scripts/python.exe -m tools.send_gmail_draft --html final.html --body body.txt --subject "<content.json.subject_line>" \
     --to <recipient> [--to <recipient> ...] [--cc ...] [--bcc ...] \
     --attachments-manifest attachments_manifest.json
   ```
   This is a `tools/` script, not an agent-level MCP call — it talks to the real Gmail API directly (OAuth via `credentials.json`/`token.json`, `gmail.compose` scope only, creates a draft and never sends). The manifest already includes `{"path": ..., "cid": ...}` for every generated chart/image that exists plus the logo (if `LOGO_MODE == "image"` in `tools/brand.py`), each with a freshly generated unique cid (see the Content-ID note above).

   Record the JSON output exactly. It includes `draft_id`, `sender_account`, `recipient_count`, `recipients`, and `recipient_digest`. The digest binds approval to the exact To/Cc/Bcc set and must be repeated back before any direct send.

8. **Report back to the user.** Confirm the draft was created (not sent), and explicitly list anything skipped (which charts/images and why) so nothing silently vanishes from the deliverable. Point them to the actual Gmail draft (not a compose-view screenshot) to review.

9. **Send only on explicit go-ahead bound to the draft.** Once the user confirms the draft looks right, send it with:
   ```
   .venv/Scripts/python.exe -m tools.send_gmail_now --draft-id <draft_id> \
     --confirm-draft-id <draft_id> \
     --approved-sender <sender_account> \
     --approved-recipient-digest <recipient_digest>
   ```
   Do **not** tell the user to click Send inside Gmail -- that route re-serializes the message and strips everything except inline `style`/`bgcolor` (see the platform-constraints note above). Do not call this script without a specific, current go-ahead for that specific draft, sender account, and recipient digest. Bulk or commercial sending remains blocked until consent, suppression-list, unsubscribe, recipient-validation, audit-log, delivery-monitoring, and cancel-path controls are implemented and approved.

## Failure-handling table

| Failure | Handling |
|---|---|
| Image API error/rate limit | Retry once on rate-limit only; else leave that file ungenerated, continue, report |
| Insufficient data for a chart | Leave that file ungenerated, continue, report |
| A tool script crashes (exit 1) | Read the traceback, one targeted fix, retry once; else skip that asset, continue |
| `tools/send_gmail_draft.py` OAuth fails | `credentials.json` must be present in the project root; first run needs one-time browser consent (or falls back to a console flow if a browser can't be opened) — `token.json` handles every run after that silently |

## Known limitations / follow-ups

- **Fonts**: Gmail strips `<style>`/`@font-face`, so Fraunces/Inter/JetBrains Mono won't render in the primary reading surface (Gmail web/mobile). The template is designed to look correct on the fallback stack (Georgia / system sans / Courier New) since that's what recipients will actually see.
- **`OPENROUTER_API_KEY`** must be set in `.env` before step 5 runs. **`credentials.json`** (Google OAuth Desktop-app client) must be present in the project root before step 7 runs.
- **Image model style**: `x-ai/grok-imagine-image-quality` is documented as leaning photorealistic and optimized for in-image text rendering — a partial style mismatch for Kigan's flat/no-text brief. Early test output still came out reasonably flat/illustrative, but keep an eye on this across more generations; swap `DEFAULT_MODEL` in `tools/generate_image.py` if drift becomes a problem.
- **AI concept-image backgrounds don't reliably match `brand.paper` (`#FBF8F2`)**, unlike charts (which render with `CHART_PALETTE["background"]` set exactly). A generated scene's background color is whatever the model painted, so it can visibly clash with the card behind it even after the bgcolor fix above. If a generated image looks off-brand or low-quality (seen once with a generic desk/monitor illustration), the safe default is to drop it — set that section's `image_ref` to `null` and rebuild — rather than ship something that looks like a mismatched rectangle. Don't burn a retry on it without checking with the user first if cost is a concern.
