#!/usr/bin/env python3
"""test_lake_ledger.py — tests for the Unified Receipt Ledger.

Covers the keystone receipt-ingest + query path end to end:

  * ingest idempotency (dedupe on receipt id/hash)
  * Khipu hash-chain linkage (prev_hash -> chain_hash, monotonic chain_index)
  * NDJSON / JSON-array batch ingest
  * query filters (organ, since, limit) and newest-first ordering
  * chain-head correctness + cross-component verifiability
  * honest energy labels (UNAVAILABLE — joules never fabricated)
  * durability across a simulated process restart (state rebuilt from disk)
  * the fire-and-forget client never raises

Run with the repo test runner:
    pytest scripts/test_lake_ledger.py -q
or directly:
    python3 scripts/test_lake_ledger.py

stdlib + pytest + FastAPI TestClient.
"""
from __future__ import annotations

import io
import json
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from szl_lake_store import (  # noqa: E402
    ReceiptIdentityConflict,
    ReceiptLedger,
    canonical_hash,
)
import szl_lake_server  # noqa: E402
import szl_lake_client  # noqa: E402


def _partition_files(root: str, organ: str) -> list[str]:
    """On-disk NDJSON partition file(s) for one organ (for tamper tests)."""
    d = os.path.join(root, organ)
    return sorted(os.path.join(d, f) for f in os.listdir(d)
                  if f.endswith(".ndjson"))


def _read_envelopes(root: str, organ: str) -> list[dict]:
    import json as _json
    envs = []
    for p in _partition_files(root, organ):
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    envs.append(_json.loads(line))
    return envs


def _rewrite_envelopes(root: str, organ: str, envs: list[dict]) -> None:
    """Overwrite an organ's single-partition file with the given envelopes."""
    import json as _json
    paths = _partition_files(root, organ)
    assert len(paths) == 1, "helper assumes a single partition file"
    with open(paths[0], "w", encoding="utf-8") as fh:
        for e in envs:
            fh.write(_json.dumps(e, sort_keys=True,
                                 separators=(",", ":")) + "\n")


def make_receipt(rid: str, organ: str = "a11oy", ts: str = "2026-06-28T10:00:00Z",
                 energy=None, decision: str = "ADMIT") -> dict:
    """A receipt in the live DSSE shape a11oy emits."""
    rec = {
        "id": rid,
        "ts": ts,
        "organ": organ,
        "decision": decision,
        "governance": {"lambda": 0.5, "gates": ["spectral", "persistence"]},
        "dsse": {
            "payloadType": "application/vnd.szl.receipt+json",
            "payload": "eyJ4IjoxfQ==",
            "signatures": [{"sig": "MEUCIQ...", "keyid": "a11oy-p256"}],
        },
    }
    if energy is not None:
        rec["energy"] = energy
    return rec


@pytest.fixture()
def ledger(tmp_path):
    return ReceiptLedger(root=str(tmp_path / "khipu"))


@pytest.fixture()
def client(tmp_path):
    led = ReceiptLedger(root=str(tmp_path / "khipu_srv"))
    szl_lake_server.app.state.ledger = led
    c = TestClient(szl_lake_server.app)
    yield c, led
    szl_lake_server.app.state.ledger = None


# ---------------------------------------------------------------- store ----

def test_append_accepts_and_returns_chain_head(ledger):
    r = ledger.append(make_receipt("r1"))
    assert r["accepted"] is True
    assert r["duplicate"] is False
    assert r["receipt_id"] == "r1"
    assert r["chain_index"] == 1
    assert r["chain_head"] and len(r["chain_head"]) == 64  # sha3-256 hex
    assert r["ledger_offset"] == 1


def test_idempotent_on_duplicate_id(ledger):
    receipt = make_receipt("dup")
    first = ledger.append(receipt)
    second = ledger.append(dict(receipt))
    assert first["accepted"] is True
    assert second["accepted"] is False
    assert second["duplicate"] is True
    # head must not advance on a duplicate
    assert second["chain_head"] == first["chain_head"]
    assert second["chain_index"] == first["chain_index"]
    head = ledger.chain_head("a11oy")
    assert head["count"] == 1
    # v2: the same id submitted with DIFFERENT bytes is a fail-closed
    # identity conflict, never a silent duplicate.
    with pytest.raises(ReceiptIdentityConflict):
        ledger.append(make_receipt("dup", decision="REJECT"))


