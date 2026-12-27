> **SZL Holdings** · Doctrine v11 · Λ = Conjecture 1 (advisory, never "green"/theorem) · canonical [a-11-oy.com](https://a-11-oy.com)

# SZL Holdings Data Lake — `szl-lake`
<!-- szl:header v1 -->
<!-- Native identity: szl-brand@4309f6fce89179331b0b3ed8c99494e76c5be256; Orbit v2 icon. -->
<p>
  <a href="https://github.com/szl-holdings">
    <img src="https://raw.githubusercontent.com/szl-holdings/szl-brand/4309f6fce89179331b0b3ed8c99494e76c5be256/kit/logos/orbit-v2/suite/szl-icon-32.svg" alt="SZL Holdings — Orbit v2" width="32" height="32" />
  </a>
</p>

**Control before action. Evidence after.**

[Product](https://a-11-oy.com) · [Proof](https://a11oy.net) · [GitHub organization](https://github.com/szl-holdings)
<!-- /szl:header -->

[![HF Dataset](https://img.shields.io/badge/HF%20Dataset-SZLHOLDINGS%2Fszl--lake-FFD21E?style=flat-square&logo=huggingface&logoColor=000)](https://huggingface.co/datasets/SZLHOLDINGS/szl-lake)
[![Doctrine v11 LOCKED](https://img.shields.io/badge/Doctrine-v11_LOCKED_749%2F14%2F163-d4a444?style=flat-square)](https://github.com/szl-holdings/lutar-lean/commit/c7c0ba17)
[![License](https://img.shields.io/badge/License-Apache--2.0_%7C_CC--BY--4.0-blue?style=flat-square)](LICENSE)
[![DOI Thesis v18.0](https://zenodo.org/badge/DOI/10.5281/zenodo.20434276.svg)](https://doi.org/10.5281/zenodo.20434276) [![Thesis concept DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.19944926.svg)](https://doi.org/10.5281/zenodo.19944926)

> **GitHub front door.** This repository holds the README, small JSON indexes, and manifest pointers. The **HF dataset is canonical** for all NDJSON receipts and large binaries:
> **[huggingface.co/datasets/SZLHOLDINGS/szl-lake](https://huggingface.co/datasets/SZLHOLDINGS/szl-lake)**

The SZL Data Lake is the diligence-defensible corpus of governance receipts for SZL Holdings. Signed **Khipu receipts** are aggregated here where available, on a hash-linked Merkle DAG. This dataset aggregates those receipts with formal-verification doctrine snapshots, the Zenodo paper record, SBOM pointers, and compliance attestations — so a reviewer can verify claims end-to-end. As of 2026-09-25, amaru is the only per-organ Parquet chain in `data/khipu/` whose rows carry signatures. Those signatures verify against `data/keys/org-cosign.pub` (served on the HF dataset as `keys/org-cosign.pub`), not against the key linked from each row's `verify_key_url`.

**Doctrine v11 LOCKED · 749 declarations / 14 unique axioms / 163 tracked sorries · kernel commit [`c7c0ba17`](https://github.com/szl-holdings/lutar-lean/commit/c7c0ba17)**

---

## Scope and data boundary

The GitHub repository holds the README, small JSON indexes, and manifest pointers. The Hugging Face dataset `SZLHOLDINGS/szl-lake` is canonical for all NDJSON receipts and large binaries. Clinical status and clinical-data acceptance are UNKNOWN; the excerpt does not state that the repository is non-clinical or define a patient-data or PHI policy.

## Lake Directories (7)

| Directory | Contents |
|---|---|
| `attestations/` | Section 889 (5 vendors), SLSA L1-honest level record, supply-chain self-attestation (no FedRAMP / Iron Bank / CMMC claimed) |
| `doctrine/` | v11 snapshot (749 declarations · 14 axioms · 163 sorries) pinned to kernel commit `c7c0ba17` |
| `keys/` | ECDSA P-256 cosign public keys per product |
| `khipu/` | Khipu receipts (NDJSON, append-only); not every chain carries signatures (see above) |
| `papers/` | Zenodo paper record references |
| `sboms/` | CycloneDX SBOM pointers |
| `trajectories/` | Bounded-recursion execution traces |
| `quant/` | DSSE-signed quant advisory receipts (ADVISORY / PAPER-ONLY — no execution, no custody, not financial advice; verification = integrity + origin only); `ledger/` is a ~6-hourly CI-verified mirror of the engine's autonomous paper ledger — every receipt + the full hash chain re-verified against the pinned key before each mirror lands |

---

## How to verify

### 0 — One command, offline

## What this is NOT

- The GitHub repository is not the canonical location for NDJSON receipts or large binaries.
- Not every Khipu chain carries signatures; as of 2026-09-25, amaru is the only per-organ Parquet chain in `data/khipu/` whose rows carry signatures.
- Quant receipts are ADVISORY / PAPER-ONLY: no execution, no custody, and not financial advice; verification covers integrity and origin only.
- Offline verification cannot cover cosign-keyless rows, GitHub↔HF equality, or Rekor anchors.
- The supply-chain self-attestation does not claim FedRAMP, Iron Bank, or CMMC.
- Λ = Conjecture 1 is advisory, never "green" or a theorem.

```bash
git clone https://github.com/szl-holdings/szl-lake && cd szl-lake
bash scripts/verify_lake_offline.sh
```

Re-verifies everything this clone can prove **without network**: the vendored
pinned verifier's own integrity (40-hex upstream pin + byte hash, tamper =
hard refuse), all quant genesis receipts (DSSE ed25519 vs the lake's pinned
key), the full autonomous-ledger hash chain, and every per-file sha256
manifest — then prints an honest list of what offline verification CANNOT
cover (cosign-keyless rows, GitHub↔HF equality, Rekor anchors). Verification
proves integrity + origin only, never accuracy or profitability. Requires
bash, python3, node ≥ 18.

### 1 — Fetch receipts from HF (canonical source)

```bash
# Pull a Khipu receipt stream (NDJSON, one receipt per line)
curl -fsSL \
  "https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/resolve/main/khipu/a11oy_receipts.ndjson" \
  -o a11oy_receipts.ndjson

# Or read the first receipt directly with Python
python3 -c "
import json, urllib.request
url = 'https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/resolve/main/khipu/a11oy_receipts.ndjson'
r = json.loads(urllib.request.urlopen(url).readline())
print(r['receipt_id'], r['dsse_keyid'])
"
```

### 2 — Verify DSSE signature

```bash
# Get the org-level cosign public key
curl -fsSL \
  "https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/resolve/main/keys/org-cosign.pub" \
  -o cosign.pub

# Verify a receipt blob
cosign verify-blob --key cosign.pub --signature <dsse_sig_field> <receipt-payload>
```

### 3 — Check doctrine snapshot

```bash
curl -fsSL \
  "https://huggingface.co/datasets/SZLHOLDINGS/szl-lake/resolve/main/doctrine/manifest.json"
# Must show: "doctrine": "v11", "declarations": 749, "axioms": 14, "sorries": 163,
# "kernel_commit": "c7c0ba17"
```

---

## Unified Receipt Ledger

The ledger provides a common on-disk append target for governance receipts.
Previously each organ (ouroboros, hatun-mcp, szl-router, szl-mesh, vsp-otel,
szl-trust, a11oy …) held receipts in an in-process silo that never converged,
and `szl_lake_query.py` returned a stub. This is the real ingest + query path.

**Modules**

| File | Role |
|---|---|
| `szl_lake_store.py` | Append-only, hash-chained NDJSON store (`ReceiptLedger`). A restart rebuilds state from the available partitions; it does not remember the last head. Every record is re-validated (index, prev-hash link, recomputed hash, body identity) before an append is admitted. A corrupted organ chain fails closed: appends are refused with `LedgerCorruptionError` naming the first bad line, and the corrupt bytes are left untouched. Writers sharing one store root serialize on a per-organ OS lock file (`<organ>/.writer.lock`). |
| `szl_lake_server.py` | FastAPI service exposing the ingest + query API. |
| `szl_lake_client.py` | Best-effort synchronous emitter with receipt-bound sink acknowledgments; callers must inspect the result. |
| `szl_lake_query.py` | `query_receipts(...)` now reads the real store (stub path replaced for receipts; `LakeQuery` kept importable for back-compat). |

**Run it**

From a checkout, install the HTTP server's optional dependencies first:

```bash
python -m pip install ".[serve]"
uvicorn szl_lake_server:app --host 0.0.0.0 --port 8088
# store root: $SZL_LAKE_DIR (default ./khipu)
```

The base install remains usable without FastAPI. `Installed lake server` CI
installs the `serve` extra, runs the HTTP tests, and checks the installed package
outside the checkout using a disposable synthetic ledger. The check covers
ingest/query, persistence after reopening, duplicate handling, chain verification,
and rejection of corrupted data. This is package qualification, not evidence of
a deployed server or production receipt ingestion.

### Endpoints (`/api/lake/v1`)

| Method · Path | Purpose |
|---|---|
| `POST /api/lake/v1/receipts` | Ingest one receipt (JSON object), a JSON array, or an **NDJSON batch** (`Content-Type: application/x-ndjson`). Idempotent only when both receipt `id`/`hash` and the complete canonical body match. Reusing an ID for different bytes returns HTTP 400 and does not write that conflicting receipt. Batches retain their existing per-receipt, non-atomic behavior. Returns `{accepted, ledger_offset, chain_head, chain_index, receipt_id, receipt_body_hash}` (batch returns per-receipt results). |
| `GET /api/lake/v1/receipts?organ=&since=&limit=` | Real query over the store, newest-first. `since` is an ISO timestamp. Returns only each organ's validated chain; a corrupted organ answers **503** `ledger_corrupted` instead of silently skipping bad records. |
| `GET /api/lake/v1/chain/head?organ=` | Current Khipu chain head + count for an organ (for cross-component verification). |
| `GET /api/lake/v1/chain/verify?organ=` | Re-derive an organ's Khipu chain straight from disk and report tamper-evidence: `{ok, count, chain_head, chain_index, broken:[…]}`. Detects invalid committed fields, broken links/indices, insertion, and re-ordering. A self-consistent shortened or rehashed chain needs a trusted prior head to establish historical rollback. Returns HTTP 200 even when `ok` is `false` (a detected break is a valid result, not a request error). |
| `GET /api/lake/v1/health` | Store reachable, total receipts, per-organ counts. |
| `GET /api/lake/v1/sql/summary?organ=` | Fixed, parameterized SQLite-in-memory aggregation over current validated ledger receipts; never accepts raw SQL or writes source data. |
| `GET /sql` | Python-rendered, zero-JavaScript, read-only SQL evidence table and explicit provenance boundary. |
| `GET /api/lake/v1/graph/summary?organ=` | **Opt-in only** read-only source-bound evidence graph: typed snapshot/organ/decision nodes and count edges, with local chain heads and unsigned SHA3 checksum. Default 503 HOLD. |
| `GET /graph` | **Opt-in only** accessible, zero-JavaScript graph evidence table. HTML is not a 3D simulation or issuer verification. Default 503 HOLD. |

### Source-bound evidence graph (source candidate; disabled by default)

`szl_lake_graph.py` maps the **same complete, validated SQL snapshot** into a
bounded, typed read-only graph. It reuses the existing ledger and its SQLite
projection instead of introducing a duplicate authority or graph database.
The graph contains aggregate source/organ/decision nodes and
`AGGREGATED_FROM` count edges, not raw receipt data. It carries the exact
source/selected denominators, local per-organ chain heads and a deterministic
**unsigned** SHA3-256 checksum. Organ-level empirical fractions and Shannon
entropy are descriptive statistics, not correctness probabilities, signed
provenance, causal estimates or effect authorization.

Both new GET routes require the **exact** local
`SZL_LAKE_GRAPH_READONLY=1` opt-in and are otherwise HTTP **503
FEATURE_NOT_ADMITTED**, before any ledger read. This opt-in is **not**
authentication: do not enable public access without a separately verified
Access/tenant policy, privacy review and independently receipted runtime
deployment. The HTML view uses accessible tables and a script-free CSP; a
future Three.js/OpenUSD consumer may use the typed JSON but must preserve the
same evidence and authorization boundaries.

See [the equations, vendor research, schema, test cases, and release gates](docs/EVIDENCE_GRAPH_MATH_V1.md).
No Cloudflare routing, Hugging Face publication, PyPI release, model training,
wallet operation or checkpoint change is performed by this candidate.

### SQL analytics boundary (source candidate)

The standard-library `szl_lake_sql.py` projects a **complete, validated local
receipt snapshot** into a per-request `sqlite3.connect(":memory:")` database.
Its SQL queries are fixed and use bound parameters for the optional `organ`
filter; users cannot submit SQL, filesystem paths, arbitrary URLs, dataset
identities, or signer credentials. Neither the projection nor the Python HTML
view writes NDJSON, mints receipts, calls an upstream provider, or persists an
alternate authority. Only organ/day/allowlisted decision counts appear in the
result: receipt bodies and unclassified decision text do not.

Source readback is bounded at 10,000 total receipts and 128 organs. Corruption,
over-limit data, incomplete results, or a changed chain head/count between the
pre/post checks return HTTP 503 **without partial successes**. An empty ledger
is `EMPTY`, not operational evidence. The chain remains locally hash-verified;
this is *not* independent non-equivocation or DSSE signature verification.

This is a source/CI feature until released and independently checked against
the deployed runtime. It is not a replacement for Neon PostgreSQL, and the
in-memory SQL engine does not make the HTTP server a multi-tenant query service.
If future throughput needs a persistent analytical index, establish migration,
checkpoint binding, replay, and rollback evidence before switching the owner.

The HTTP ingress admits at most 16 in-flight requests per process, with
a 1 MiB maximum streamed request body, a five-second monotonic body-read
deadline, at most 4096 ASGI receive frames (including empty frames), a
maximum 256 receipts per batch, and a maximum nesting depth of 64.
The reader yields cooperatively every 32 nonterminal frames and rechecks
the deadline immediately before worker admission. Oversized bodies or too
many frames receive 413, timed-out bodies 408, malformed framing visible
at the ASGI boundary or JSON 400, and saturated admission 503 with
`Retry-After`. A visible Content-Length plus Transfer-Encoding is rejected;
a sole HTTP/1.1 chunked marker is allowed for already dechunked ASGI body
bytes. Unsupported/duplicate transfer codings are refused. A body with no
framing header is also allowed because ASGI servers may remove it. These are
application limits, not validation of raw HTTP wire framing; the ASGI server
and proxy remain responsible for decoding and rejecting malformed ingress.
All body limits are checked before the ledger is opened or appended.
Synchronous replay, lock acquisition and fsync occur off the ASGI event loop; a disconnected/cancelled caller does not release its admission
slot until the started worker finishes. The original per-receipt, non-atomic
batch behavior and receipt identity deduplication are unchanged. The
body-read deadline is not a timeout on an admitted durable append. A lost
response is not proof of a failed append: reconcile before retrying.

These are source defaults, not a measured throughput claim. The process
cap is not a distributed or tenant quota; public production still requires
authenticated ingress, deployment/proxy body and connection limits, capacity
and failure-injection tests, and independent readback. See the
[ASGI HTTP request-event contract](https://asgi.readthedocs.io/en/latest/specs/www.html),
[Starlette request contract](https://www.starlette.io/requests/),
[thread pool guidance](https://www.starlette.io/threadpool/), and
[Google SRE launch and overload discipline](https://sre.google/sre-book/reliable-product-launches/).

JSON object keys must be unique at every nesting level, including escaped
spellings of the same key. Ambiguous JSON objects, arrays, and NDJSON requests
are rejected with HTTP 400 before any receipt from that request is appended.
Persisted records with duplicate keys fail recovery as `unparseable_line`;
their original bytes are retained for inspection. This rejects ambiguous
representations without changing the ledger format or signature checks.

The ingest accepts the live **DSSE receipt shape** a11oy emits:
`{id, ts, organ, decision, governance:{lambda, gates}, dsse:{payloadType, payload, signatures:[{sig, keyid}]}, energy}`.
Receipts are partitioned on disk by `khipu/<organ>/<YYYY-MM-DD>.ndjson` (the
receipt's UTC date). A receipt dated before the organ's newest partition is
appended to that newest partition, with its `ts` unchanged, so stored order
always equals chain order. If an organ's stored chain fails validation,
ingest and `chain/head` for that organ answer HTTP 503 `ledger_corrupted`
(with the file, line and reason) and nothing is written.

Each refresh fully replays the organ's ledger and must reach this live
instance's previously observed index with the same hash. Equal-size edits to
an earlier record cannot hide behind cached head bytes. Losing a previously
observed tail (`observed_tail_missing`) or replacing its history
(`observed_head_mismatch`) makes the organ read-only until explicit
`reload()`, with the prior index/hash retained in the diagnostic. Replay costs
O(total organ ledger bytes) per refresh/append. Legitimate extensions by
another writer remain accepted under the existing writer lock.

Each successful append records its returned head immediately after fsync,
before releasing either lock. This includes the last successful item of a
batch even if a later item fails; batches remain per-item, not all-or-nothing.
Write/fsync failures do not acknowledge the attempted head, but bytes may
already have reached disk and the next replay must validate them.

This is an in-memory observation, not durable anti-rollback.
Restart and `reload()` forget prior observations;
independent `verify_chain()` can report `ok=true` for a self-consistent
shortened or rewritten chain even while this warmed instance refuses it.
Signature validation, signer trust, and authorization remain outside this
chain check. New v2 envelopes bind the complete submitted receipt through
`receipt_body_hash`; legacy v1 records with explicit IDs retain their original
identity-only scope. Direct reads of a remembered removed organ
preserve its observation/corruption; `health()` still lists only directories
currently on disk. HTTP event-loop lock responsiveness is unchanged.

### Recovery against a trusted prior head

Before accepting a restore, keep its writers stopped and work on a stable
copy. Obtain the prior `(organ, chain_alg, chain_index, chain_head)` from a
trusted record retained independently of that copy. A head fetched from the
restored server is not an independent reference.

- **Validate the copy:** Open the explicit copy root with `ReceiptLedger(root)`.
  Require `verify_chain(organ)["ok"] is True` and a successful validated read
  (`query(organ=organ, limit=0)` returns all envelopes). HTTP 200 from
  `chain/verify` can also mean that verification completed and found a break.
- **Compare at the prior index:** Require the same organ and algorithm. For a
  nonempty prior head, require exactly one envelope at the trusted index and
  compare its `chain_hash` with the trusted `chain_head`. A longer valid
  extension can have a different tip and still contain this prefix. A shorter
  copy, a different hash at that position, an incomplete read, or a missing
  trusted record is not evidence of continuity: hold and preserve the copy.
  An empty checkpoint cannot establish any nonempty historical prefix.
- **Limit the claim:** A match establishes continuity through that index for
  fields committed by the chain; it does not rule out loss after the checkpoint.
  A v2 link commits to the full canonical receipt body. A v1 link with an
  explicit ID does not. Neither result authenticates an issuer. The optional
  read-only graph is a projection, not an authentication mechanism.

A successful file `fsync` and a clean reopen of a temporary store are not
production durability tests. That claim needs separate evidence for the
deployed volume, crash/power-loss behavior, backups, and an independently
checked restore against the required recovery point. A sink acknowledgment
or a matching head alone supplies none of those.

### Running the recovery checks

Use a disposable checkout and virtual environment. The following reproduces
the supported-latest rail; it resolves compatible releases for that interpreter
rather than locking library consumers:

```bash
python -m pip install --upgrade --upgrade-strategy eager ".[serve]" pytest httpx
python -m pip check
python -m pytest -q -rs tests scripts/test_lake_ledger.py scripts/test_lake_receipt_spine.py
```

The [floor rail](.github/workflows/serve-floors.yml) and the
[supported-latest rail](.github/workflows/installed-server-ci.yml) run this
test collection and an isolated, installed-package smoke on Python 3.10 and
3.12. The floor rail fixes each direct `serve` requirement at its declared
minimum and verifies the installed versions; transitive dependencies still
resolve normally. `starlette>=1.3.1` keeps older Starlette versions out of the
HTTP extra ([upstream fixes](https://starlette.dev/release-notes/)); no HTTP
dependency is required for the base ledger.

Without `szl_receipt`, pytest reports why the optional spine module skipped.
To exercise the signing tests, run:

```bash
python -m pip install -r requirements-attest.txt
python -m pytest -q -rs scripts/test_lake_receipt_spine.py
```

The [required-spine lane](.github/workflows/lake-receipt-spine.yml) also imports and prints the
installed library version before running that suite by itself. Tests use
synthetic temporary ledgers; discard the disposable checkout, environment
and pytest temporary directory after the run. No dataset or service is needed.

### `SZL_RECEIPT_SINK` wire contract

Downstream components wire in with one env var + one import:

```bash
export SZL_RECEIPT_SINK=https://<deployed-lake-host>
```

```python
import logging
from szl_lake_client import emit_receipt
result = emit_receipt(my_receipt)  # synchronous, best effort; never raises
if not result["ok"]:
    # The caller owns its refusal/outbox policy. Do not claim receipt delivery.
    logging.warning("Receipt delivery %s: %s", result["delivery_state"], result["reason"])
```

The sink accepts an origin, the `/api/lake/v1` API base documented by A11oy,
or the complete `/api/lake/v1/receipts` URL. The receipt path is added once;
a configured reverse-proxy prefix is retained. Credentials in the URL,
query strings and fragments are refused; redirects are not followed.

`emit_receipt` and `emit_batch` return `ok=True` only for a native JSON
acknowledgment bound to every serialized receipt's identity, canonical SHA3-256
body digest and organ, with valid chain metadata and consistent batch totals.
One-item NDJSON uses the server's single-receipt envelope. Duplicates are
acknowledged only for the same identity/body. HTTP 200, HTML/login pages,
malformed or oversized JSON, and partial/mismatched batches are not success.

`delivery_state` is `NOT_CONFIGURED` when the sink is absent, `NOT_SENT` for
invalid local input, `UNKNOWN` after a failed or ambiguous attempt, and
`SINK_ACKNOWLEDGED` only after the contract passes. A timeout or HTTP rejection
can follow a partial batch write; `UNKNOWN` does not mean zero writes. There
is no automatic retry, background worker, durable queue or redirect following.

For an ambiguous batch, retain the original serialized receipts. Reconcile
them individually against a stable, fully validated copy for each organ, not
the count in a partial response or the latest page of results. For v2, match
the normalized organ, receipt identity and canonical SHA3-256 body digest:

- **Same identity and body:** Present in that copy; do not submit again on
  the strength of a missing acknowledgment.
- **Same identity, different body:** Conflict. Hold for investigation; do not
  overwrite or retry with a changed body.
- **No matching identity:** Absent from this complete snapshot, not proof it
  was never delivered. If the original request may still be running or the
  view is incomplete, keep delivery unknown. Only the caller's authorized
  policy can decide whether to submit a missing item again.

The call is **synchronous**, not non-blocking. The socket-operation timeout
defaults to `1.5s` (override with `$SZL_RECEIPT_TIMEOUT` or the argument); it is
not a total wall-clock deadline. Responses are bounded to 1 MiB. Invalid,
non-positive or non-finite timeout configuration fails before transport and
cannot prevent importing the module.

`signature_verified` and `durability_verified` remain `False`: a bound server
acknowledgment is not independent signature, chain-history or disk verification.
This client is best-effort delivery, not execution admission. Callers requiring
receipt-on-write must enforce their own admitted refusal/outbox policy; ignoring
the result does not establish receipt coverage. No sink, credential or caller
configuration is installed by importing this module.

### Hash-chain semantics

Per organ, each stored envelope links `prev_hash → chain_hash` (the **Khipu**
chain, formulas **F4 / F22**):

```
chain_hash = SHA3-256( canonical_json({
    "prev_hash":   <prev chain_hash, or null at genesis>,
    "receipt_id":  <receipt id/hash, or content hash if id-less>,
    "receipt_body_hash": <SHA3-256 over the complete submitted receipt>,
    "organ":       <organ>,
    "ts":          <receipt timestamp>,
    "chain_index": <1-based position in this organ's chain>,
}) )
```

Writers emit `szl.lake.receipt/v2`. Readers also accept existing
`szl.lake.receipt/v1` records and can extend a v1 chain with v2 records. The v2
body hash is returned by append and preserved by query, giving callers an exact
append/readback comparison value independent of the receipt's own ID. A replay
refuses a changed body, and a duplicate ID with a different body raises a typed
`ReceiptIdentityConflict` before any write.

`chain_index` is strictly monotonic per organ; `GET /chain/head` returns the
latest `chain_hash` so any component can fetch and compare it for tamper-evident
cross-verification. The Khipu chain is **Conjecture 2 (advisory BFT) — NOT a
proven theorem.**

**Honest labels.** Energy is stored as `{"label": "MEASURED", "joules": …}`
only when a real measurement is supplied; when NVML/joules are absent it is
`{"label": "UNAVAILABLE"}` — joules are never fabricated.

---

## Cross-references

- **Formal proofs**: [lutar-lean](https://github.com/szl-holdings/lutar-lean) — Lean 4 kernel at commit [`c7c0ba17`](https://github.com/szl-holdings/lutar-lean/commit/c7c0ba17)
- **DOI (Thesis v18.0)**: [10.5281/zenodo.20434276](https://doi.org/10.5281/zenodo.20434276)
- **Ouroboros Thesis concept DOI**: [10.5281/zenodo.19944926](https://doi.org/10.5281/zenodo.19944926)
- **Docs**: [docs.szlholdings.com/lake](https://szl-holdings.github.io/docs-site/lake)
- **HF org**: [huggingface.co/SZLHOLDINGS](https://huggingface.co/SZLHOLDINGS)

---

## Index

See [`lake_index.json`](lake_index.json) for the current pointer manifest (HF SHA, sync timestamp, directory list, doctrine constants).

**Sync workflows (two directions, non-overlapping scopes):**

| Workflow | Direction | Scope |
|---|---|---|
| [`sync-from-hf.yml`](.github/workflows/sync-from-hf.yml) | HF → GH | Refreshes the small attestation/doctrine/key manifests + records the current HF SHA in `lake_index.json` (every 6h). Reads the public dataset anonymously; holds no Hugging Face credential. |
| [`hf-sync.yml`](.github/workflows/hf-sync.yml) | GH → HF | On push to `main` touching `data/**` or `huggingface/README.md`, publishes the source-controlled dataset card and mirrors the receipt/data payload (`data/**`) verbatim to the HF dataset so external verifiers never lag behind GitHub. Receipt contents and their SHA3-256 Khipu chains are never modified. The writing job holds the lock `hf-write/dataset/SZLHOLDINGS/szl-lake` and uses repo secret `HF_ORG_TOKEN` (falling back to `HF_TOKEN`) with write access. |

---

## License

Data: [CC-BY-4.0](LICENSE) · Code/tooling: Apache-2.0

<sub>Doctrine v11 LOCKED · 749 / 14 / 163 · Λ = Conjecture 1 (open, not a theorem) · SLSA L1 honest · L2 verified-provenance on roadmap · no FedRAMP / Iron Bank / CMMC claimed</sub>
