"""Unit tests for time parsing, SQLite storage/migration, charts, and bot flows."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from babyfeedbot import config, handlers
from babyfeedbot.charts import (
    CHART_METRICS,
    render_metric_chart_png,
    render_unicode_chart,
)
from babyfeedbot.config import _read_env_int
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.keyboards import (
    breast_milk_mode_keyboard,
    chart_metric_keyboard,
    chart_range_keyboard,
    feed_amount_keyboard,
    feed_duration_keyboard,
    feed_source_keyboard,
    main_floater_keyboard,
    med_choice_keyboard,
    med_dose_keyboard,
    more_keyboard,
    optional_step_keyboard,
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
    def test_log_summary_sleep_duration_delete_and_undo(self) -> None:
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
                feed_source="formula",
                comment="finished bottle",
            )
            db.log_event(
                chat_id=chat_id,
                user_id=1,
                user_name="Alice",
                event_type="feed",
                event_time=t1,
                duration_min=15,
                feed_source="breast_milk",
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
                weight_g=45,
            )
            db.log_event(
                chat_id=chat_id,
                user_id=1,
                user_name="Alice",
                event_type="meds",
                event_time=t3,
                med_name="Vitamin D",
                med_dose="1 drop (400 IU)",
                comment="morning drop",
            )

            summary = db.get_today_summary(chat_id, reference=t3)
            self.assertEqual(summary["feed_count"], 1)
            self.assertEqual(summary["feed_total_ml"], 80.0)
            self.assertEqual(summary["nursing_count"], 1)
            self.assertEqual(summary["nursing_total_min"], 15.0)
            self.assertEqual(summary["diaper_count"], 1)
            self.assertEqual(summary["meds_count"], 1)
            self.assertEqual(summary["sleep_total_seconds"], 5400.0)

            csv_text = db.export_csv_bytes(chat_id).decode("utf-8")
            self.assertIn("formula,80.0,,,,,finished bottle", csv_text)
            self.assertIn("diaper,,,,45.0,,,,", csv_text)
            self.assertIn("meds,,,,,Vitamin D,1 drop (400 IU),morning drop", csv_text)

            deleted = db.delete_event_by_id(chat_id, r_feed.id)
            self.assertIsNotNone(deleted)
            self.assertEqual(deleted.id, r_feed.id)

            removed = db.undo_last_event(chat_id)
            self.assertIsNotNone(removed)
            self.assertEqual(removed.event_type, "meds")

    def test_v2_to_v3_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy.db"
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        user_name TEXT NOT NULL,
                        event_type TEXT NOT NULL
                            CHECK(event_type IN ('feed', 'diaper', 'sleep', 'wake', 'poop')),
                        amount_ml REAL,
                        event_time_utc TEXT NOT NULL,
                        event_time_est TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO events (
                        chat_id, user_id, user_name, event_type, amount_ml,
                        event_time_utc, event_time_est, created_at_utc
                    ) VALUES (-1001, 1, 'Alice', 'feed', 60, '2026-11-30T10:00:00+00:00',
                              '2026-11-30T05:00:00-05:00', '2026-11-30T10:00:00+00:00')
                    """
                )
            db = BabyTrackerDB(db_path)
            rec = db.log_event(
                chat_id=-1001,
                user_id=1,
                user_name="Alice",
                event_type="meds",
                event_time=datetime(2026, 11, 30, 12, 0, tzinfo=LOCAL_TZ),
                comment="Vit D",
            )
            self.assertEqual(rec.event_type, "meds")
            self.assertEqual(len(db.get_recent_events(-1001)), 2)


class TestKeyboards(unittest.TestCase):
    def test_button_grids_no_back(self) -> None:
        for kb in (
            main_floater_keyboard(),
            feed_source_keyboard(),
            breast_milk_mode_keyboard(),
            feed_amount_keyboard(),
            feed_duration_keyboard(),
            med_choice_keyboard(),
            med_dose_keyboard("Vitamin D"),
            med_dose_keyboard("Acetaminophen"),
            time_choice_keyboard(),
            optional_step_keyboard(include_weight=True),
            optional_step_keyboard(include_weight=False),
            more_keyboard(),
            chart_metric_keyboard(),
            chart_range_keyboard("sleep"),
        ):
            rows = kb["inline_keyboard"]
            for idx, row in enumerate(rows):
                for btn in row:
                    self.assertNotIn("⬅️ Back", btn["text"])
                if idx == len(rows) - 1 and len(row) == 1:
                    self.assertEqual(row[0]["callback_data"], "nav:cancel")
                else:
                    self.assertEqual(len(row), 2)


class TestCharts(unittest.TestCase):
    def test_all_metrics_png_and_unicode(self) -> None:
        sample = [
            {
                "date_label": f"Nov {10 + i:02d}",
                "feed_total_ml": 500 + i * 35,
                "sleep_hours": 11.5,
                "diaper_count": 6,
                "poop_count": 2,
                "meds_count": 1,
            }
            for i in range(30)
        ]
        for metric in CHART_METRICS:
            png = render_metric_chart_png(sample[:14], metric=metric, tz_name="GMT")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(png.endswith(b"IEND\xaeB`\x82"))
            txt = render_unicode_chart(sample[:7], metric=metric)
            self.assertTrue(len(txt) > 0)


class TestHandlersFlow(unittest.TestCase):
    def test_user_typed_time_and_comment_deleted(self) -> None:
        orig_allowed = config.ALLOWED_CHAT_IDS
        config.ALLOWED_CHAT_IDS = {-100999}
        handlers.DRAFTS.clear()
        handlers.LAST_FLOATER_MSG_ID.clear()
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                db = BabyTrackerDB(Path(tmpdir) / "flow.db")
                deleted_ids: list[int] = []

                class MockBot:
                    def __init__(self) -> None:
                        self.mid = 100

                    def answer_callback_query(self, qid: str) -> None:
                        pass

                    def delete_message_safe(self, cid: int, mid: int | None) -> None:
                        if mid is not None:
                            deleted_ids.append(mid)

                    def edit_message_text(self, cid: int, mid: int, text: str, **kw) -> None:
                        pass

                    def send_message(self, cid: int, text: str, **kw) -> dict:
                        self.mid += 1
                        return {"message_id": self.mid}

                mb = MockBot()
                u = {"id": 7, "first_name": "Alice"}

                def cb(data: str) -> None:
                    handlers.handle_callback(
                        mb,
                        db,
                        {"id": "1", "from": u, "message": {"message_id": 10, "chat": {"id": -100999}}, "data": data},
                    )

                cb("act:diaper")
                cb("time:other")
                handlers.handle_message(
                    mb,
                    db,
                    {"message_id": 501, "chat": {"id": -100999}, "from": u, "text": "4:05 AM"},
                )
                cb("opt:weight")
                handlers.handle_message(
                    mb,
                    db,
                    {"message_id": 502, "chat": {"id": -100999}, "from": u, "text": "45"},
                )
                cb("opt:comment")
                handlers.handle_message(
                    mb,
                    db,
                    {"message_id": 503, "chat": {"id": -100999}, "from": u, "text": "wet"},
                )

                self.assertIn(501, deleted_ids)
                self.assertIn(502, deleted_ids)
                self.assertIn(503, deleted_ids)
                recs = db.get_recent_events(-100999)
                self.assertEqual(len(recs), 1)
                self.assertEqual(recs[0].weight_g, 45.0)
                self.assertEqual(recs[0].comment, "wet")
        finally:
            config.ALLOWED_CHAT_IDS = orig_allowed
            handlers.DRAFTS.clear()
            handlers.LAST_FLOATER_MSG_ID.clear()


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