def test_chain_linkage_and_recompute(ledger):
    ledger.append(make_receipt("c1"))
    ledger.append(make_receipt("c2"))
    ledger.append(make_receipt("c3"))
    envs = sorted(ledger.query(organ="a11oy", limit=100),
                  key=lambda e: e["chain_index"])
    assert [e["chain_index"] for e in envs] == [1, 2, 3]
    # genesis prev_hash is null
    assert envs[0]["prev_hash"] is None
    # each prev_hash links to the prior chain_hash
    assert envs[1]["prev_hash"] == envs[0]["chain_hash"]
    assert envs[2]["prev_hash"] == envs[1]["chain_hash"]
    # chain_hash is the documented SHA3-256 over the canonical link object.
    # v2 links additionally commit receipt_body_hash (the full receipt body)
    # when present; legacy v1 records omit it.
    for e in envs:
        link = {
            "prev_hash": e["prev_hash"],
            "receipt_id": e["receipt_id"],
            "organ": e["organ"],
            "ts": e["ts"],
            "chain_index": e["chain_index"],
        }
        if e.get("receipt_body_hash") is not None:
            link["receipt_body_hash"] = e["receipt_body_hash"]
        recomputed = canonical_hash(link)
        assert recomputed == e["chain_hash"]


def test_chain_head_matches_last_link(ledger):
    ledger.append(make_receipt("h1"))
    last = ledger.append(make_receipt("h2"))
    head = ledger.chain_head("a11oy")
    assert head["chain_head"] == last["chain_head"]
    assert head["chain_index"] == 2
    assert head["count"] == 2
    assert head["chain_alg"] == "sha3_256"


def test_per_organ_chains_are_independent(ledger):
    ledger.append(make_receipt("a", organ="ouroboros"))
    ledger.append(make_receipt("b", organ="hatun-mcp"))
    ledger.append(make_receipt("c", organ="ouroboros"))
    assert ledger.chain_head("ouroboros")["count"] == 2
    assert ledger.chain_head("hatun-mcp")["count"] == 1


def test_batch_ndjson_ingest_with_dedupe(ledger):
    batch = [make_receipt(f"b{i}") for i in range(5)] + [make_receipt("b0")]
    res = ledger.append_batch(batch)
    assert res["total"] == 6
    assert res["accepted"] == 5
    assert res["duplicates"] == 1
    assert ledger.chain_head("a11oy")["count"] == 5


def test_query_filters(ledger):
    ledger.append(make_receipt("old", ts="2026-06-01T00:00:00Z"))
    ledger.append(make_receipt("new", ts="2026-06-28T00:00:00Z"))
    ledger.append(make_receipt("other", organ="szl-router",
                               ts="2026-06-28T00:00:00Z"))
    # organ filter
    a11 = ledger.query(organ="a11oy", limit=100)
    assert {e["receipt_id"] for e in a11} == {"old", "new"}
    # since filter
    recent = ledger.query(organ="a11oy", since="2026-06-15T00:00:00Z")
    assert {e["receipt_id"] for e in recent} == {"new"}
    # limit
    assert len(ledger.query(limit=1)) == 1


def test_query_newest_first(ledger):
    ledger.append(make_receipt("first", ts="2026-06-01T00:00:00Z"))
    ledger.append(make_receipt("second", ts="2026-06-20T00:00:00Z"))
    out = ledger.query(organ="a11oy", limit=10)
    assert out[0]["receipt_id"] == "second"


def test_energy_unavailable_when_absent(ledger):
    ledger.append(make_receipt("no-energy"))
    env = ledger.query(organ="a11oy")[0]
    assert env["energy"] == {"label": "UNAVAILABLE"}


