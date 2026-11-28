from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

PHARMACY_TZ = ZoneInfo("Asia/Karachi")


def utcnow() -> datetime:
    """Timezone-aware current time. All timestamps are stored as timestamptz."""
    return datetime.now(UTC)


def today() -> date:
    """The pharmacy's calendar date (Pakistan time), used for expiry decisions."""
    return datetime.now(PHARMACY_TZ).date()
