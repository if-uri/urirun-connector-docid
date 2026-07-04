# urirun-connector-docid

**Document identity & dedup** — connector ekosystemu [ifURI / urirun](https://github.com/if-uri/urirun).
Schemat URI: `docid://`

Identify scanned receipts/invoices by OCR-stable transaction tokens plus a perceptual hash, so the same physical document photographed several times collapses onto one archived document — and a later, better scan supersedes a worse one.

## Opis

Skanowanie tego samego paragonu kilka razy daje za każdym razem inny obraz i dryfujący OCR (kwota → „nieznana", sprzedawca przekręcony). Dokładne odciski (docid, sha256 bajtów/tekstu) traktują wtedy każdy skan jako nowy dokument i archiwum zapełnia się duplikatami.

`docid://` rozwiązuje to, identyfikując dokument po **stabilnych, charakterystycznych tokenach transakcji** — numer rachunku/faktury, kod autoryzacji, godzina transakcji, końcówka karty — celowo ignorując tokeny stałe dla terminala (POS ID/MID/AID, które są takie same dla każdej transakcji). Perceptual hash (`dHash` + `pHash`) potwierdza wizualnie.

Logika deduplikacji mieszka w pakiecie bazowym `docid.dedup`. Ten konektor jest cienką warstwą URI: wystawia route'y `docid://...`, ale nie utrzymuje własnych kopii algorytmów fingerprintu, hashy obrazu ani reconcile.

- `docid://host/document/query/identify` — zwraca fingerprint + dHash + pHash + docId + kompletność metadanych dla skanu.
- `docid://host/document/query/evaluate` — decyduje, czy skan jest **nowy**, jest **duplikatem** zarchiwizowanego dokumentu, czy powinien **zastąpić** mniej kompletny wcześniejszy skan.

Uruchamiany po `ocr://` / `smartcrop://`, a przed archiwizacją.

## Funkcje (import bezpośredni)

```python
from urirun_connector_docid import (
    transaction_fingerprint, fingerprint_match_count,
    image_dhash, image_phash, dhash_distance, metadata_completeness,
    document_id, find_duplicate, evaluate, document_signature,
)
```

## Wymagania

- **python:** urirun, docid
- `docid.dedup` odpowiada za fallback sha256 tekstu/pliku, `dHash`, `pHash`, scoring metadanych i grupowanie duplikatów.

## Instalacja (dev)

```bash
pip install -e .
pytest -q
```

## Powiązane

- Rdzeń: [if-uri/urirun](https://github.com/if-uri/urirun)
- Crop przed OCR: [urirun-connector-smart-crop](https://github.com/if-uri/urirun-connector-smart-crop)
- OCR / tekst: [urirun-connector-doc](https://github.com/if-uri/urirun-connector-doc)
- Hub connectorów: [connect.ifuri.com](https://connect.ifuri.com)

---
Kategoria: Documents · Słowa kluczowe: docid, dedup, fingerprint, perceptual-hash, receipt, invoice, ocr · Wydawca: if-uri
