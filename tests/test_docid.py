from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

import urirun
from urirun import v2

from urirun_connector_docid import (
    connector_manifest,
    dhash_distance,
    document_matches,
    evaluate,
    find_duplicate,
    fingerprint_match_count,
    image_dhash,
    image_phash,
    metadata_completeness,
    transaction_fingerprint,
    urirun_bindings,
)

ROUTE_IDENTIFY = "docid://host/document/query/identify"
ROUTE_EVALUATE = "docid://host/document/query/evaluate"
ROUTE_RECONCILE = "docid://host/document/query/reconcile"
ROUTE_DOCTOR = "docid://host/doctor/query/report"
ALL_ROUTES = {ROUTE_IDENTIFY, ROUTE_EVALUATE, ROUTE_RECONCILE, ROUTE_DOCTOR}

_RECEIPT_TOKENS = "\n".join([
    "Polskie ePlatnosci",
    "POS ID: 00522425 RACHUNEK NR: 181149",
    "1671 WAZNA DO: KK/KK",
    "KOD AUTORYZACJI: 784683 (1)",
    "DATA: 19.06.2026 GODZINA: 09:52:51",
])


def test_transaction_fingerprint_is_stable_across_ocr_noise():
    good = "DUO CAFE HANNA GRUBA\nKWOTA: 30,26 zl\n" + _RECEIPT_TOKENS
    noisy = "INA GRUBA\n2425 RACHUNEK NR: 181149\nih 1671 WAZNA DO: KX/KX\nCJI: 784663 (1)\nGODZINA: 09:52:51"
    fp_good = transaction_fingerprint(good)
    fp_noisy = transaction_fingerprint(noisy)
    assert fp_good == {"number": "181149", "auth": "784683", "time": "095251", "card": "1671",
                       "datetime": "20260619095251"}
    # auth misread but number+time+card still agree -> same document.
    assert fingerprint_match_count(fp_good, fp_noisy) == 3

    other = transaction_fingerprint(
        "RACHUNEK NR: 999000\n4242 WAZNA DO: KK/KK\nKOD AUTORYZACJI: 111222 (1)\nGODZINA: 17:00:00"
    )
    assert fingerprint_match_count(fp_good, other) == 0


def test_image_dhash_matches_self_and_differs_for_distinct(tmp_path: Path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    Image.new("RGB", (64, 96), (240, 240, 235)).save(a)
    img_b = Image.new("RGB", (64, 96), (240, 240, 235))
    for x in range(0, 64, 6):  # vertical stripes -> horizontal neighbour differences
        for y in range(96):
            img_b.putpixel((x, y), (10, 10, 10))
    img_b.save(b)
    ha, hb = image_dhash(a), image_dhash(b)
    assert ha and hb
    assert dhash_distance(ha, ha) == 0
    assert dhash_distance(ha, hb) > 0


def _doc_like_image(path: Path, seed: int, noise: int = 0) -> None:
    img = Image.new("RGB", (300, 440), (245, 244, 235))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 15, 280, 55], fill=(40, 40, 40))
    rng = seed
    y = 80
    for _ in range(14):
        rng = (rng * 1103515245 + 12345) & 0x7FFFFFFF
        draw.rectangle([30, y, 30 + 90 + rng % 150, y + 10], fill=(30, 30, 30))
        y += 24
    if noise:
        px = img.load()
        for _ in range(noise):
            rng = (rng * 1103515245 + 12345) & 0x7FFFFFFF
            px[rng % 300, (rng >> 8) % 440] = (200, 200, 200)
    img.save(path)


def test_image_phash_local_fallback_supports_visual_strong_rescan(tmp_path: Path):
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    other = tmp_path / "other.jpg"
    _doc_like_image(first, seed=12345)
    _doc_like_image(second, seed=12345, noise=120)
    _doc_like_image(other, seed=54321)

    first_dhash, second_dhash = image_dhash(first), image_dhash(second)
    first_phash, second_phash = image_phash(first), image_phash(second)
    assert first_dhash and second_dhash and dhash_distance(first_dhash, second_dhash) <= 2
    assert first_phash and second_phash and dhash_distance(first_phash, second_phash) <= 2

    reason = document_matches(
        {"docId": "DOC-A", "fingerprint": {}, "dhash": first_dhash, "phash": first_phash},
        fingerprint={},
        dhash=second_dhash,
        phash=second_phash,
    )
    assert reason == "visual-strong"
    assert document_matches(
        {"docId": "DOC-A", "fingerprint": {}, "dhash": first_dhash, "phash": first_phash},
        fingerprint={},
        dhash=image_dhash(other),
        phash=image_phash(other),
    ) == ""


def test_metadata_completeness_orders_scans():
    poor = {"type": "rachunek", "date": "2026-06-19", "contractor": "duo cafe", "amount": ""}
    good = {"type": "rachunek", "date": "2026-06-19", "contractor": "duo cafe", "amount": "30.26"}
    assert metadata_completeness(good) > metadata_completeness(poor)


def _doc(meta, *, doc_id, text=_RECEIPT_TOKENS, dhash=""):
    return {
        "docId": doc_id,
        "fingerprint": transaction_fingerprint(text),
        "dhash": dhash,
        "metadata": meta,
    }


