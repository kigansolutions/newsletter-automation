"""Shared brand constants for Kigan newsletter tooling.

Single source of truth imported by generate_chart.py, generate_image.py,
and build_newsletter_html.py so brand values never drift between them.

Values taken verbatim from Branding/Brand refernces/kigan-brand-reference.png,
the canonical "paste-ready" token sheet.
"""

BRAND = {
    "paper": "#FBF8F2",
    "paper_2": "#F3EEE4",
    "ink": "#191C1B",
    "ink_2": "#434946",
    "ink_3": "#767D79",
    "ink_4": "#A8AEA9",
    "deep_green": "#1E5C41",
    "green_deep": "#154732",
    "green_tint": "#E7EFE9",
    "sage": "#9CC3AE",
    "warning": "#8A6D1E",
    "danger": "#8A2E1E",
}

FONT_STACK = {
    "display": "Fraunces, Georgia, 'Times New Roman', serif",
    "body": "Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif",
    "mono": "'JetBrains Mono', 'Courier New', Courier, monospace",
}

# Sage fails 3:1 contrast against Paper, so it is never a primary data fill.
CHART_PALETTE = {
    "primary": BRAND["deep_green"],
    "secondary_muted": BRAND["ink_2"],
    "highlight": BRAND["ink"],
    "accent_stroke": BRAND["sage"],
    "background": BRAND["paper"],
    "gridline": BRAND["ink_4"],
    "text": BRAND["ink"],
    "source_note": BRAND["ink_3"],
}

IMAGE_STYLE_SUFFIX = (
    "editorial, minimalist flat illustration, muted color palette anchored "
    "on deep green (#1E5C41) and paper (#FBF8F2), no embedded text or "
    "letters, generous negative space, no shadows or gradients"
)

# "text" | "image" -- real exported mark lives at LOGO_IMAGE_PATH, resized
# from Branding/Logo/kigan-lockup-on-paper.png for email display. Attached
# directly as a local file by tools/send_gmail_draft.py (real multipart/
# related MIME with a matching Content-ID) -- no external hosting needed.
# (Two earlier approaches were tried and abandoned: the connected claude.ai
# Gmail MCP connector strips all <img> tags from htmlBody unconditionally,
# confirmed via raw MIME inspection of a delivered message, so no image
# host or model choice could ever have fixed that; and manually
# transcribing base64 image data through an LLM context for external
# hosting caused a real corruption bug. Talking to the Gmail API directly
# solves both. See workflows/send_newsletter.md for the full history.)
LOGO_MODE = "image"
LOGO_IMAGE_PATH = "Branding/exports/kigan-logo-lockup-email.png"
