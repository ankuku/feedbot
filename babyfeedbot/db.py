"""SQLite storage for baby feed, diaper, sleep, wake, poop, and meds events."""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from babyfeedbot.config import DATA_DIR
from babyfeedbot.time_utils import LOCAL_TZ, now_local, to_local_iso, to_utc_iso

DEFAULT_DB_PATH = DATA_DIR / "baby_tracker.db"

_EVENTS_TABLE_SQL = """
CREATE TABLE {table_name} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    event_type TEXT NOT NULL
        CHECK(event_type IN ('feed', 'diaper', 'sleep', 'wake', 'poop', 'meds')),
    amount_ml REAL,
    feed_source TEXT,
    duration_min REAL,
    weight_g REAL,
    med_name TEXT,
    med_dose TEXT,
    comment TEXT,
    event_time_utc TEXT NOT NULL,
    event_time_est TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class EventRecord:
    """Represents a logged baby care event."""

    id: int
    chat_id: int
    user_id: int
    user_name: str
    event_type: str
    amount_ml: Optional[float]
    event_time_utc: str
    event_time_est: str
    feed_source: Optional[str] = None
    duration_min: Optional[float] = None
    weight_g: Optional[float] = None
    med_name: Optional[str] = None
    med_dose: Optional[str] = None
    comment: Optional[str] = None


class BabyTrackerDB:
    """Lightweight SQLite wrapper for baby tracking events."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='events'"
            ).fetchone()
            if not row:
                conn.execute(_EVENTS_TABLE_SQL.format(table_name="events"))
            elif "'meds'" not in (row["sql"] or ""):
                # Non-destructive migration to add 'meds' CHECK and v0.3.0 columns
                cols = {
                    r["name"]
                    for r in conn.execute("PRAGMA table_info(events)").fetchall()
                }
                conn.execute("DROP TABLE IF EXISTS events_v3")
                conn.execute(_EVENTS_TABLE_SQL.format(table_name="events_v3"))
                select_exprs = [
                    "id",
                    "chat_id",
                    "user_id",
                    "user_name",
                    "event_type",
                    "amount_ml",
                    "feed_source" if "feed_source" in cols else "NULL",
                    "duration_min" if "duration_min" in cols else "NULL",
                    "weight_g" if "weight_g" in cols else "NULL",
                    "med_name" if "med_name" in cols else "NULL",
                    "med_dose" if "med_dose" in cols else "NULL",
                    "comment" if "comment" in cols else "NULL",
                    "event_time_utc",
                    "event_time_est",
                    "created_at_utc",
                ]
                conn.execute(
                    f"""
                    INSERT INTO events_v3 (
                        id, chat_id, user_id, user_name, event_type, amount_ml,
                        feed_source, duration_min, weight_g, med_name, med_dose, comment,
                        event_time_utc, event_time_est, created_at_utc
                    )
                    SELECT {', '.join(select_exprs)} FROM events
                    """
                )
                conn.execute("DROP TABLE events")
                conn.execute("ALTER TABLE events_v3 RENAME TO events")
            else:
                cols = {
                    r["name"]
                    for r in conn.execute("PRAGMA table_info(events)").fetchall()
                }
                if "med_name" not in cols:
                    conn.execute("ALTER TABLE events ADD COLUMN med_name TEXT")
                if "med_dose" not in cols:
                    conn.execute("ALTER TABLE events ADD COLUMN med_dose TEXT")

            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_chat_time
                ON events (chat_id, event_time_utc)
                """
            )

    def log_event(
        self,
        *,
        chat_id: int,
        user_id: int,
        user_name: str,
        event_type: str,
        event_time: datetime,
        amount_ml: Optional[float] = None,
        feed_source: Optional[str] = None,
        duration_min: Optional[float] = None,
        weight_g: Optional[float] = None,
        med_name: Optional[str] = None,
        med_dose: Optional[str] = None,
        comment: Optional[str] = None,
    ) -> EventRecord:
        """Insert a new event and return the stored record."""
        utc_iso = to_utc_iso(event_time)
        local_iso = to_local_iso(event_time)
        created_utc = to_utc_iso(datetime.now(timezone.utc))

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO events (
                    chat_id, user_id, user_name, event_type, amount_ml,
                    feed_source, duration_min, weight_g, med_name, med_dose, comment,
                    event_time_utc, event_time_est, created_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    user_id,
                    user_name,
                    event_type,
                    amount_ml,
                    feed_source,
                    duration_min,
                    weight_g,
                    med_name,
                    med_dose,
                    comment,
                    utc_iso,
                    local_iso,
                    created_utc,
                ),
            )
            event_id = int(cursor.lastrowid)

        return EventRecord(
            id=event_id,
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            event_type=event_type,
            amount_ml=amount_ml,
            event_time_utc=utc_iso,
            event_time_est=local_iso,
            feed_source=feed_source,
            duration_min=duration_min,
            weight_g=weight_g,
            med_name=med_name,
            med_dose=med_dose,
            comment=comment,
        )

    def get_last_sleep_before(
        self, chat_id: int, before_time: datetime
    ) -> Optional[datetime]:
        """Return the most recent 'sleep' timestamp before `before_time`, if not yet woken."""
        before_utc = to_utc_iso(before_time)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT event_type, event_time_est
                FROM events
                WHERE chat_id = ?
                  AND event_type IN ('sleep', 'wake')
                  AND event_time_utc <= ?
                ORDER BY event_time_utc DESC, id DESC
                LIMIT 1
                """,
                (chat_id, before_utc),
            ).fetchone()

        if row and row["event_type"] == "sleep":
            return datetime.fromisoformat(row["event_time_est"])
        return None

    def undo_last_event(self, chat_id: int) -> Optional[EventRecord]:
        """Delete and return the most recently created event in a chat."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM events
                WHERE chat_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (chat_id,),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM events WHERE id = ?", (row["id"],))
        return self._row_to_record(row)

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> EventRecord:
        return EventRecord(
            id=row["id"],
            chat_id=row["chat_id"],
            user_id=row["user_id"],
            user_name=row["user_name"],
            event_type=row["event_type"],
            amount_ml=row["amount_ml"],
            event_time_utc=row["event_time_utc"],
            event_time_est=row["event_time_est"],
            feed_source=row["feed_source"],
            duration_min=row["duration_min"],
            weight_g=row["weight_g"],
            med_name=row["med_name"],
            med_dose=row["med_dose"],
            comment=row["comment"],
        )

    def _sleep_seconds_by_day(
        self, chat_id: int, window_start: datetime, window_end: datetime
    ) -> dict[str, float]:
        """Pair sleep->wake events and sum sleep seconds per wake date (ISO date)."""
        lookback = window_start - timedelta(days=1)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_type, event_time_est
                FROM events
                WHERE chat_id = ?
                  AND event_type IN ('sleep', 'wake')
                  AND event_time_utc >= ?
                  AND event_time_utc < ?
                ORDER BY event_time_utc ASC, id ASC
                """,
                (chat_id, to_utc_iso(lookback), to_utc_iso(window_end)),
            ).fetchall()

        totals: dict[str, float] = {}
        active_sleep: Optional[datetime] = None
        for r in rows:
            dt = datetime.fromisoformat(r["event_time_est"])
            if r["event_type"] == "sleep":
                active_sleep = dt
            elif r["event_type"] == "wake" and active_sleep is not None:
                if dt >= window_start and dt > active_sleep:
                    secs = (dt - active_sleep).total_seconds()
                    day_key = dt.astimezone(LOCAL_TZ).date().isoformat()
                    totals[day_key] = totals.get(day_key, 0.0) + secs
                active_sleep = None
        return totals

    def get_today_summary(
        self, chat_id: int, reference: datetime | None = None
    ) -> dict:
        """Return today's totals (in configured TZ) and latest event per category."""
        ref = (reference or now_local()).astimezone(LOCAL_TZ)
        start_of_day = datetime.combine(ref.date(), datetime.min.time(), tzinfo=LOCAL_TZ)
        end_of_day = start_of_day + timedelta(days=1)

        with self._connect() as conn:
            today_rows = conn.execute(
                """
                SELECT * FROM events
                WHERE chat_id = ?
                  AND event_time_utc >= ?
                  AND event_time_utc < ?
                ORDER BY event_time_utc ASC, id ASC
                """,
                (chat_id, to_utc_iso(start_of_day), to_utc_iso(end_of_day)),
            ).fetchall()

            latest_rows = conn.execute(
                """
                SELECT e.*
                FROM events e
                INNER JOIN (
                    SELECT event_type, MAX(event_time_utc) AS max_time
                    FROM events
                    WHERE chat_id = ?
                    GROUP BY event_type
                ) latest
                ON e.event_type = latest.event_type
                AND e.event_time_utc = latest.max_time
                WHERE e.chat_id = ?
                ORDER BY e.id DESC
                """,
                (chat_id, chat_id),
            ).fetchall()

        feed_count = 0
        feed_total_ml = 0.0
        nursing_count = 0
        nursing_total_min = 0.0
        diaper_count = 0
        poop_count = 0
        sleep_count = 0
        wake_count = 0
        meds_count = 0

        for r in today_rows:
            etype = r["event_type"]
            if etype == "feed":
                if r["amount_ml"] is not None:
                    feed_count += 1
                    feed_total_ml += float(r["amount_ml"])
                elif r["duration_min"] is not None:
                    nursing_count += 1
                    nursing_total_min += float(r["duration_min"])
            elif etype == "diaper":
                diaper_count += 1
            elif etype == "poop":
                poop_count += 1
            elif etype == "sleep":
                sleep_count += 1
            elif etype == "wake":
                wake_count += 1
            elif etype == "meds":
                meds_count += 1

        sleep_by_day = self._sleep_seconds_by_day(chat_id, start_of_day, end_of_day)
        sleep_total_seconds = sleep_by_day.get(ref.date().isoformat(), 0.0)

        latest_by_type: dict[str, EventRecord] = {}
        for r in latest_rows:
            etype = r["event_type"]
            if etype not in latest_by_type:
                latest_by_type[etype] = self._row_to_record(r)

        return {
            "date_str": ref.strftime("%b %d, %Y"),
            "feed_count": feed_count,
            "feed_total_ml": feed_total_ml,
            "nursing_count": nursing_count,
            "nursing_total_min": nursing_total_min,
            "diaper_count": diaper_count,
            "poop_count": poop_count,
            "sleep_count": sleep_count,
            "wake_count": wake_count,
            "meds_count": meds_count,
            "sleep_total_seconds": sleep_total_seconds,
            "latest": latest_by_type,
        }

    def get_recent_events(self, chat_id: int, limit: int = 8) -> list[EventRecord]:
        """Return the most recent events in a chat, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM events
                WHERE chat_id = ?
                ORDER BY event_time_utc DESC, id DESC
                LIMIT ?
                """,
                (chat_id, limit),
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def delete_event_by_id(self, chat_id: int, event_id: int) -> Optional[EventRecord]:
        """Delete a specific event by ID (scoped to chat_id) and return it."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM events WHERE id = ? AND chat_id = ?",
                (event_id, chat_id),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "DELETE FROM events WHERE id = ? AND chat_id = ?",
                (event_id, chat_id),
            )
        return self._row_to_record(row)

    def get_week_summary(
        self, chat_id: int, days: int = 7, reference: datetime | None = None
    ) -> list[dict]:
        """Return per-day totals for the last `days` days, newest first."""
        ref = (reference or now_local()).astimezone(LOCAL_TZ)
        today_start = datetime.combine(ref.date(), datetime.min.time(), tzinfo=LOCAL_TZ)
        window_start = today_start - timedelta(days=days - 1)
        window_end = today_start + timedelta(days=1)

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_type, amount_ml, event_time_est
                FROM events
                WHERE chat_id = ?
                  AND event_time_utc >= ?
                  AND event_time_utc < ?
                ORDER BY event_time_utc ASC
                """,
                (chat_id, to_utc_iso(window_start), to_utc_iso(window_end)),
            ).fetchall()

        sleep_secs = self._sleep_seconds_by_day(chat_id, window_start, window_end)

        buckets: dict[str, dict] = {}
        for i in range(days):
            d = (today_start - timedelta(days=i)).date()
            key = d.isoformat()
            buckets[key] = {
                "date_label": d.strftime("%a %m/%d"),
                "feed_count": 0,
                "feed_total_ml": 0.0,
                "diaper_count": 0,
                "poop_count": 0,
                "sleep_count": 0,
                "wake_count": 0,
                "meds_count": 0,
                "sleep_hours": round(sleep_secs.get(key, 0.0) / 3600.0, 1),
            }

        for r in rows:
            day_key = datetime.fromisoformat(r["event_time_est"]).date().isoformat()
            b = buckets.get(day_key)
            if not b:
                continue
            etype = r["event_type"]
            if etype == "feed":
                b["feed_count"] += 1
                b["feed_total_ml"] += float(r["amount_ml"] or 0)
            elif etype == "diaper":
                b["diaper_count"] += 1
            elif etype == "poop":
                b["poop_count"] += 1
            elif etype == "sleep":
                b["sleep_count"] += 1
            elif etype == "wake":
                b["wake_count"] += 1
            elif etype == "meds":
                b["meds_count"] += 1

        return list(buckets.values())

    def export_csv_bytes(self, chat_id: int) -> bytes:
        """Export all events for `chat_id` as UTF-8 CSV bytes."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, event_time_est, event_time_utc, event_type,
                       feed_source, amount_ml, duration_min, weight_g,
                       med_name, med_dose, comment, user_name
                FROM events
                WHERE chat_id = ?
                ORDER BY event_time_utc ASC, id ASC
                """,
                (chat_id,),
            ).fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "time_local",
                "time_utc",
                "event_type",
                "feed_source",
                "amount_ml",
                "duration_min",
                "weight_g",
                "med_name",
                "med_dose",
                "comment",
                "logged_by",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r["id"],
                    r["event_time_est"],
                    r["event_time_utc"],
                    r["event_type"],
                    r["feed_source"] or "",
                    r["amount_ml"] if r["amount_ml"] is not None else "",
                    r["duration_min"] if r["duration_min"] is not None else "",
                    r["weight_g"] if r["weight_g"] is not None else "",
                    r["med_name"] or "",
                    r["med_dose"] or "",
                    r["comment"] or "",
                    r["user_name"],
                ]
            )
        return buf.getvalue().encode("utf-8")
