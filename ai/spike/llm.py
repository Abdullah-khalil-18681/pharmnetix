"""Local LLM calls through Ollama (http://127.0.0.1:11434). Nothing leaves the machine.

Structured outputs: the invoice JSON schema is passed as `format`, so the model must answer in
that shape; the answer is still validated with Pydantic before use (REQ-IVP-05).
"""

import base64
import time
from dataclasses import dataclass

import cv2
import httpx
import numpy as np
from numpy.typing import NDArray
from pydantic import ValidationError

from spike.schema import InvoiceExtraction, json_schema

OLLAMA = "http://127.0.0.1:11434"

SYSTEM = """You read supplier invoices from Pakistani pharmaceutical distributors.
Extract the invoice header and every product line into the given JSON schema.
Rules:
- Copy values exactly as printed. Do not translate, correct, or invent anything.
- If a value is not visible or unreadable, use null. Never guess a batch number or expiry.
- Numbers: plain numbers without currency symbols or thousands separators (1,250.50 -> 1250.5).
- One entry in "lines" per product row in the table, in the printed order. Skip subtotal rows.
- quantity is the number of packs supplied; put free goods in bonus, not quantity."""


@dataclass
class LlmResult:
    data: InvoiceExtraction | None
    raw: str
    seconds: float
    error: str | None
    eval_tokens: int


def _encode(image: NDArray[np.uint8]) -> str:
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return base64.b64encode(buf.tobytes()).decode()


def extract(
    model: str,
    *,
    ocr_text: str | None = None,
    image: NDArray[np.uint8] | None = None,
    timeout_s: float = 900,
) -> LlmResult:
    """Route A: pass ocr_text. Route B: pass image (vision model). One retry on bad JSON."""
    if ocr_text is not None:
        user = {
            "role": "user",
            "content": f"OCR text of the invoice (rows; ' | ' = column gap):\n\n{ocr_text}",
        }
    else:
        assert image is not None
        user = {
            "role": "user",
            "content": "Extract the invoice in this photo.",
            "images": [_encode(image)],
        }
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, user],
        "format": json_schema(),
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192},
        "keep_alive": "10m",
    }
    start = time.perf_counter()
    raw, error, tokens = "", None, 0
    for _attempt in range(2):
        try:
            res = httpx.post(f"{OLLAMA}/api/chat", json=body, timeout=timeout_s)
            res.raise_for_status()
            payload = res.json()
            raw = payload["message"]["content"]
            tokens = int(payload.get("eval_count", 0))
            data = InvoiceExtraction.model_validate_json(raw)
            return LlmResult(data, raw, time.perf_counter() - start, None, tokens)
        except ValidationError as e:
            error = f"invalid JSON: {e.error_count()} errors"
        except httpx.HTTPError as e:
            error = f"ollama: {e}"
            break
    return LlmResult(None, raw, time.perf_counter() - start, error, tokens)


def installed_models() -> list[str]:
    res = httpx.get(f"{OLLAMA}/api/tags", timeout=10)
    res.raise_for_status()
    return [m["name"] for m in res.json().get("models", [])]
