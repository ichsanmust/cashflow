"""Waktu disimpan sebagai unix detik UTC; tampilan, input, dan batas bulan memakai WIB (UTC+7)."""
from datetime import datetime, timedelta, timezone

WIB_OFFSET = 7 * 3600
WIB = timezone(timedelta(seconds=WIB_OFFSET))


def wib_datetime(ts: int) -> datetime:
    """Jam WIB tanpa tzinfo, untuk ditampilkan."""
    return datetime.fromtimestamp(ts, tz=WIB).replace(tzinfo=None)


def wib_ts(dt: datetime) -> int:
    """`dt` tanpa tzinfo, dibaca sebagai jam WIB."""
    return int(dt.replace(tzinfo=WIB).timestamp())


def month_range(year: int, month: int) -> tuple[int, int]:
    """[awal, akhir) bulan WIB."""
    after = datetime(year + month // 12, month % 12 + 1, 1)
    return wib_ts(datetime(year, month, 1)), wib_ts(after)


def year_range(year: int) -> tuple[int, int]:
    return wib_ts(datetime(year, 1, 1)), wib_ts(datetime(year + 1, 1, 1))


def fmt_wib(ts: int) -> str:
    return wib_datetime(ts).strftime("%Y-%m-%d %H:%M:%S")
