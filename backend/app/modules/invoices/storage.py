"""Invoice images on disk (SRS 5.3): random names, outside any web root, served only through
an authorised endpoint. Only image types are accepted, checked by file signature (magic bytes),
not by the file name or the browser's claimed type.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.core.errors import BusinessRuleError

MAX_BYTES = 10 * 1024 * 1024  # REQ-IVP-01
MAX_PAGES = 10

_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
]


def sniff(data: bytes) -> tuple[str, str]:
    """(content type, extension) from the file's first bytes, or a clear error."""
    for sig, content_type, ext in _SIGNATURES:
        if data.startswith(sig):
            return content_type, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if data.startswith(b"%PDF"):
        raise BusinessRuleError(
            "PDF invoices are not supported yet. Take a photo of each page instead.",
            details=[{"field": "files", "issue": "pdf"}],
        )
    raise BusinessRuleError(
        "Only photos (JPEG, PNG or WebP) can be uploaded.",
        details=[{"field": "files", "issue": "unsupported type"}],
    )


class InvoiceStorage:
    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, data: bytes, ext: str) -> str:
        """Store bytes; returns the path relative to the media root."""
        now = datetime.now(UTC)
        rel = Path("invoices") / f"{now:%Y}" / f"{now:%m}" / f"{uuid.uuid4().hex}.{ext}"
        target = self.root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel.as_posix()

    def path(self, rel: str) -> Path:
        target = (self.root / rel).resolve()
        if self.root.resolve() not in target.parents:
            raise BusinessRuleError("Invalid file path.")
        return target

    def read(self, rel: str) -> bytes:
        return self.path(rel).read_bytes()
