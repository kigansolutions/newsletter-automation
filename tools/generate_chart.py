"""Render a branded PNG chart from structured data.

Usage:
    python tools/generate_chart.py --input <chart_id>.input.json --output <chart_id>.png [--width-px 1200] [--dpi 144]

Input JSON schema:
    {
      "chart_type": "bar" | "horizontal_bar" | "line" | "single_stat" | "stat_cards",
      "title": "string",
      "unit": "string|null",
      "series": [{"label": "string", "value": 0.0}],
      "points": [{"x": "string", "y": 0.0}] | null,
      "highlight_index": 0 | null,
      "source_note": "string|null"
    }

stat_cards uses a different series shape -- a row of 2-4 tile cards, each
with a big display value, a label, and a proportional progress bar:
    "series": [{"label": "string", "value": "string (display text, e.g. '170M+')", "progress": 0.0-1.0}]

Prints exactly one JSON result as the last line of stdout:
    {"ok": true, "path": ..., "width_px": ..., "height_px": ..., "bytes": ...}
    {"ok": false, "reason": "insufficient_data", "message": "..."}   (exit 0 -- expected outcome)
Any other failure is an uncaught exception (exit 1, traceback on stderr).
"""

import argparse
import json
import os
import sys
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.brand import CHART_PALETTE  # noqa: E402

VALID_CHART_TYPES = {"bar", "horizontal_bar", "line", "single_stat", "stat_cards"}


def emit(result: dict, exit_code: int = 0):
    print(json.dumps(result))
    sys.exit(exit_code)


def fmt_value(value: float, unit: str | None) -> str:
    text = f"{value:,.0f}" if value == int(value) else f"{value:,.1f}"
    return f"{text}{unit}" if unit else text


def render_bar(ax, data, horizontal: bool):
    series = data["series"]
    labels = [s["label"] for s in series]
    values = [s["value"] for s in series]
    highlight = data.get("highlight_index")
    colors = [
        CHART_PALETTE["highlight"] if i == highlight else CHART_PALETTE["primary"]
        for i in range(len(series))
    ]
    unit = data.get("unit")

    if horizontal:
        bars = ax.barh(labels, values, color=colors, height=0.6)
        ax.invert_yaxis()
        max_val = max(values) if values else 0
        for bar, value in zip(bars, values):
            ax.text(
                bar.get_width() + max_val * 0.02,
                bar.get_y() + bar.get_height() / 2,
                fmt_value(value, unit),
                va="center",
                ha="left",
                color=CHART_PALETTE["text"],
                fontsize=12,
            )
        ax.spines["left"].set_visible(False)
        ax.set_xticks([])
    else:
        bars = ax.bar(labels, values, color=colors, width=0.6)
        max_val = max(values) if values else 0
        for bar, value in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + max_val * 0.02,
                fmt_value(value, unit),
                va="bottom",
                ha="center",
                color=CHART_PALETTE["text"],
                fontsize=12,
            )
        ax.spines["bottom"].set_visible(False)
        ax.set_yticks([])

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(colors=CHART_PALETTE["text"], length=0, labelsize=12)


def render_line(ax, data):
    points = data["points"]
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    unit = data.get("unit")

    ax.plot(xs, ys, color=CHART_PALETTE["primary"], linewidth=2.5, marker="o", markersize=6)
    y_range = (max(ys) - min(ys)) or 1
    for x, y in zip(xs, ys):
        ax.text(
            x,
            y + y_range * 0.05,
            fmt_value(y, unit),
            ha="center",
            va="bottom",
            color=CHART_PALETTE["text"],
            fontsize=11,
        )

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.set_yticks([])
    ax.tick_params(colors=CHART_PALETTE["text"], length=0, labelsize=12)
    ax.grid(axis="x", color=CHART_PALETTE["gridline"], linewidth=0.8)
    ax.set_axisbelow(True)


def render_single_stat(fig, data):
    series = data["series"]
    value = series[0]["value"]
    unit = data.get("unit") or ""
    label = series[0]["label"]

    fig.text(0.5, 0.58, fmt_value(value, unit), ha="center", va="center",
              fontsize=64, color=CHART_PALETTE["primary"], fontweight="bold")
    fig.text(0.5, 0.30, label, ha="center", va="center",
              fontsize=18, color=CHART_PALETTE["text"])


