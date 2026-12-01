"""Zero-dependency pure-Python PNG & Unicode chart generator (stdlib only)."""

from __future__ import annotations

import struct
import zlib
from typing import Iterable

_FONT_3X5: dict[str, tuple[int, ...]] = {
    "0": (0b111, 0b101, 0b101, 0b101, 0b111),
    "1": (0b010, 0b110, 0b010, 0b010, 0b111),
    "2": (0b111, 0b001, 0b111, 0b100, 0b111),
    "3": (0b111, 0b001, 0b111, 0b001, 0b111),
    "4": (0b101, 0b101, 0b111, 0b001, 0b001),
    "5": (0b111, 0b100, 0b111, 0b001, 0b111),
    "6": (0b111, 0b100, 0b111, 0b101, 0b111),
    "7": (0b111, 0b001, 0b001, 0b010, 0b010),
    "8": (0b111, 0b101, 0b111, 0b101, 0b111),
    "9": (0b111, 0b101, 0b111, 0b001, 0b111),
    "A": (0b010, 0b101, 0b111, 0b101, 0b101),
    "B": (0b110, 0b101, 0b110, 0b101, 0b110),
    "C": (0b111, 0b100, 0b100, 0b100, 0b111),
    "D": (0b110, 0b101, 0b101, 0b101, 0b110),
    "E": (0b111, 0b100, 0b110, 0b100, 0b111),
    "F": (0b111, 0b100, 0b110, 0b100, 0b100),
    "G": (0b111, 0b100, 0b101, 0b101, 0b111),
    "H": (0b101, 0b101, 0b111, 0b101, 0b101),
    "I": (0b111, 0b010, 0b010, 0b010, 0b111),
    "K": (0b101, 0b101, 0b110, 0b101, 0b101),
    "L": (0b100, 0b100, 0b100, 0b100, 0b111),
    "M": (0b101, 0b111, 0b111, 0b101, 0b101),
    "N": (0b101, 0b111, 0b111, 0b111, 0b101),
    "O": (0b111, 0b101, 0b101, 0b101, 0b111),
    "P": (0b111, 0b101, 0b111, 0b100, 0b100),
    "R": (0b110, 0b101, 0b110, 0b101, 0b101),
    "S": (0b111, 0b100, 0b111, 0b001, 0b111),
    "T": (0b111, 0b010, 0b010, 0b010, 0b010),
    "U": (0b101, 0b101, 0b101, 0b101, 0b111),
    "V": (0b101, 0b101, 0b101, 0b101, 0b010),
    "W": (0b101, 0b101, 0b111, 0b111, 0b101),
    "Y": (0b101, 0b101, 0b010, 0b010, 0b010),
    "-": (0b000, 0b000, 0b111, 0b000, 0b000),
    "/": (0b001, 0b001, 0b010, 0b100, 0b100),
    ":": (0b000, 0b010, 0b000, 0b010, 0b000),
    "(": (0b010, 0b100, 0b100, 0b100, 0b010),
    ")": (0b010, 0b001, 0b001, 0b001, 0b010),
    ".": (0b000, 0b000, 0b000, 0b000, 0b010),
    " ": (0b000, 0b000, 0b000, 0b000, 0b000),
}

_BG = (18, 24, 38)
_GRID = (40, 50, 72)
_AXIS = (110, 125, 155)
_AVG_LINE = (251, 191, 36)
_TEXT = (226, 232, 240)
_MUTED = (148, 163, 184)

CHART_METRICS: dict[str, dict] = {
    "feed": {
        "key": "feed_total_ml",
        "title": "DAILY FEED ML",
        "label": "🍼 Feed (mL)",
        "unit": "ML",
        "display_unit": "mL",
        "color": (56, 189, 248),
        "min_y": 200,
        "step": 100,
    },
    "sleep": {
        "key": "sleep_hours",
        "title": "DAILY SLEEP HRS",
        "label": "😴 Sleep (hrs)",
        "unit": "HR",
        "display_unit": "h",
        "color": (167, 139, 250),
        "min_y": 8,
        "step": 4,
    },
    "diaper": {
        "key": "diaper_count",
        "title": "DAILY DIAPERS",
        "label": "🧷 Diapers",
        "unit": "",
        "display_unit": "",
        "color": (52, 211, 153),
        "min_y": 4,
        "step": 2,
    },
    "poop": {
        "key": "poop_count",
        "title": "DAILY POOPS",
        "label": "💩 Poops",
        "unit": "",
        "display_unit": "",
        "color": (251, 146, 60),
        "min_y": 4,
        "step": 2,
    },
    "meds": {
        "key": "meds_count",
        "title": "DAILY MEDS",
        "label": "💊 Meds",
        "unit": "",
        "display_unit": "",
        "color": (244, 114, 182),
        "min_y": 4,
        "step": 2,
    },
}


