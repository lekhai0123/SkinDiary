"""The Qdrant retention planner is read-only and preserves unknown collections."""
import json

import pytest

from infra import inventory_qdrant_retention as retention


class _Response:
    def __init__(self, value):
        self.value = value

    def raise_for_status(self):
        return None

    def json(self):
        return self.value


def test_inventory_is_read_only_and_preserves_unknown_collections(monkeypatch):
    monkeypatch.setattr(retention, "dotenv_values", lambda _: {
        "QDRANT_URL": "http://127.0.0.1:6333",
        "QDRANT_API_KEY": "fixture-secret-must-not-be-reported",
        "QDRANT_COLLECTION": "active_kb",
    })
    monkeypatch.setattr(retention, "_read_json", lambda _: {"collection": "report_kb"})

    class FakeClient:
        def __init__(self, timeout, headers):
            assert timeout == 5.0
            assert headers == {"api-key": "fixture-secret-must-not-be-reported"}
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def get(self, url):
            self.calls.append(("GET", url))
            if url.endswith("/collections"):
                return _Response({"result": {"collections": [{"name": n} for n in (
                    "active_kb", "report_kb", "engineering_old", "unknown_data")
                ]}})
            name = url.rsplit("/", 1)[-1]
            return _Response({"result": {"status": "green", "points_count": 4}})

    clients = []

    def create_client(**kwargs):
        client = FakeClient(**kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(retention.httpx, "Client", create_client)
    result = retention.inventory()
    rows = {row["name"]: row for row in result["collections"]}

    assert result["inventory_mode"] == "read_only_dry_run"
    assert result["delete_performed"] is False
    assert all(method == "GET" for method, _ in clients[0].calls)
    assert rows["active_kb"]["disposition"] == "preserve_configured"
    assert rows["report_kb"]["referenced_by"] == ["infra/runtime/report-rag.json"]
    assert rows["engineering_old"]["disposition"] == "review_temporary_name_but_preserve"
    assert rows["unknown_data"]["disposition"] == "preserve_unknown_owner_or_reference"
    assert "fixture-secret-must-not-be-reported" not in json.dumps(result)


def test_inventory_refuses_non_loopback_qdrant(monkeypatch):
    monkeypatch.setattr(retention, "dotenv_values", lambda _: {
        "QDRANT_URL": "http://192.0.2.10:6333",
        "QDRANT_API_KEY": "unused",
    })

    class NeverClient:
        def __init__(self, **kwargs):
            pytest.fail("Must reject remote Qdrant before making an HTTP request.")

    monkeypatch.setattr(retention.httpx, "Client", NeverClient)
    with pytest.raises(ValueError, match="loopback"):
        retention.inventory()
