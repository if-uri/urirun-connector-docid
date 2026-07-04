"""Retroaktywne scalanie duplikatów w już zarchiwizowanych dokumentach.

Skanowanie tego samego dokumentu kilka razy (przy złym OCR) potrafiło wcześniej
utworzyć kilka osobnych wpisów. Ten skrypt liczy wizualny odcisk (pHash+dHash)
dla każdego zarchiwizowanego dokumentu — biorąc obraz z ``cropPath`` jeśli
istnieje, a w razie potrzeby renderując pierwszą stronę PDF — grupuje te, które
są wizualnie tym samym dokumentem, i scala je: zostaje najpełniejszy wpis z
danymi best-of-both, reszta jest usuwana.

Użycie:
    python -m urirun_connector_docid.reconcile_archive ~/.urirun/documents/index.json
    python -m urirun_connector_docid.reconcile_archive ~/.urirun/documents/index.json --apply

Domyślnie DRY-RUN (tylko raport). ``--apply`` wykonuje scalenie i usuwa pliki
duplikatów (PDF + JSON), aktualizując index.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .core import image_dhash, image_phash, reconcile


def _render_pdf_first_page(pdf_path: Path):
    """Render PDF page 1 to a PIL image (None if PyMuPDF/file unavailable)."""
    try:
        import fitz  # PyMuPDF
        from PIL import Image

        doc = fitz.open(str(pdf_path))
        try:
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        finally:
            doc.close()
    except Exception:  # noqa: BLE001
        return None


def _ensure_fingerprint(doc: dict) -> None:
    """Backfill dhash + phash on a document in place (best-effort)."""
    if doc.get("dhash") and doc.get("phash"):
        return
    crop = doc.get("cropPath")
    source = crop if (crop and Path(str(crop)).is_file()) else None
    if source is None:
        pdf = doc.get("pdfPath") or doc.get("path")
        if pdf and Path(str(pdf)).is_file():
            img = _render_pdf_first_page(Path(str(pdf)))
            if img is not None:
                try:
                    from docid.visual_fingerprint import compute_fingerprint
                    fp = compute_fingerprint(img)
                    if fp:
                        doc.setdefault("dhash", fp.dhash)
                        doc.setdefault("phash", fp.phash)
                except Exception:  # noqa: BLE001
                    pass
            return
        return
    if not doc.get("dhash"):
        doc["dhash"] = image_dhash(source)
    if not doc.get("phash"):
        doc["phash"] = image_phash(source)


def _delete_files(doc: dict) -> list[str]:
    removed = []
    for key in ("pdfPath", "path", "jsonPath"):
        p = doc.get(key)
        if p and Path(str(p)).is_file():
            try:
                Path(str(p)).unlink()
                removed.append(str(p))
            except OSError:
                pass
    return removed


def reconcile_archive(index_path: str | Path, *, apply: bool = False) -> dict:
    index_path = Path(index_path).expanduser().resolve()
    index = json.loads(index_path.read_text(encoding="utf-8"))
    docs = [d for d in index.get("documents", []) if isinstance(d, dict)]
    by_id = {d.get("docId"): d for d in docs}

    for doc in docs:
        _ensure_fingerprint(doc)

    groups = reconcile(docs)
    removed_ids: list[str] = []
    removed_files: list[str] = []

    if apply and groups:
        for group in groups:
            keep = by_id.get(group["keep"])
            if keep is None:
                continue
            for key, value in group["mergedMetadata"].items():
                if str(value or "").strip():
                    keep[key] = value
            keep["reconciledFrom"] = group["drop"]
            for dropped_id in group["drop"]:
                dropped = by_id.get(dropped_id)
                if dropped is None:
                    continue
                removed_files.extend(_delete_files(dropped))
                removed_ids.append(dropped_id)
        index["documents"] = [d for d in docs if d.get("docId") not in set(removed_ids)]
        index_path.write_text(
            json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    return {
        "indexPath": str(index_path),
        "documents": len(docs),
        "groups": groups,
        "applied": apply,
        "removedIds": removed_ids,
        "removedFiles": removed_files,
    }


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    apply = "--apply" in argv
    positional = [a for a in argv if not a.startswith("-")]
    if not positional:
        print("usage: python -m urirun_connector_docid.reconcile_archive <index.json> [--apply]",
              file=sys.stderr)
        return 2
    result = reconcile_archive(positional[0], apply=apply)
    groups = result["groups"]
    print(f"{result['documents']} dokumentów, {len(groups)} grup duplikatów"
          + (" (DRY-RUN)" if not apply else " (ZASTOSOWANO)"))
    for group in groups:
        print(f"\n  zostaje: {group['keep']}  (powód: {group['reason']})")
        for dropped in group["drop"]:
            print(f"  usuwa:   {dropped}")
        print(f"  scalone dane: {group['mergedMetadata']}")
    if apply:
        print(f"\nUsunięto {len(result['removedIds'])} duplikatów, {len(result['removedFiles'])} plików.")
    elif groups:
        print("\nUruchom ponownie z --apply aby scalić.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
