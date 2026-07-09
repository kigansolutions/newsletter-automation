"""Assemble a brand-styled, email-safe HTML newsletter from content.json plus
whatever chart/image PNGs actually exist. Pure assembly -- no network calls.

Images (charts and AI concept art) are attached as real inline MIME parts by
tools/send_gmail_draft.py, referenced in the HTML via cid:<unique-id>. Each
attachment gets a freshly generated, globally-unique Content-ID (not just its
filename) -- reusing predictable filenames like "key-indicators.png" as the
Content-ID across multiple sends to the same recipient was observed (via a
delivered .eml, inspected with Antigravity's working implementation as a
reference) to cause at least one real mail relay (Microsoft Exchange) to
cross-wire which image data lands under which cid, scrambling the result.
Unique IDs per run eliminate any chance of that. This tool writes an
attachments_manifest.json listing {path, cid} for every local file that
needs attaching (charts/images that exist on disk, plus the logo if
LOGO_MODE is "image") so the send step doesn't have to re-derive anything.

Usage:
    python tools/build_newsletter_html.py --content content.json --charts-dir charts/ --images-dir images/ \
        --output final.html --body-output body.txt --manifest-output attachments_manifest.json

content.json schema:
    {
      "topic": "string", "subject_line": "string", "preheader": "string",
      "headline": "string", "headline_accent": "string|null",
      "intro_paragraphs": ["string"],
      "sections": [{
        "id": "slug", "label": "string", "heading": "string", "heading_accent": "string|null",
        "body_paragraphs": ["string"], "chart_ref": "chart_id|null", "image_ref": "image_id|null"
      }],
      "closing_paragraphs": ["string"],
      "cta": {"text": "string", "url": "string"} | null,
      "sources": [{"title": "string", "url": "string"}]
    }

If a referenced chart/image PNG doesn't exist (because it was skipped
upstream), that block is silently omitted from the template -- no
broken-image icon.

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "html_path": ..., "body_path": ..., "manifest_path": ...,
     "sections_rendered": N, "sections_skipped_chart": [...], "sections_skipped_image": [...]}
"""

import argparse
import json
import os
import sys
import uuid

from jinja2 import Environment, FileSystemLoader, select_autoescape

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.brand import BRAND, FONT_STACK, LOGO_IMAGE_PATH, LOGO_MODE  # noqa: E402

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def emit(result: dict, exit_code: int = 0):
    print(json.dumps(result))
    sys.exit(exit_code)


def unique_cid(ref: str) -> str:
    return f"{ref}-{uuid.uuid4().hex[:8]}"


def join_with_accent(base: str, accent: str | None) -> str:
    return f"{base} {accent}" if accent else base


def build_plain_text(content: dict, sections: list) -> str:
    lines = [join_with_accent(content["headline"], content.get("headline_accent")), ""]
    lines.extend(content.get("intro_paragraphs", []))
    lines.append("")
    for i, section in enumerate(sections, start=1):
        lines.append(f"{i:02d} -- {section['label']}")
        lines.append(join_with_accent(section["heading"], section.get("heading_accent")))
        lines.extend(section.get("body_paragraphs", []))
        lines.append("")
    lines.extend(content.get("closing_paragraphs", []))
    if content.get("cta"):
        lines.append("")
        lines.append(f"{content['cta']['text']}: {content['cta']['url']}")
    if content.get("sources"):
        lines.append("")
        lines.append("Sources:")
        for source in content["sources"]:
            lines.append(f"- {source['title']}: {source['url']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--content", required=True)
    parser.add_argument("--charts-dir", required=True)
    parser.add_argument("--images-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--body-output", required=True)
    parser.add_argument("--manifest-output", required=True)
    args = parser.parse_args()

    with open(args.content, "r", encoding="utf-8") as f:
        content = json.load(f)

    manifest = []
    sections_skipped_chart = []
    sections_skipped_image = []
    rendered_sections = []

    # Attachment order must match the HTML's visual (DOM) order, not just be
    # "whatever order we happen to build it in" -- at least one real-world
    # mail relay (Microsoft Exchange, observed via a delivered .eml) appears
    # to pair inline images to <img> tags by position rather than by actual
    # Content-ID string when the two orders don't match, which silently
    # scrambles which image shows up where. The logo appears first in the
    # template (header), so it must be attached first here too.
    logo_cid = None
    if LOGO_MODE == "image" and LOGO_IMAGE_PATH:
        logo_abs_path = os.path.join(PROJECT_ROOT, LOGO_IMAGE_PATH)
        if os.path.isfile(logo_abs_path):
            logo_cid = unique_cid("logo")
            manifest.append({"path": logo_abs_path, "cid": logo_cid})

    for section in content.get("sections", []):
        rendered = dict(section)
        rendered["chart_cid"] = None
        rendered["image_cid"] = None

        chart_ref = section.get("chart_ref")
        if chart_ref:
            chart_path = os.path.join(args.charts_dir, f"{chart_ref}.png")
            if os.path.isfile(chart_path):
                rendered["chart_cid"] = unique_cid(chart_ref)
                manifest.append({"path": os.path.abspath(chart_path), "cid": rendered["chart_cid"]})
            else:
                sections_skipped_chart.append(section["id"])

        image_ref = section.get("image_ref")
        if image_ref:
            image_path = os.path.join(args.images_dir, f"{image_ref}.png")
            if os.path.isfile(image_path):
                rendered["image_cid"] = unique_cid(image_ref)
                manifest.append({"path": os.path.abspath(image_path), "cid": rendered["image_cid"]})
            else:
                sections_skipped_image.append(section["id"])

        rendered_sections.append(rendered)

    render_content = dict(content)
    render_content["sections"] = rendered_sections

    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html", "j2"]),
    )
    template = env.get_template("newsletter.html.j2")
    html = template.render(
        content=render_content,
        brand=BRAND,
        fonts=FONT_STACK,
        logo_mode=LOGO_MODE,
        logo_cid=logo_cid,
    )

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(html)

    body_text = build_plain_text(content, rendered_sections)
    os.makedirs(os.path.dirname(os.path.abspath(args.body_output)), exist_ok=True)
    with open(args.body_output, "w", encoding="utf-8") as f:
        f.write(body_text)

    os.makedirs(os.path.dirname(os.path.abspath(args.manifest_output)), exist_ok=True)
    with open(args.manifest_output, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    emit({
        "ok": True,
        "html_path": os.path.abspath(args.output),
        "body_path": os.path.abspath(args.body_output),
        "manifest_path": os.path.abspath(args.manifest_output),
        "sections_rendered": len(rendered_sections),
        "sections_skipped_chart": sections_skipped_chart,
        "sections_skipped_image": sections_skipped_image,
    })


if __name__ == "__main__":
    main()