def test_energy_measured_when_numeric(ledger):
    ledger.append(make_receipt("with-energy", energy=12.5))
    env = ledger.query(organ="a11oy")[0]
    assert env["energy"]["label"] == "MEASURED"
    assert env["energy"]["joules"] == 12.5


def test_content_dedupe_when_no_id(ledger):
    rec = {"organ": "vsp-otel", "ts": "2026-06-28T00:00:00Z", "decision": "X"}
    a = ledger.append(dict(rec))
    b = ledger.append(dict(rec))
    assert a["accepted"] is True
    assert b["duplicate"] is True


def test_invalid_organ_rejected(ledger):
    with pytest.raises(ValueError):
        ledger.append(make_receipt("bad", organ="../escape"))


def test_durability_across_restart(tmp_path):
    root = str(tmp_path / "persist")
    led1 = ReceiptLedger(root=root)
    led1.append(make_receipt("p1"))
    led1.append(make_receipt("p2"))
    head1 = led1.chain_head("a11oy")
    # simulate a fresh process: brand-new ledger object over the same dir
    led2 = ReceiptLedger(root=root)
    head2 = led2.chain_head("a11oy")
    assert head2 == head1
    # dedupe survives restart
    assert led2.append(make_receipt("p1"))["duplicate"] is True
    # and the chain continues correctly from the rebuilt head
    cont = led2.append(make_receipt("p3"))
    assert cont["chain_index"] == 3
    assert cont["accepted"] is True


# --------------------------------------------------------------- server ----

