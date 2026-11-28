from datetime import UTC, datetime


def utcnow() -> datetime:
    """Timezone-aware current time. All timestamps are stored as timestamptz."""
    return datetime.now(UTC)
