"""Waktu disimpan sebagai unix detik UTC; tampilan memakai WIB (UTC+7)."""
from datetime import datetime, timezone

WIB_OFFSET = 7 * 3600


def fmt_wib(ts: int) -> str:
    return datetime.fromtimestamp(ts + WIB_OFFSET, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
