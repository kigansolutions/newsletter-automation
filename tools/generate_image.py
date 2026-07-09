"""Generate a branded AI concept image via OpenRouter's unified image API.

Usage:
    python tools/generate_image.py --prompt "<text>" --output <image_id>.png [--aspect 16:9] [--model x-ai/grok-imagine-image-quality]
    python tools/generate_image.py --prompt-file <path> --output <image_id>.png

Reads OPENROUTER_API_KEY from .env.

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "path": ..., "width_px": ..., "height_px": ..., "bytes": ..., "model": ...}
    {"ok": false, "reason": "rate_limited"|"api_error"|"safety_block", "message": "..."}   (exit 0)
Exit 1 only on a genuine setup crash (missing key, bad args, unreadable prompt file).
"""

import argparse
import io
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.brand import IMAGE_STYLE_SUFFIX  # noqa: E402

from dotenv import load_dotenv  # noqa: E402
from PIL import Image  # noqa: E402

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

API_URL = "https://openrouter.ai/api/v1/images"
DEFAULT_MODEL = "google/gemini-3.1-flash-lite-image"
# 1K, not 2K: gemini-3.1-flash-lite-image only accepts "1K" (errors on "2K"
# with `resolution: not supported`), and grok-imagine-image-quality accepts
# 1K too, so this stays a safe default across either model. Output gets
# downsized to MAX_LONG_EDGE_PX afterward regardless, so 1K loses nothing.
DEFAULT_RESOLUTION = "1K"

MAX_LONG_EDGE_PX = 1200
TARGET_MAX_BYTES = 500_000


def emit(result: dict, exit_code: int = 0):
    print(json.dumps(result))
    sys.exit(exit_code)


def classify_error(status_code: int, message: str) -> str:
    if status_code == 429:
        return "rate_limited"
    if status_code == 400 and any(kw in message.upper() for kw in ("SAFETY", "POLICY", "BLOCK")):
        return "safety_block"
    return "api_error"


def compress_to_target(image: Image.Image, output_path: str) -> int:
    image.thumbnail((MAX_LONG_EDGE_PX, MAX_LONG_EDGE_PX), Image.LANCZOS)

    png_buf = io.BytesIO()
    image.save(png_buf, format="PNG", optimize=True)
    if png_buf.tell() <= TARGET_MAX_BYTES:
        with open(output_path, "wb") as f:
            f.write(png_buf.getvalue())
        return png_buf.tell()

    for quality in (85, 75, 65):
        jpg_buf = io.BytesIO()
        image.convert("RGB").save(jpg_buf, format="JPEG", quality=quality, optimize=True)
        if jpg_buf.tell() <= TARGET_MAX_BYTES:
            with open(output_path, "wb") as f:
                f.write(jpg_buf.getvalue())
            return jpg_buf.tell()

    with open(output_path, "wb") as f:
        f.write(jpg_buf.getvalue())
    return jpg_buf.tell()


def main():
    parser = argparse.ArgumentParser()
    prompt_group = parser.add_mutually_exclusive_group(required=True)
    prompt_group.add_argument("--prompt")
    prompt_group.add_argument("--prompt-file")
    parser.add_argument("--output", required=True)
    parser.add_argument("--aspect", default="16:9")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--resolution", default=DEFAULT_RESOLUTION)
    args = parser.parse_args()

    if args.prompt_file:
        with open(args.prompt_file, "r", encoding="utf-8") as f:
            prompt_text = f.read().strip()
    else:
        prompt_text = args.prompt

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("OPENROUTER_API_KEY not set in .env", file=sys.stderr)
        sys.exit(1)

    full_prompt = f"{prompt_text}, {IMAGE_STYLE_SUFFIX}"

    try:
        response = requests.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": args.model,
                "prompt": full_prompt,
                "resolution": args.resolution,
                "aspect_ratio": args.aspect,
                "n": 1,
                "output_format": "png",
            },
            timeout=120,
        )
    except requests.RequestException as exc:
        print(f"Network error calling OpenRouter: {exc}", file=sys.stderr)
        sys.exit(1)

    if response.status_code != 200:
        emit({"ok": False, "reason": classify_error(response.status_code, response.text), "message": response.text[:2000]})

    payload = response.json()
    images = payload.get("data") or []
    if not images or "b64_json" not in images[0]:
        emit({"ok": False, "reason": "api_error", "message": f"no image data in response: {json.dumps(payload)[:2000]}"})

    import base64
    image_bytes = base64.b64decode(images[0]["b64_json"])

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    image = Image.open(io.BytesIO(image_bytes))
    final_bytes = compress_to_target(image, args.output)

    with Image.open(args.output) as saved:
        width_px, height_px = saved.size

    emit({
        "ok": True,
        "path": os.path.abspath(args.output),
        "width_px": width_px,
        "height_px": height_px,
        "bytes": final_bytes,
        "model": args.model,
    })


if __name__ == "__main__":
    main()
