"""Invoice extraction benchmark (PNX-010).

Routes
  ocr        preprocess + OCR only (fast check of photo/OCR quality)
  ocr-llm    Route A: OCR layout text -> local text LLM -> JSON
  vlm        Route B: cleaned photo -> local vision-language model -> JSON

Examples (from the ai/ folder)
  uv run python -m spike.bench --route ocr --ocr tesseract
  uv run python -m spike.bench --route ocr --ocr rapid
  uv run python -m spike.bench --route ocr-llm --model qwen2.5:3b
  uv run python -m spike.bench --route vlm --model qwen2.5vl:3b --limit 3
  uv run python -m spike.bench --route ocr-llm --model qwen2.5:3b --draft-truth

--draft-truth copies each extraction to datasets/invoices/truth/<name>.json (if missing) so a
person only has to CORRECT values, not type whole invoices. Check every field against the paper.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

import cv2

from spike import llm, ocr, preprocess
from spike.schema import InvoiceExtraction
from spike.score import Score, score

ROOT = Path(__file__).resolve().parents[1] / "datasets" / "invoices"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def run(
    route: str,
    model: str | None,
    images: list[Path],
    out: Path,
    draft_truth: bool,
    engine: ocr.Engine,
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    total = Score()
    rows = []
    for i, path in enumerate(images, 1):
        print(f"[{i}/{len(images)}] {path.name} ...", flush=True)
        t0 = time.perf_counter()
        gray, prep = preprocess.clean(path)
        t_prep = time.perf_counter() - t0
        cv2.imwrite(str(out / f"{path.stem}.clean.jpg"), gray)

        record: dict[str, object] = {"file": path.name, "preprocess": prep}
        t_ocr = t_llm = 0.0
        extraction: InvoiceExtraction | None = None
        if route in ("ocr", "ocr-llm"):
            t1 = time.perf_counter()
            words = ocr.read(gray, engine)
            text = ocr.layout_text(words)
            t_ocr = time.perf_counter() - t1
            (out / f"{path.stem}.ocr.txt").write_text(text, encoding="utf-8")
            record |= {
                "ocr_words": len(words),
                "ocr_mean_conf": round(ocr.mean_confidence(words), 3),
            }
            if route == "ocr-llm":
                assert model
                res = llm.extract(model, ocr_text=text)
                t_llm, extraction = res.seconds, res.data
                record |= {"llm_error": res.error, "llm_tokens": res.eval_tokens}
        else:
            assert model
            res = llm.extract(model, image=cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
            t_llm, extraction = res.seconds, res.data
            record |= {"llm_error": res.error, "llm_tokens": res.eval_tokens}

        record["seconds"] = {
            "preprocess": round(t_prep, 2),
            "ocr": round(t_ocr, 2),
            "llm": round(t_llm, 2),
            "total": round(time.perf_counter() - t0, 2),
        }
        if extraction:
            record["extraction"] = extraction.model_dump()
            truth_path = ROOT / "truth" / f"{path.stem}.json"
            if truth_path.exists():
                truth = InvoiceExtraction.model_validate_json(
                    truth_path.read_text(encoding="utf-8")
                )
                s = score(extraction, truth)
                total.add(s)
                record["score"] = {
                    "header": f"{s.header_correct}/{s.header_total}",
                    "lines_found": f"{s.lines_found}/{s.lines_truth}",
                    "line_fields": f"{s.line_fields_correct}/{s.line_fields_total}",
                }
            elif draft_truth:
                truth_path.parent.mkdir(parents=True, exist_ok=True)
                truth_path.write_text(
                    json.dumps(extraction.model_dump(), indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                record["draft_truth"] = str(truth_path)
        (out / f"{path.stem}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        rows.append(record)
        secs = record["seconds"]
        assert isinstance(secs, dict)
        print(f"    done in {secs['total']}s  {record.get('llm_error') or ''}", flush=True)

    totals = [r["seconds"]["total"] for r in rows]  # type: ignore[index]
    summary = {
        "route": route,
        "ocr_engine": engine if route != "vlm" else None,
        "model": model,
        "invoices": len(rows),
        "failed_json": sum(1 for r in rows if r.get("llm_error")),
        "seconds_median": round(statistics.median(totals), 1) if totals else None,
        "seconds_max": round(max(totals), 1) if totals else None,
        "header_accuracy": total.pct(total.header_correct, total.header_total),
        "lines_found": total.pct(total.lines_found, total.lines_truth),
        "line_field_accuracy": total.pct(total.line_fields_correct, total.line_fields_total),
        "per_field": {k: f"{c}/{t}" for k, (c, t) in sorted(total.per_field.items())},
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\n" + json.dumps(summary, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--route", choices=["ocr", "ocr-llm", "vlm"], required=True)
    ap.add_argument("--model")
    ap.add_argument("--images", type=Path, default=ROOT / "raw")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--draft-truth", action="store_true")
    ap.add_argument("--ocr", choices=["rapid", "tesseract"], default="tesseract")
    ap.add_argument("--only", help="only files whose name contains this text")
    args = ap.parse_args()
    if args.route != "ocr" and not args.model:
        ap.error("--model is required for ocr-llm and vlm")

    images = sorted(
        p
        for p in args.images.glob("*")
        if p.suffix.lower() in IMAGE_EXT and (not args.only or args.only in p.name)
    )[: args.limit]
    if not images:
        ap.error(f"no images in {args.images}")
    tag = args.route
    if args.route != "vlm":
        tag += f"-{args.ocr}"
    if args.model:
        tag += f"-{args.model.replace(':', '_').replace('/', '_')}"
    run(args.route, args.model, images, ROOT / "runs" / tag, args.draft_truth, args.ocr)


if __name__ == "__main__":
    main()
