"""Unit tests for time parsing, SQLite storage, and bot keyboards."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from babyfeedbot.charts import render_feed_chart_png, render_unicode_chart
from babyfeedbot.config import _read_env_int
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.keyboards import (
    charts_keyboard,
    feed_amount_keyboard,
    main_floater_keyboard,
    manual_time_keyboard,
    more_keyboard,
    time_choice_keyboard,
)
from babyfeedbot.time_utils import LOCAL_TZ, format_local, parse_manual_time


class TestTimeUtils(unittest.TestCase):
    def test_parse_manual_time_formats(self) -> None:
        ref = datetime(2026, 11, 30, 19, 0, tzinfo=LOCAL_TZ)

        self.assertEqual(
            parse_manual_time("18:30", ref),
            datetime(2026, 11, 30, 18, 30, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(
            parse_manual_time("6:15 PM", ref),
            datetime(2026, 11, 30, 18, 15, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(
            parse_manual_time("-20m", ref),
            datetime(2026, 11, 30, 18, 40, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(
            parse_manual_time("-1h30m", ref),
            datetime(2026, 11, 30, 17, 30, tzinfo=LOCAL_TZ),
        )
        self.assertEqual(
            parse_manual_time("23:30", ref),
            datetime(2026, 11, 29, 23, 30, tzinfo=LOCAL_TZ),
        )

    def test_format_local(self) -> None:
        dt = datetime(2026, 11, 30, 19, 5, tzinfo=LOCAL_TZ)
        formatted = format_local(dt)
        self.assertTrue(formatted.startswith("7:05 PM "))


class TestDatabase(unittest.TestCase):
    def test_log_summary_sleep_wake_delete_and_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = BabyTrackerDB(Path(tmpdir) / "test.db")
            chat_id = -100123456
            t1 = datetime(2026, 11, 30, 14, 0, tzinfo=LOCAL_TZ)
            t2 = datetime(2026, 11, 30, 15, 30, tzinfo=LOCAL_TZ)
            t3 = datetime(2026, 11, 30, 16, 0, tzinfo=LOCAL_TZ)

            r_feed = db.log_event(
                chat_id=chat_id,
                user_id=1,
                user_name="Alice",
                event_type="feed",
                event_time=t1,
                amount_ml=80,
            )
            db.log_event(
                chat_id=chat_id,
                user_id=2,
                user_name="Bob",
                event_type="sleep",
                event_time=t1,
            )
            self.assertEqual(db.get_last_sleep_before(chat_id, t2), t1)

            db.log_event(
                chat_id=chat_id,
                user_id=2,
                user_name="Bob",
                event_type="wake",
                event_time=t2,
            )
            self.assertIsNone(db.get_last_sleep_before(chat_id, t3))

            db.log_event(
                chat_id=chat_id,
                user_id=1,
                user_name="Alice",
                event_type="diaper",
                event_time=t3,
            )
            db.log_event(
                chat_id=chat_id,
                user_id=1,
                user_name="Alice",
                event_type="poop",
                event_time=t3,
            )

            summary = db.get_today_summary(chat_id, reference=t3)
            self.assertEqual(summary["feed_count"], 1)
            self.assertEqual(summary["feed_total_ml"], 80.0)
            self.assertEqual(summary["diaper_count"], 1)
            self.assertEqual(summary["poop_count"], 1)

            csv_text = db.export_csv_bytes(chat_id).decode("utf-8")
            self.assertIn("feed,80.0,Alice", csv_text)

            deleted = db.delete_event_by_id(chat_id, r_feed.id)
            self.assertIsNotNone(deleted)
            self.assertEqual(deleted.id, r_feed.id)

            removed = db.undo_last_event(chat_id)
            self.assertIsNotNone(removed)
            self.assertEqual(removed.event_type, "poop")


class TestKeyboards(unittest.TestCase):
    def test_even_button_grids(self) -> None:
        for kb in (
            main_floater_keyboard(),
            feed_amount_keyboard(),
            time_choice_keyboard("feed", 80),
            manual_time_keyboard("feed", 80),
            more_keyboard(),
            charts_keyboard(),
        ):
            for row in kb["inline_keyboard"]:
                self.assertEqual(len(row), 2)


class TestCharts(unittest.TestCase):
    def test_png_and_unicode_charts(self) -> None:
        sample = [
            {"date_label": f"Nov {10 + i:02d}", "feed_total_ml": 500 + i * 35}
            for i in range(30)
        ]
        for n in (7, 14, 30):
            png = render_feed_chart_png(sample[:n], tz_name="GMT")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertIn(b"IHDR", png)
            self.assertTrue(png.endswith(b"IEND\xaeB`\x82"))

        text = render_unicode_chart(sample[:7])
        self.assertIn("mL", text)


class TestConfig(unittest.TestCase):
    def test_read_env_int_guards(self) -> None:
        os.environ["TEST_INT_BAD"] = "abc"
        os.environ["TEST_INT_NEG"] = "-5"
        try:
            self.assertEqual(_read_env_int("TEST_INT_BAD", 30, min_value=1), 30)
            self.assertEqual(_read_env_int("TEST_INT_NEG", 7, min_value=1), 1)
        finally:
            os.environ.pop("TEST_INT_BAD", None)
            os.environ.pop("TEST_INT_NEG", None)


if __name__ == "__main__":
    unittest.main()