class _Canvas:
    """Minimal RGB pixel buffer that encodes directly to PNG."""

    def __init__(self, width: int, height: int, bg: tuple[int, int, int]) -> None:
        self.width = width
        self.height = height
        self.buf = bytearray(bg * (width * height))

    def fill_rect(
        self, x0: int, y0: int, x1: int, y1: int, color: tuple[int, int, int]
    ) -> None:
        cx0 = max(0, x0)
        cy0 = max(0, y0)
        cx1 = min(self.width, x1)
        cy1 = min(self.height, y1)
        if cx0 >= cx1 or cy0 >= cy1:
            return
        row_bytes = bytes(color) * (cx1 - cx0)
        stride = self.width * 3
        for y in range(cy0, cy1):
            start = y * stride + cx0 * 3
            self.buf[start : start + len(row_bytes)] = row_bytes

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        color: tuple[int, int, int],
        scale: int = 2,
    ) -> None:
        cursor = x
        for ch in text.upper():
            glyph = _FONT_3X5.get(ch, _FONT_3X5[" "])
            for row_i, bits in enumerate(glyph):
                for col_i in range(3):
                    if bits & (1 << (2 - col_i)):
                        self.fill_rect(
                            cursor + col_i * scale,
                            y + row_i * scale,
                            cursor + (col_i + 1) * scale,
                            y + (row_i + 1) * scale,
                            color,
                        )
            cursor += 4 * scale

    def to_png(self) -> bytes:
        stride = self.width * 3
        raw = bytearray()
        for y in range(self.height):
            raw.append(0)
            start = y * stride
            raw.extend(self.buf[start : start + stride])

        def _chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack("!I", len(data))
                + tag
                + data
                + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        ihdr = struct.pack("!IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
            + _chunk(b"IEND", b"")
        )


def _fmt_val(val: float, is_float: bool) -> str:
    if is_float and not float(val).is_integer():
        return f"{val:.1f}"
    return str(int(round(val)))


def render_metric_chart_png(
    days_newest_first: Iterable[dict],
    metric: str = "feed",
    tz_name: str = "GMT",
) -> bytes:
    """Render a bar chart PNG for any metric (feed, sleep, diaper, poop, meds)."""
    cfg = CHART_METRICS[metric]
    key = cfg["key"]
    is_float = metric == "sleep"

    days = list(reversed(list(days_newest_first)))
    n = max(1, len(days))

    width, height = 760, 380
    left, right, top, bottom = 72, 24, 52, 54
    plot_w = width - left - right
    plot_h = height - top - bottom

    canvas = _Canvas(width, height, _BG)

    values = [float(d.get(key, 0.0)) for d in days]
    max_val = max(values) if values else 0.0
    step = cfg["step"]
    y_max = max(cfg["min_y"], int(((max_val * 1.15) // step + 1) * step))
    avg_val = sum(values) / n if n else 0.0

    canvas.draw_text(
        left,
        16,
        f"{cfg['title']} - LAST {n} DAYS ({tz_name})",
        _TEXT,
        scale=2,
    )
    avg_txt = f"AVG:{_fmt_val(avg_val, is_float)}{cfg['unit']}"
    canvas.draw_text(width - 185, 18, avg_txt, _AVG_LINE, scale=2)

    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = top + int(plot_h * (1.0 - frac))
        line_color = _AXIS if frac == 0.0 else _GRID
        canvas.fill_rect(left, y, width - right, y + 1, line_color)
        tick_val = _fmt_val(y_max * frac, is_float and y_max <= 12)
        canvas.draw_text(10, y - 5, tick_val, _MUTED, scale=2)

    slot_w = plot_w / n
    bar_w = max(4, int(slot_w * 0.62))
    label_step = 1 if n <= 10 else (2 if n <= 16 else 5)

    for idx, day in enumerate(days):
        val = float(day.get(key, 0.0))
        x_center = int(left + (idx + 0.5) * slot_w)
        x0 = x_center - bar_w // 2
        x1 = x0 + bar_w
        bar_h = int((val / y_max) * plot_h) if y_max > 0 else 0
        y0 = top + plot_h - bar_h
        y1 = top + plot_h
        if bar_h > 0:
            canvas.fill_rect(x0, y0, x1, y1, cfg["color"])

        if n <= 14 and val > 0:
            val_str = _fmt_val(val, is_float)
            tx = x_center - (len(val_str) * 4)
            canvas.draw_text(tx, max(top + 2, y0 - 12), val_str, _TEXT, scale=1)

        if idx % label_step == 0 or idx == n - 1:
            short_date = day["date_label"].split()[-1]
            tx = x_center - (len(short_date) * 4)
            canvas.draw_text(tx, height - bottom + 12, short_date, _MUTED, scale=2)

    if avg_val > 0:
        avg_y = top + int(plot_h * (1.0 - min(1.0, avg_val / y_max)))
        for x in range(left, width - right, 10):
            canvas.fill_rect(x, avg_y, min(x + 6, width - right), avg_y + 2, _AVG_LINE)

    return canvas.to_png()


def render_feed_chart_png(
    days_newest_first: Iterable[dict],
    tz_name: str = "GMT",
) -> bytes:
    """Backward-compatible wrapper for daily feed mL chart."""
    return render_metric_chart_png(days_newest_first, metric="feed", tz_name=tz_name)


def render_unicode_chart(
    days_newest_first: Iterable[dict],
    metric: str = "feed",
) -> str:
    """Render a compact Unicode bar chart string for any metric."""
    cfg = CHART_METRICS[metric]
    key = cfg["key"]
    is_float = metric == "sleep"
    unit = f" {cfg['display_unit']}" if cfg["display_unit"] else ""

    days = list(reversed(list(days_newest_first)))
    max_val = max((float(d.get(key, 0.0)) for d in days), default=0.0)
    blocks = " ▁▂▃▄▅▆▇█"
    lines = []
    for d in days:
        val = float(d.get(key, 0.0))
        ratio = (val / max_val) if max_val > 0 else 0.0
        filled = int(round(ratio * 8))
        bar = "█" * filled + "░" * (8 - filled)
        if val > 0 and filled == 0:
            bar = blocks[1] + "░" * 7
        lines.append(f"`{d['date_label']}` {bar} *{_fmt_val(val, is_float)}{unit}*")
    return "\n".join(lines)