def test_evaluate_new_duplicate_and_supersede():
    poor_meta = {"type": "rachunek", "date": "2026-06-19", "contractor": "duo cafe", "amount": ""}
    good_meta = {"type": "rachunek", "date": "2026-06-19", "contractor": "duo cafe", "amount": "30.26"}

    # Empty archive -> new.
    cand_poor = {"docId": "DOC-1", "fingerprint": transaction_fingerprint(_RECEIPT_TOKENS), "metadata": poor_meta}
    assert evaluate(cand_poor, [])["action"] == "new"

    archived = [_doc(poor_meta, doc_id="DOC-1")]
    # Same transaction, no better data -> duplicate.
    cand_same = {"docId": "DOC-2", "fingerprint": transaction_fingerprint("INA GRUBA\n" + _RECEIPT_TOKENS), "metadata": poor_meta}
    dup = evaluate(cand_same, archived)
    assert dup["action"] == "duplicate"
    assert dup["reason"].startswith("fingerprint") or dup["reason"] == "datetime"
    assert dup["match"]["docId"] == "DOC-1"

    # Same transaction, amount now read -> supersede.
    cand_good = {"docId": "DOC-3", "fingerprint": transaction_fingerprint(_RECEIPT_TOKENS), "metadata": good_meta}
    sup = evaluate(cand_good, archived)
    assert sup["action"] == "supersede"
    assert sup["match"]["docId"] == "DOC-1"


def test_find_duplicate_ignores_unrelated_documents():
    archived = [_doc({"amount": "5.00"}, doc_id="OTHER",
                     text="RACHUNEK NR: 999000\n4242 WAZNA DO: KK\nCJI: 111222 (1)\nGODZINA: 17:00:00")]
    match = find_duplicate(archived, fingerprint=transaction_fingerprint(_RECEIPT_TOKENS))
    assert match is None


def test_visual_strong_match_catches_tokenless_rescans():
    """Two garbled-OCR scans (no transaction tokens) still merge when both
    perceptual channels nearly agree -- the case fingerprint-only dedup misses."""
    # No usable OCR tokens on either side -> fingerprint is empty for both.
    empty_fp = transaction_fingerprint("92 YWZOHVA VLOIZ")
    assert sum(1 for v in empty_fp.values() if v) == 0

    archived = {"docId": "DOC-A", "fingerprint": empty_fp,
                "dhash": "949cacece898bcdc", "phash": "aa55ae55ab55aa05",
                "metadata": {"type": "dokument", "amount": ""}}
    # Same physical document, slightly different dHash, identical pHash.
    reason = document_matches(
        archived, fingerprint=empty_fp,
        dhash="949cdcecec98bcdc", phash="aa55ae55ab55aa05",
    )
    assert reason == "visual-strong"

    # A visually different document (far pHash) must NOT match.
    assert document_matches(
        archived, fingerprint=empty_fp,
        dhash="949cdcecec98bcdc", phash="11ff00aa55cc3312",
    ) == ""

    # Without pHash on the archived record (legacy entry), no false positive.
    legacy = {**archived, "phash": ""}
    assert document_matches(legacy, fingerprint=empty_fp,
                            dhash="949cdcecec98bcdc", phash="aa55ae55ab55aa05") == ""


def test_reconcile_groups_visual_duplicates_and_fuses_metadata():
    from urirun_connector_docid import reconcile

    empty_fp = transaction_fingerprint("garbled")
    docs = [
        # Two scans of the same physical doc (identical pHash, near dHash); each
        # read a different field -> fusion should combine them.
        {"docId": "DOC-A", "fingerprint": empty_fp, "dhash": "949cacece898bcdc",
         "phash": "aa55ae55ab55aa05",
         "metadata": {"type": "rachunek", "contractor": "DUO CAFE", "amount": ""}},
        {"docId": "DOC-B", "fingerprint": empty_fp, "dhash": "949cdcecec98bcdc",
         "phash": "aa55ae55ab55aa05",
         "metadata": {"type": "rachunek", "contractor": "", "amount": "30.26"}},
        # An unrelated document (far pHash) stays on its own.
        {"docId": "DOC-C", "fingerprint": empty_fp, "dhash": "0011223344556677",
         "phash": "1122334455667788",
         "metadata": {"type": "faktura", "amount": "99.00"}},
    ]
    groups = reconcile(docs)
    assert len(groups) == 1
    group = groups[0]
    assert {group["keep"], *group["drop"]} == {"DOC-A", "DOC-B"}
    assert group["reason"] == "visual-strong"
    # Best-of-both: amount from one scan, contractor from the other.
    assert group["mergedMetadata"]["amount"] == "30.26"
    assert group["mergedMetadata"]["contractor"] == "DUO CAFE"


def test_bindings_and_runtime():
    bindings = urirun_bindings()["bindings"]
    assert set(bindings) == ALL_ROUTES
    json.dumps(urirun_bindings())


def test_runtime_executes_identify_from_compiled_registry(tmp_path: Path):
    image = tmp_path / "scan.jpg"
    Image.new("RGB", (240, 360), (245, 244, 235)).save(image)
    registry = urirun.compile_registry(json.loads(json.dumps(urirun_bindings())))
    env = v2.run(
        ROUTE_IDENTIFY,
        registry,
        payload={"text": "DUO CAFE\nKWOTA: 30,26 zl\n" + _RECEIPT_TOKENS, "image": str(image),
                 "metadata": {"amount": "30.26", "type": "rachunek", "date": "2026-06-19", "contractor": "duo cafe"}},
        mode="execute",
        policy=urirun.policy(allow=["docid://*"]),
    )
    assert env["ok"] is True
    data = urirun.result_data(env)
    assert data["ok"] is True
    assert data["fingerprint"]["number"] == "181149"
    assert data["completeness"] == 5


def test_manifest():
    manifest = connector_manifest()
    assert manifest["id"] == "docid"
    assert manifest["uriSchemes"] == ["docid"]
    assert set(manifest["routes"]) == ALL_ROUTES
    json.dumps(manifest)
