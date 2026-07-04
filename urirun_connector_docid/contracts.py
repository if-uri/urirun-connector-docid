# Author: Tom Sapletta · https://tom.sapletta.com
# Part of the ifURI solution.
"""Route contracts for the docid connector — document identity and deduplication, read-only."""
from __future__ import annotations

from urirun_connectors_toolkit.contract_gate import Contract

CONTRACTS: dict[str, Contract] = {
    "document/query/identify": Contract(
        version="v1",
        effect="query",
        reversible=False,
        inp={"text": "?str", "image": "?str", "metadata": "?obj"},
        out={"ok": "bool", "id": "str", "fingerprint": "obj"},
        errors=("precondition-unmet",),
        examples=(
            {
                "payload": {"text": "Invoice total 100 PLN"},
                "result": {
                    "ok": True,
                    "connector": "docid",
                    "id": "doc:abc123",
                    "fingerprint": {"hash": "abc123", "phash": "def456", "tokens": ["invoice", "100"]},
                },
            },
        ),
    ),
    "document/query/evaluate": Contract(
        version="v1",
        effect="query",
        reversible=False,
        inp={"candidate": "?obj", "documents": "?list"},
        out={"ok": "bool", "decision": "str", "match": "?obj"},
        errors=("precondition-unmet",),
        examples=(
            {
                "payload": {"candidate": {"id": "doc:abc123", "fingerprint": {}}, "documents": []},
                "result": {
                    "ok": True,
                    "connector": "docid",
                    "decision": "new",
                    "match": None,
                },
            },
        ),
    ),
    "document/query/reconcile": Contract(
        version="v1",
        effect="query",
        reversible=False,
        inp={"documents": "?list"},
        out={"ok": "bool", "groups": "list", "count": "int"},
        errors=(),
        examples=(
            {
                "payload": {"documents": []},
                "result": {
                    "ok": True,
                    "connector": "docid",
                    "groups": [],
                    "count": 0,
                },
            },
        ),
    ),
}
