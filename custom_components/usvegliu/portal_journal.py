"""UK GDPR captive-portal journal (MAC / IP / stay / ToS) with 12-month purge.

Separate from the main voucher journal: never stores the Cambium secret key
or Home Assistant passwords.
"""

from __future__ import annotations

import asyncio
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

COLUMNS: tuple[str, ...] = (
    "horodatage",
    "action",
    "mac",
    "ip",
    "reservation_id",
    "locataire",
    "tos_version",
    "detail",
)

DEFAULT_RETENTION_DAYS = 365


class PortalJournal:
    """CSV writer + retention purge for captive portal events."""

    def __init__(self, path: Path, *, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
        self.path = path
        self.retention_days = max(30, int(retention_days))
        self._lock = asyncio.Lock()

    async def async_append(self, row: dict[str, str]) -> None:
        async with self._lock:
            await asyncio.to_thread(self._append, row)

    async def async_purge(self, *, now: datetime | None = None) -> int:
        async with self._lock:
            return await asyncio.to_thread(self._purge, now)

    def _append(self, row: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not self.path.exists() or self.path.stat().st_size == 0
        normalized = {column: str(row.get(column, "") or "") for column in COLUMNS}
        if not normalized["horodatage"]:
            normalized["horodatage"] = datetime.now(timezone.utc).isoformat()
        with self.path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL)
            if new_file:
                writer.writeheader()
            writer.writerow(normalized)

    def _purge(self, now: datetime | None) -> int:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return 0
        clock = now or datetime.now(timezone.utc)
        if clock.tzinfo is None:
            clock = clock.replace(tzinfo=timezone.utc)
        cutoff = clock - timedelta(days=self.retention_days)
        with self.path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        kept: list[dict[str, str]] = []
        dropped = 0
        for raw in rows:
            stamp = _parse_stamp(str(raw.get("horodatage") or ""))
            if stamp is not None and stamp < cutoff:
                dropped += 1
                continue
            kept.append({column: str(raw.get(column, "") or "") for column in COLUMNS})
        if dropped == 0:
            return 0
        with self.path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL)
            writer.writeheader()
            writer.writerows(kept)
        return dropped


def _parse_stamp(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def portal_journal_path(config_dir: Path, journal_path: str) -> Path:
    """Sibling CSV next to the main journal (…/portal_journal.csv)."""
    raw = (journal_path or "").strip() or "usvegliu/journal.csv"
    base = Path(raw)
    if not base.is_absolute():
        base = config_dir / base
    return base.with_name("portal_journal.csv")
