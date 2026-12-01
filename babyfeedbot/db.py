"""SQLite storage for baby feed, diaper, sleep, wake, and poop events."""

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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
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
    ) -> EventRecord:
        """Insert a new event and return the stored record."""
        utc_iso = to_utc_iso(event_time)
        est_iso = to_local_iso(event_time)
        created_utc = to_utc_iso(datetime.now(timezone.utc))

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO events (
                    chat_id, user_id, user_name, event_type,
                    amount_ml, event_time_utc, event_time_est, created_at_utc
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    user_id,
                    user_name,
                    event_type,
                    amount_ml,
                    utc_iso,
                    est_iso,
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
            event_time_est=est_iso,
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

        return EventRecord(
            id=row["id"],
            chat_id=row["chat_id"],
            user_id=row["user_id"],
            user_name=row["user_name"],
            event_type=row["event_type"],
            amount_ml=row["amount_ml"],
            event_time_utc=row["event_time_utc"],
            event_time_est=row["event_time_est"],
        )

    def get_today_summary(
        self, chat_id: int, reference: datetime | None = None
    ) -> dict:
        """Return today's (EST) totals and latest event per category."""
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
        diaper_count = 0
        poop_count = 0
        sleep_count = 0
        wake_count = 0

        for r in today_rows:
            etype = r["event_type"]
            if etype == "feed":
                feed_count += 1
                feed_total_ml += float(r["amount_ml"] or 0)
            elif etype == "diaper":
                diaper_count += 1
            elif etype == "poop":
                poop_count += 1
            elif etype == "sleep":
                sleep_count += 1
            elif etype == "wake":
                wake_count += 1

        latest_by_type: dict[str, EventRecord] = {}
        for r in latest_rows:
            etype = r["event_type"]
            if etype not in latest_by_type:
                latest_by_type[etype] = EventRecord(
                    id=r["id"],
                    chat_id=r["chat_id"],
                    user_id=r["user_id"],
                    user_name=r["user_name"],
                    event_type=etype,
                    amount_ml=r["amount_ml"],
                    event_time_utc=r["event_time_utc"],
                    event_time_est=r["event_time_est"],
                )

        return {
            "date_str": ref.strftime("%b %d, %Y"),
            "feed_count": feed_count,
            "feed_total_ml": feed_total_ml,
            "diaper_count": diaper_count,
            "poop_count": poop_count,
            "sleep_count": sleep_count,
            "wake_count": wake_count,
            "latest": latest_by_type,
        }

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
        )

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
        """Return per-day (EST) totals for the last `days` days, newest first."""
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

        return list(buckets.values())

    def export_csv_bytes(self, chat_id: int) -> bytes:
        """Export all events for `chat_id` as UTF-8 CSV bytes."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, event_time_est, event_time_utc, event_type, amount_ml, user_name
                FROM events
                WHERE chat_id = ?
                ORDER BY event_time_utc ASC, id ASC
                """,
                (chat_id,),
            ).fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "time_est", "time_utc", "event_type", "amount_ml", "logged_by"])
        for r in rows:
            writer.writerow(
                [
                    r["id"],
                    r["event_time_est"],
                    r["event_time_utc"],
                    r["event_type"],
                    r["amount_ml"] if r["amount_ml"] is not None else "",
                    r["user_name"],
                ]
            )
        return buf.getvalue().encode("utf-8")
