# Author: Tom Sapletta · https://tom.sapletta.com
# Part of the ifURI solution.
"""End-to-end scan pipeline contract test: smart-crop -> docid signature -> dedup.

Runs the REAL smart-crop and docid code on a synthetic receipt image (OCR is supplied
directly so no tesseract/PaddleOCR/PDF/camera is needed). It guards the inter-connector
contracts that unit tests don't: that smart-crop's tagged crop output feeds docid's
signature, and that two scans of the same cash receipt collapse via the business key.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PIL")
pytest.importorskip("cv2")
from PIL import Image, ImageDraw  # noqa: E402

smartcrop = pytest.importorskip("urirun_connector_smart_crop")
from docid.dedup import document_signature, evaluate  # noqa: E402


def _receipt(path: Path, *, seed: int) -> Path:
    """A bright 'paper' sheet with text-like lines on a dark surface."""
    img = Image.new("RGB", (520, 760), (44 + seed, 46, 50))
    draw = ImageDraw.Draw(img)
    draw.rectangle((150 + seed, 120, 380 + seed, 660), fill=(247, 246, 238))
    for y in range(170, 620, 46):
        draw.line((176 + seed, y, 354 + seed, y), fill=(22, 22, 22), width=4)
    img.save(path)
    return path


# A cash receipt: empty transaction fingerprint, so only the business key can dedup it.
_META = {"type": "paragon", "contractor": "CYFRONIKA", "date": "2026-06-24",
         "amount": "54.61", "currency": "PLN"}
_TEXT_A = "CYFRONIKA PARAGON 4.68 6.59 7.32 12.50 4.70 Sprzedaz A 54.61 SUMA 10.21"
_TEXT_B = "CYFRONIKA PARAGON F ISKALNY 4.68 6.59 7.32 12.50 4.70 opodatkowana 54.61 DO ZAPLATY 10.21"


def _crop(image: Path, out_dir: Path) -> dict:
    # backend="off" -> deterministic geometric cascade (no OCR engine needed).
    return smartcrop.document_crop(image=str(image), output_dir=str(out_dir), text_boundary_backend="off")


def test_smartcrop_output_is_a_tagged_frozen_artifact(tmp_path: Path) -> None:
    crop = _crop(_receipt(tmp_path / "scan.jpg", seed=0), tmp_path)
    assert crop["ok"] is True
    # Contract from the shared urirun.tag work: a finished crop is a frozen artifact.
    assert crop["kind"] == "document-crop" and crop["live"] is False
    assert Path(crop["path"]).is_file()


def test_pipeline_smartcrop_to_docid_collapses_cash_rescan(tmp_path: Path) -> None:
    # Scan #1 -> crop -> signature -> archived record.
    crop_a = _crop(_receipt(tmp_path / "a.jpg", seed=0), tmp_path / "a")
    assert crop_a["ok"] and Path(crop_a["path"]).is_file()
    sig_a = document_signature(text=_TEXT_A, image=crop_a["path"], metadata=_META)
    assert sig_a["dhash"], "docid must derive a visual hash from the smart-crop image"
    archived = {"docId": "DOC-1", **_META, "text": _TEXT_A,
                "fingerprint": sig_a["fingerprint"], "dhash": sig_a["dhash"], "phash": sig_a["phash"]}

    # Scan #2: a DIFFERENT photo of the same receipt (different framing -> different hashes),
    # same merchant/date/total and overlapping monetary tokens.
    crop_b = _crop(_receipt(tmp_path / "b.jpg", seed=12), tmp_path / "b")
    sig_b = document_signature(text=_TEXT_B, image=crop_b["path"], metadata=_META)
    candidate = {"docId": "DOC-2", "metadata": _META, "text": _TEXT_B,
                 "fingerprint": sig_b["fingerprint"], "dhash": sig_b["dhash"], "phash": sig_b["phash"]}

    result = evaluate(candidate, [archived])
    # The pipeline must collapse the re-scan (not file it as "new"); the exact signal
    # depends on how alike the two crops are (business-key, or a visual match when the
    # framing barely changed). The business-key path itself is unit-tested separately.
    assert result["action"] in {"duplicate", "supersede"}, result
    assert result["reason"] in {
        "business-key", "visual-strong", "fingerprint+visual", "fingerprint", "datetime",
    }, result