def render_stat_cards(fig, data, width_px: int, dpi: int):
    series = data["series"]
    n = len(series)
    margin = 0.03
    gap = 0.025
    card_width = (1 - 2 * margin - (n - 1) * gap) / n
    card_top = 0.94
    card_bottom = 0.10
    card_height = card_top - card_bottom
    pad_frac = card_width * 0.12
    label_fontsize = 11.5
    available_width_px = (card_width - 2 * pad_frac) * width_px
    avg_char_width_px = label_fontsize * (dpi / 72) * 0.55
    label_chars_per_line = max(8, int(available_width_px / avg_char_width_px))

    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    for i, item in enumerate(series):
        x0 = margin + i * (card_width + gap)

        card = FancyBboxPatch(
            (x0, card_bottom), card_width, card_height,
            boxstyle="round,pad=0,rounding_size=0.018",
            linewidth=1.2, edgecolor=CHART_PALETTE["gridline"],
            facecolor=CHART_PALETTE["background"], zorder=1,
        )
        ax.add_patch(card)

        pad = pad_frac
        ax.text(
            x0 + pad, card_top - card_height * 0.28, str(item["value"]),
            fontsize=27, fontweight="bold", color=CHART_PALETTE["primary"],
            ha="left", va="top", zorder=2,
        )

        wrapped_label = "\n".join(textwrap.wrap(item["label"], width=label_chars_per_line)[:2])
        ax.text(
            x0 + pad, card_top - card_height * 0.52, wrapped_label,
            fontsize=label_fontsize, color=CHART_PALETTE["text"],
            ha="left", va="top", linespacing=1.4, zorder=2,
        )

        bar_y = card_bottom + card_height * 0.16
        bar_x0 = x0 + pad
        bar_w = card_width - 2 * pad
        bar_h = 0.022

        track = FancyBboxPatch(
            (bar_x0, bar_y), bar_w, bar_h,
            boxstyle="round,pad=0,rounding_size=0.011",
            linewidth=0, facecolor=CHART_PALETTE["gridline"], zorder=2,
        )
        ax.add_patch(track)

        progress = max(0.0, min(1.0, item.get("progress", 0.0)))
        fill_w = bar_w * progress
        if fill_w > bar_h:  # avoid a degenerate/invalid rounded box thinner than its own corner radius
            fill = FancyBboxPatch(
                (bar_x0, bar_y), fill_w, bar_h,
                boxstyle="round,pad=0,rounding_size=0.011",
                linewidth=0, facecolor=CHART_PALETTE["primary"], zorder=3,
            )
            ax.add_patch(fill)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--width-px", type=int, default=1200)
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    chart_type = data.get("chart_type")
    if chart_type not in VALID_CHART_TYPES:
        emit({"ok": False, "reason": "insufficient_data",
              "message": f"unsupported chart_type {chart_type!r}, expected one of {sorted(VALID_CHART_TYPES)}"})

    if chart_type in ("bar", "horizontal_bar"):
        series = data.get("series") or []
        if len(series) < 2:
            emit({"ok": False, "reason": "insufficient_data",
                  "message": f"{chart_type} needs at least 2 series entries, got {len(series)}"})
    elif chart_type == "line":
        points = data.get("points") or []
        if len(points) < 2:
            emit({"ok": False, "reason": "insufficient_data",
                  "message": f"line chart needs at least 2 points, got {len(points)}"})
    elif chart_type == "single_stat":
        series = data.get("series") or []
        if len(series) < 1:
            emit({"ok": False, "reason": "insufficient_data",
                  "message": "single_stat needs exactly 1 series entry, got 0"})
    elif chart_type == "stat_cards":
        series = data.get("series") or []
        if not (2 <= len(series) <= 4):
            emit({"ok": False, "reason": "insufficient_data",
                  "message": f"stat_cards needs 2-4 series entries, got {len(series)}"})

    width_in = args.width_px / args.dpi
    if chart_type == "single_stat":
        height_in = width_in * 0.5
    elif chart_type == "stat_cards":
        height_in = width_in * 0.35
    else:
        height_in = width_in * 9 / 16

    fig = plt.figure(figsize=(width_in, height_in), dpi=args.dpi)
    fig.patch.set_facecolor(CHART_PALETTE["background"])

    if chart_type == "single_stat":
        render_single_stat(fig, data)
    elif chart_type == "stat_cards":
        render_stat_cards(fig, data, args.width_px, args.dpi)
    else:
        ax = fig.add_axes((0.08, 0.18, 0.88, 0.62))
        ax.set_facecolor(CHART_PALETTE["background"])
        title = data.get("title")
        if title:
            ax.set_title(title, color=CHART_PALETTE["text"], fontsize=15, pad=14, loc="left")
        if chart_type == "bar":
            render_bar(ax, data, horizontal=False)
        elif chart_type == "horizontal_bar":
            render_bar(ax, data, horizontal=True)
        elif chart_type == "line":
            render_line(ax, data)

    source_note = data.get("source_note")
    if source_note:
        fig.text(0.08, 0.05, source_note, color=CHART_PALETTE["source_note"], fontsize=9, family="monospace")

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    fig.savefig(args.output, facecolor=CHART_PALETTE["background"], transparent=False)
    plt.close(fig)

    width_px, height_px = fig.canvas.get_width_height()
    emit({
        "ok": True,
        "path": os.path.abspath(args.output),
        "width_px": width_px,
        "height_px": height_px,
        "bytes": os.path.getsize(args.output),
    })


if __name__ == "__main__":
    main()
