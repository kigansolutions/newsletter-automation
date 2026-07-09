"""Upload a local image to Cloudinary and return its public CDN URL.

Usage:
    python tools/upload_image.py --file <path/to/image.png> --public-id <slug>

Reads CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, CLOUDINARY_API_SECRET from
.env. Plain signed REST call (no SDK) -- the file is read and uploaded
directly from disk, so no one has to carry image bytes through an LLM
context window to get them hosted.

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "url": "<secure_url>", "public_id": ..., "bytes": ...}
    {"ok": false, "reason": "api_error", "message": "..."}   (exit 0)
Exit 1 only on a genuine setup crash (missing .env keys, file not found).
"""

import argparse
import hashlib
import json
import os
import sys
import time

import requests
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

UPLOAD_URL_TEMPLATE = "https://api.cloudinary.com/v1_1/{cloud_name}/image/upload"


def emit(result: dict, exit_code: int = 0):
    print(json.dumps(result))
    sys.exit(exit_code)


def sign_params(params: dict, api_secret: str) -> str:
    to_sign = "&".join(f"{key}={params[key]}" for key in sorted(params))
    return hashlib.sha1((to_sign + api_secret).encode("utf-8")).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--public-id", required=True)
    parser.add_argument("--folder", default="kigan-newsletter")
    args = parser.parse_args()

    if not os.path.isfile(args.file):
        print(f"File not found: {args.file}", file=sys.stderr)
        sys.exit(1)

    cloud_name = os.environ.get("CLOUDINARY_CLOUD_NAME")
    api_key = os.environ.get("CLOUDINARY_API_KEY")
    api_secret = os.environ.get("CLOUDINARY_API_SECRET")
    if not all([cloud_name, api_key, api_secret]):
        print("CLOUDINARY_CLOUD_NAME / CLOUDINARY_API_KEY / CLOUDINARY_API_SECRET not set in .env", file=sys.stderr)
        sys.exit(1)

    timestamp = int(time.time())
    params_to_sign = {"public_id": args.public_id, "folder": args.folder, "timestamp": timestamp}
    signature = sign_params(params_to_sign, api_secret)

    try:
        with open(args.file, "rb") as f:
            response = requests.post(
                UPLOAD_URL_TEMPLATE.format(cloud_name=cloud_name),
                data={
                    "api_key": api_key,
                    "timestamp": timestamp,
                    "public_id": args.public_id,
                    "folder": args.folder,
                    "signature": signature,
                },
                files={"file": f},
                timeout=60,
            )
    except requests.RequestException as exc:
        print(f"Network error calling Cloudinary: {exc}", file=sys.stderr)
        sys.exit(1)

    if response.status_code != 200:
        emit({"ok": False, "reason": "api_error", "message": response.text[:2000]})

    payload = response.json()
    emit({
        "ok": True,
        "url": payload["secure_url"],
        "public_id": payload["public_id"],
        "bytes": payload["bytes"],
    })


if __name__ == "__main__":
    main()
