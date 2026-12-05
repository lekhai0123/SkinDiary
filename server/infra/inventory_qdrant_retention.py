"""Read-only Qdrant retention inventory. Never deletes collections or points."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values


SERVER = Path(__file__).resolve().parents[1]
RUNTIME = SERVER / "infra" / "runtime"


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def inventory() -> dict:
    env = dotenv_values(SERVER / ".env")
    url = (env.get("QDRANT_URL") or "http://127.0.0.1:6333").rstrip("/")
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Retention inventory only permits a loopback HTTP Qdrant URL.")
    headers = {"api-key": env.get("QDRANT_API_KEY") or ""}
    main_collection = env.get("QDRANT_COLLECTION") or "skindiary_kb_bge_m3"
    report_collection = _read_json(RUNTIME / "report-rag.json").get("collection")
    temporary_prefixes = ("engineering_", "qa_tam_", "qa_cau_tra_loi_", "backup_verify_", "test_")

    with httpx.Client(timeout=5.0, headers=headers) as client:
        response = client.get(f"{url}/collections")
        response.raise_for_status()
        entries = response.json().get("result", {}).get("collections", [])
        output = []
        for entry in entries:
            name = entry.get("name")
            if not isinstance(name, str):
                continue
            detail_response = client.get(f"{url}/collections/{name}")
            detail_response.raise_for_status()
            detail = detail_response.json().get("result", {})
            references = []
            if name == main_collection:
                references.append("QDRANT_COLLECTION")
            if name == report_collection:
                references.append("infra/runtime/report-rag.json")
            temporary_name = name.startswith(temporary_prefixes)
            if references:
                disposition = "preserve_configured"
            elif temporary_name:
                disposition = "review_temporary_name_but_preserve"
            else:
                disposition = "preserve_unknown_owner_or_reference"
            output.append({
                "name": name,
                "status": detail.get("status"),
                "points_count": detail.get("points_count"),
                "referenced_by": references,
                "temporary_name_prefix": temporary_name,
                "disposition": disposition,
            })

    return {
        "inventory_mode": "read_only_dry_run",
        "delete_performed": False,
        "collection_count": len(output),
        "collections": output,
        "policy": "Preserve configured and unknown collections. A temporary-looking name is a review hint, never automatic delete authorization.",
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), ensure_ascii=False, indent=2))
