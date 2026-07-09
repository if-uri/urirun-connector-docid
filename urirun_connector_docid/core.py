# Author: Tom Sapletta · https://tom.sapletta.com
# Part of the ifURI solution.

"""Document identity & deduplication connector for urirun.

The same physical receipt/invoice re-photographed produces a different image and
drifting OCR (amount -> "unknown", merchant misread), so exact fingerprints
(docid / sha256 of bytes or text) treat every scan as a brand-new document and the
archive fills with duplicates. This connector identifies a document by its
OCR-stable, transaction-distinctive tokens (receipt/invoice number, authorization
code, transaction time, card suffix) and corroborates with a perceptual image hash,
so re-scans collapse onto one document and a better scan can supersede a worse one.

Routes:

* ``docid://host/document/query/identify`` -- fingerprint + perceptual hash + docId + completeness
* ``docid://host/document/query/evaluate`` -- decide new / duplicate / supersede vs a document set
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from docid.dedup import (
    FINGERPRINT_DISTINCT_FIELDS,
    FINGERPRINT_MIN_MATCH,
    METADATA_UNKNOWN,
    VISUAL_NEAR_DISTANCE,
    VISUAL_STRONG_DISTANCE,
    dhash_distance,
    document_id,
    document_matches,
    document_signature,
    evaluate,
    find_duplicate,
    fingerprint_match_count,
    image_dhash,
    image_phash,
    metadata_completeness,
    reconcile,
    transaction_fingerprint,
)
import urirun

from . import _urirun_compat

CONNECTOR_ID = "docid"
conn = _urirun_compat.connector(CONNECTOR_ID, scheme="docid", target="host", meta={"label": "Document identity & dedup"})


@conn.handler("document/query/identify", isolated=True,
              meta={"label": "Identify a document (fingerprint + hash + id)", "cliAlias": "identify"})
def identify(text: str = "", image: str = "", metadata: dict | None = None) -> dict[str, Any]:
    """Return the identity signature of a scanned document."""
    if not text and not image:
        return urirun.fail("text or image is required", connector=CONNECTOR_ID)
    signature = document_signature(text=text, image=image or None, metadata=metadata or {})
    doc = document_id(image or "", text) if image else None
    return urirun.ok(
        connector=CONNECTOR_ID,
        fingerprint=signature["fingerprint"],
        dhash=signature["dhash"],
        phash=signature["phash"],
        completeness=signature["completeness"],
        docId=(doc or {}).get("id", ""),
        docIdProvider=(doc or {}).get("provider", ""),
    )


@conn.handler("document/query/evaluate", isolated=True,
              meta={"label": "Decide new / duplicate / supersede", "cliAlias": "evaluate"})
def evaluate_route(candidate: dict | None = None, documents: list | None = None) -> dict[str, Any]:
    """Evaluate an incoming scan against a set of known documents."""
    if not isinstance(candidate, dict):
        return urirun.fail("candidate object is required", connector=CONNECTOR_ID)
    decision = evaluate(candidate, documents or [])
    return urirun.ok(connector=CONNECTOR_ID, **decision)


@conn.handler("document/query/reconcile", isolated=True,
              meta={"label": "Find duplicate groups in an archive", "cliAlias": "reconcile"})
def reconcile_route(documents: list | None = None) -> dict[str, Any]:
    """Group already-archived documents that are visually the same physical doc."""
    groups = reconcile(documents or [])
    return urirun.ok(connector=CONNECTOR_ID, groups=groups, groupCount=len(groups))

@conn.handler("docid://host/doctor/query/report", isolated=True, meta={"label": "Connector readiness report"})
def doctor() -> dict[str, Any]:
    """Return a safe, read-only connector readiness report for CI smoke tests."""
    return {
        "ok": True,
        "connector": CONNECTOR_ID,
        "version": _connector_version(),
        "status": "ready",
    }


def _connector_version() -> str:
    try:
        from importlib.metadata import version

        return version("urirun-connector-docid")
    except Exception:
        return "0.1.0"


def connector_manifest() -> dict[str, Any]:
    manifest_path = Path(__file__).with_name("connector.manifest.json")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def urirun_bindings() -> dict[str, Any]:
    return conn.bindings()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in {"--help", "-h"}:
        print("usage: urirun-docid <image> [ocr-text-file]", file=sys.stderr)
        return 2
    image = argv[0]
    text = Path(argv[1]).read_text(encoding="utf-8") if len(argv) > 1 and Path(argv[1]).is_file() else ""
    print(json.dumps(identify(text=text, image=image), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