def test_post_single_receipt(client):
    c, _ = client
    resp = c.post("/api/lake/v1/receipts", json=make_receipt("s1"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] is True
    assert body["chain_index"] == 1


def test_post_duplicate_returns_duplicate(client):
    c, _ = client
    c.post("/api/lake/v1/receipts", json=make_receipt("sdup"))
    resp = c.post("/api/lake/v1/receipts", json=make_receipt("sdup"))
    assert resp.status_code == 200
    assert resp.json()["duplicate"] is True


def test_post_ndjson_batch(client):
    c, _ = client
    import json as _json
    lines = "\n".join(_json.dumps(make_receipt(f"n{i}")) for i in range(3))
    resp = c.post("/api/lake/v1/receipts", content=lines,
                  headers={"Content-Type": "application/x-ndjson"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == 3
    assert body["total"] == 3


def test_post_json_array_batch(client):
    c, _ = client
    resp = c.post("/api/lake/v1/receipts",
                  json=[make_receipt("arr1"), make_receipt("arr2")])
    assert resp.status_code == 200
    assert resp.json()["accepted"] == 2


def test_post_empty_body_is_400(client):
    c, _ = client
    resp = c.post("/api/lake/v1/receipts", content="",
                  headers={"Content-Type": "application/json"})
    assert resp.status_code == 400


def test_get_receipts_query(client):
    c, _ = client
    c.post("/api/lake/v1/receipts", json=make_receipt("q1", organ="szl-mesh"))
    resp = c.get("/api/lake/v1/receipts", params={"organ": "szl-mesh"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert body["results"][0]["receipt_id"] == "q1"


def test_get_chain_head(client):
    c, _ = client
    c.post("/api/lake/v1/receipts", json=make_receipt("ch1", organ="szl-trust"))
    resp = c.get("/api/lake/v1/chain/head", params={"organ": "szl-trust"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert body["chain_index"] == 1
    assert body["chain_head"]


def test_get_chain_head_invalid_organ_400(client):
    c, _ = client
    resp = c.get("/api/lake/v1/chain/head", params={"organ": "../x"})
    assert resp.status_code == 400


def test_health(client):
    c, _ = client
    c.post("/api/lake/v1/receipts", json=make_receipt("hh1", organ="ouroboros"))
    c.post("/api/lake/v1/receipts", json=make_receipt("hh2", organ="hatun-mcp"))
    resp = c.get("/api/lake/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_receipts"] == 2
    assert body["chain_alg"] == "sha3_256"
    assert set(body["organs"]) == {"ouroboros", "hatun-mcp"}


# --------------------------------------------------------------- client ----

def test_client_noop_without_sink(monkeypatch):
    monkeypatch.delenv("SZL_RECEIPT_SINK", raising=False)
    out = szl_lake_client.emit_receipt(make_receipt("x"))
    assert out["ok"] is False
    assert "unset" in out["reason"]


def test_client_never_raises_on_bad_target(monkeypatch):
    # Unreachable host must be swallowed, not raised.
    out = szl_lake_client.emit_receipt(
        make_receipt("x"), base_url="http://127.0.0.1:1", timeout=0.2)
    assert out["ok"] is False


def test_client_handles_unserializable(monkeypatch):
    monkeypatch.setenv("SZL_RECEIPT_SINK", "http://127.0.0.1:1")
    out = szl_lake_client.emit_receipt({"bad": {1, 2, 3}})  # set not JSON
    assert out["ok"] is False
    assert "serializable" in out["reason"]


def test_client_round_trip_against_testclient(client, monkeypatch):
    # Drive the real client POST path through an in-process WSGI/ASGI client by
    # pointing urllib at a live uvicorn would be heavy; instead assert the
    # server accepts what the client serializes (shape parity).
    c, led = client
    body = szl_lake_client.json.dumps(make_receipt("rt1")).encode()
    resp = c.post("/api/lake/v1/receipts", content=body,
                  headers={"Content-Type": "application/json"})
    assert resp.status_code == 200
    assert resp.json()["accepted"] is True


# ------------------------------------------------- chain verify (tamper) ----
# Adversarial, on-disk tamper-evidence tests for ReceiptLedger.verify_chain.
# Each mutates the actual NDJSON partition on disk and asserts the verifier
# re-derives the Khipu chain and FLAGS the break — the honest tamper-EVIDENT
# guarantee (advisory; Khipu is Conjecture 2, not a proven theorem).

def test_verify_clean_chain_is_ok(ledger):
    ledger.append(make_receipt("v1"))
    ledger.append(make_receipt("v2"))
    ledger.append(make_receipt("v3"))
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is True
    assert rep["broken"] == []
    assert rep["count"] == 3
    assert rep["chain_index"] == 3
    assert rep["chain_head"] == ledger.chain_head("a11oy")["chain_head"]


def test_verify_empty_organ_is_ok(ledger):
    rep = ledger.verify_chain("never-written")
    assert rep["ok"] is True
    assert rep["count"] == 0
    assert rep["chain_head"] is None


def test_verify_invalid_organ_rejected(ledger):
    with pytest.raises(ValueError):
        ledger.verify_chain("../escape")


def test_verify_detects_committed_field_tamper(ledger):
    # Mutate a COMMITTED link field (receipt_id) without recomputing the hash.
    ledger.append(make_receipt("t1"))
    ledger.append(make_receipt("t2"))
    envs = _read_envelopes(ledger.root, "a11oy")
    envs[1]["receipt_id"] = "forged-id"
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    kinds = {b["kind"] for b in rep["broken"]}
    # receipt_id feeds the link hash AND must match the body identity:
    assert "chain_hash_mismatch" in kinds
    assert "receipt_id_mismatch" in kinds


def test_verify_detects_chain_hash_bitflip(ledger):
    ledger.append(make_receipt("bf1"))
    ledger.append(make_receipt("bf2"))
    envs = _read_envelopes(ledger.root, "a11oy")
    h = envs[1]["chain_hash"]
    envs[1]["chain_hash"] = ("0" if h[0] != "0" else "1") + h[1:]
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    kinds = {b["kind"] for b in rep["broken"]}
    # the flipped head no longer re-derives, and it breaks the NEXT prev link
    assert "chain_hash_mismatch" in kinds


def test_verify_detects_truncation(ledger):
    ledger.append(make_receipt("d1"))
    ledger.append(make_receipt("d2"))
    ledger.append(make_receipt("d3"))
    envs = _read_envelopes(ledger.root, "a11oy")
    del envs[1]  # drop the middle receipt -> index gap + broken prev link
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    kinds = {b["kind"] for b in rep["broken"]}
    assert "index_discontinuity" in kinds
    assert "prev_hash_mismatch" in kinds


def test_verify_detects_reorder(ledger):
    ledger.append(make_receipt("o1"))
    ledger.append(make_receipt("o2"))
    ledger.append(make_receipt("o3"))
    envs = _read_envelopes(ledger.root, "a11oy")
    envs[0], envs[1] = envs[1], envs[0]  # swap first two lines
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    kinds = {b["kind"] for b in rep["broken"]}
    assert "index_discontinuity" in kinds


def test_verify_detects_idless_body_tamper(ledger):
    # A content-addressed (id-less) receipt is bound IN FULL: editing any body
    # field must be caught (its identity no longer hashes to receipt_id).
    rec = {"organ": "a11oy", "ts": "2026-06-28T10:00:00Z", "decision": "ADMIT"}
    ledger.append(dict(rec))
    envs = _read_envelopes(ledger.root, "a11oy")
    envs[0]["receipt"]["decision"] = "REJECT"  # tamper the stored body
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    assert "receipt_id_mismatch" in {b["kind"] for b in rep["broken"]}


def test_verify_honest_scope_idbearing_nonid_field(ledger):
    # HONEST SCOPE (v2): since the v2 link upgrade the chain commits to the
    # complete receipt body via receipt_body_hash, not just identity +
    # ordering. Editing a NON-identity field now IS detectable by chain
    # verification, so the old v1 boundary ("not detectable via the hash-chain
    # alone") no longer holds. This test pins the stronger v2 guarantee so it
    # is never silently weakened back to v1.
    ledger.append(make_receipt("sc1", decision="ADMIT"))
    envs = _read_envelopes(ledger.root, "a11oy")
    envs[0]["receipt"]["decision"] = "REJECT"  # non-identity field, id unchanged
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    ledger.reload()
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False  # v2: body edits break the chain link


def test_verify_reads_disk_not_cache(ledger):
    # verify_chain must consult authoritative on-disk state, not the in-memory
    # mirror — otherwise it could not catch tampering behind a running process.
    ledger.append(make_receipt("dc1"))
    ledger.append(make_receipt("dc2"))
    _ = ledger.chain_head("a11oy")  # warm the in-memory cache
    envs = _read_envelopes(ledger.root, "a11oy")
    envs[1]["organ"] = "a11oy"  # keep organ, but corrupt ts (committed field)
    envs[1]["ts"] = "1999-01-01T00:00:00Z"
    _rewrite_envelopes(ledger.root, "a11oy", envs)
    # NOTE: no reload() — cache is stale/clean, disk is tampered.
    rep = ledger.verify_chain("a11oy")
    assert rep["ok"] is False
    assert "chain_hash_mismatch" in {b["kind"] for b in rep["broken"]}


# ----------------------------------------------- chain verify (server) ------

def test_get_chain_verify_ok(client):
    c, _ = client
    c.post("/api/lake/v1/receipts", json=make_receipt("sv1", organ="szl-mesh"))
    c.post("/api/lake/v1/receipts", json=make_receipt("sv2", organ="szl-mesh"))
    resp = c.get("/api/lake/v1/chain/verify", params={"organ": "szl-mesh"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["count"] == 2
    assert body["broken"] == []


def test_get_chain_verify_detects_tamper(client):
    c, led = client
    c.post("/api/lake/v1/receipts", json=make_receipt("svt1", organ="ouroboros"))
    c.post("/api/lake/v1/receipts", json=make_receipt("svt2", organ="ouroboros"))
    envs = _read_envelopes(led.root, "ouroboros")
    envs[0]["chain_index"] = 99  # committed field tamper
    _rewrite_envelopes(led.root, "ouroboros", envs)
    led.reload()
    resp = c.get("/api/lake/v1/chain/verify", params={"organ": "ouroboros"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert len(body["broken"]) >= 1


def test_get_chain_verify_invalid_organ_400(client):
    c, _ = client
    resp = c.get("/api/lake/v1/chain/verify", params={"organ": "../x"})
    assert resp.status_code == 400


# ------------------------------------------ fail-closed recovery (server) ---

def test_corrupted_organ_refuses_ingest_with_503(client):
    c, led = client
    c.post("/api/lake/v1/receipts", json=make_receipt("fc1", organ="szl-mesh"))
    c.post("/api/lake/v1/receipts", json=make_receipt("fc2", organ="szl-mesh"))
    envs = _read_envelopes(led.root, "szl-mesh")
    envs[1]["chain_index"] = 41  # tampered link metadata on the head
    _rewrite_envelopes(led.root, "szl-mesh", envs)
    path = _partition_files(led.root, "szl-mesh")[0]
    with open(path, "rb") as fh:
        before = fh.read()
    led.reload()  # simulate a restart over the tampered partition

    resp = c.post("/api/lake/v1/receipts", json=make_receipt("fc3",
                                                             organ="szl-mesh"))
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"] == "ledger_corrupted"
    assert body["corruption"]["line"] == 2
    assert body["corruption"]["reason"] == "index_discontinuity"
    head = c.get("/api/lake/v1/chain/head", params={"organ": "szl-mesh"})
    assert head.status_code == 503
    health = c.get("/api/lake/v1/health").json()
    assert health["ok"] is False
    assert health["corrupted_organs"] == ["szl-mesh"]
    with open(path, "rb") as fh:
        assert fh.read() == before  # corrupt evidence left byte-identical
    # other organs keep working
    ok = c.post("/api/lake/v1/receipts", json=make_receipt("fc4",
                                                           organ="ouroboros"))
    assert ok.status_code == 200
    assert ok.json()["accepted"] is True


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
@pytest.mark.parametrize("mode", ["object", "array", "ndjson"])
def test_http_rejects_nonfinite_receipts_before_any_batch_write(client, token, mode):
    c, ledger = client
    valid = '{"organ":"audit","id":"first","value":1}'
    invalid = '{"organ":"audit","id":"bad","metadata":{"value":' + token + '}}'
    body = {"object": invalid, "array": f"[{valid},{invalid}]",
            "ndjson": f"{valid}\n{invalid}\n"}[mode]
    content_type = "application/x-ndjson" if mode == "ndjson" else "application/json"
    response = c.post("/api/lake/v1/receipts", content=body,
                      headers={"content-type": content_type})
    assert response.status_code == 400
    assert ledger.query(organ="audit") == []
    assert ledger.health()["total_receipts"] == 0


def test_finite_values_and_strings_still_round_trip(client):
    c, ledger = client
    receipt = {"organ": "audit", "id": "finite", "metadata": {
        "values": [0, 1.25, -2.5, 1e308, True, None, "NaN", "Infinity"],
    }}
    response = c.post("/api/lake/v1/receipts", json=receipt)
    assert response.status_code == 200
    assert response.json()["accepted"] is True
    response = c.get("/api/lake/v1/receipts?organ=audit")
    assert response.status_code == 200
    assert response.json()["results"][0]["receipt"] == receipt
    assert ledger.verify_chain("audit")["ok"] is True



def _route_client_to_fixture(c, monkeypatch, reply=None, *, rewrite_length=False):
    """Send actual client bytes through the in-process ASGI app, never a socket."""
    calls = []

    def post(request, timeout):
        response = c.post(request.full_url, content=request.data, headers=dict(request.header_items()))
        calls.append(response)
        body = response.content if reply is None else reply(response)
        stream = io.BytesIO(body)
        stream.status = response.status_code
        stream.headers = response.headers.copy()
        if rewrite_length:
            # A semantic subset fixture has valid framing; a transport
            # truncation fixture deliberately retains the original length.
            stream.headers["Content-Length"] = str(len(body))
        return stream

    monkeypatch.setattr(szl_lake_client.urllib.request, "build_opener",
                        lambda *_handlers: SimpleNamespace(open=post))
    return calls


def test_client_validates_real_server_acknowledgments(client, monkeypatch):
    """Exercise real serialization, HTTP handlers, ledger and acknowledgment."""
    c, led = client
    calls = _route_client_to_fixture(c, monkeypatch)
    receipt = {"organ": " Test ", "value": "λ", "nested": {1: "normalized on wire"}}
    first = szl_lake_client.emit_receipt(receipt, base_url="http://testserver")
    duplicate = szl_lake_client.emit_receipt(receipt, base_url="http://testserver")
    singleton = szl_lake_client.emit_batch([receipt], base_url="http://testserver/api/lake/v1")
    batch = szl_lake_client.emit_batch([receipt, make_receipt("new", organ="test")],
                                     base_url="http://testserver/api/lake/v1/receipts")
    for result in (first, duplicate, singleton, batch):
        assert result["ok"] is True, result
        assert result["delivery_state"] == "SINK_ACKNOWLEDGED"
        assert result["signature_verified"] is False
        assert result["durability_verified"] is False
    assert first["response"]["accepted"] is True
    assert duplicate["response"]["duplicate"] is True
    assert batch["response"]["accepted"] == 1
    assert batch["response"]["duplicates"] == 1
    assert len(calls) == 4
    assert led.chain_head("test")["count"] == 2


def test_client_failed_batch_keeps_delivery_unknown_without_retry(client, monkeypatch):
    c, led = client
    calls = _route_client_to_fixture(c, monkeypatch)
    result = szl_lake_client.emit_batch(
        [make_receipt("stored", organ="test"), make_receipt("bad", organ="../escape")],
        base_url="http://testserver")
    assert result["ok"] is False
    assert result["delivery_state"] == "UNKNOWN"
    assert result["status"] == 400
    assert len(calls) == 1
    # The first receipt really committed before the later rejection. Reporting
    # NOT_SENT, zero writes or retrying the whole batch blindly would be false.
    assert led.chain_head("test")["count"] == 1


@pytest.mark.parametrize("fault", ["timeout_after_prefix", "incomplete_200", "truncated_200"])
def test_caller_reconciles_ambiguous_batch_against_reopened_store(client, monkeypatch, fault):
    c, led = client
    submitted = [make_receipt(rid, organ="test") for rid in ("first", "middle", "last")]
    if fault == "timeout_after_prefix":
        # The middle ID exists with a different body. The real server will
        # store the first row, reject the conflict, and never reach the last.
        led.append(dict(submitted[1], decision="HOLD"))

    def ambiguous_reply(response):
        if fault == "timeout_after_prefix":
            raise TimeoutError("injected: response lost after handler completed")
        # All writes happened, but only the first item's acknowledgment got
        # through in an otherwise well-formed, internally consistent HTTP 200.
        return json.dumps({"total": 1, "accepted": 1, "duplicates": 0,
                           "results": response.json()["results"][:1]}).encode()

    calls = _route_client_to_fixture(c, monkeypatch, ambiguous_reply,
                                     rewrite_length=(fault == "incomplete_200"))
    result = szl_lake_client.emit_batch(submitted, base_url="http://testserver")
    assert [r.status_code for r in calls] == ([400] if fault == "timeout_after_prefix" else [200])
    assert result["ok"] is False and result["delivery_state"] == "UNKNOWN"
    if fault == "incomplete_200":
        assert result["status"] == 200 and "does not bind" in result["reason"]
    elif fault == "truncated_200":
        assert result["status"] == 200 and "incomplete receipt acknowledgment" in result["reason"]
    else:
        assert "TimeoutError" in result["reason"]

    # Operator readback, NOT a client retry. No concurrent writes in this
    # fixture; absence is meaningful only for a complete, validated snapshot.
    recovered = ReceiptLedger(led.root)
    report = recovered.verify_chain("test")
    assert report["ok"] is True
    rows = recovered.query(organ="test", limit=0)
    assert len(rows) == report["count"]
    digests = {(row["organ"], row["receipt_id"]): row["receipt_body_hash"] for row in rows}
    observed = []
    for body in submitted:
        digest = digests.get((body["organ"], body["id"]))
        observed.append("absent" if digest is None else
                        "match" if digest == canonical_hash(body) else "conflict")
    if fault == "timeout_after_prefix":
        assert observed == ["match", "conflict", "absent"]
    else:
        assert observed == ["match", "match", "match"]
    assert len(calls) == 1

if __name__ == "__main__":
    sys.exit(pytest.main([os.path.abspath(__file__), "-q"]))
