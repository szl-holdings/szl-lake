"""Receipted-retrieval benchmark harness (propose-only, OPS22-EXEC). No scores claimed."""
import hashlib, json, sqlite3, time

def h(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

class GovernedMemory:
    """SQL over an immutable event log (szl-lake doctrine)."""
    def __init__(self, db_path=":memory:"):
        self.db = sqlite3.connect(db_path)
        self.db.execute("CREATE TABLE IF NOT EXISTS events (event_sha256 TEXT PRIMARY KEY, session_id TEXT, ts REAL, kind TEXT, payload TEXT)")
    def ingest(self, session_id, kind, payload):
        ts = time.time()
        e = {"session_id": session_id, "ts": ts, "kind": kind, "payload": payload}
        sha = h(json.dumps(e, sort_keys=True))
        self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)", (sha, session_id, ts, kind, json.dumps(payload, sort_keys=True)))
        return sha
    def retrieve(self, query_terms, limit=10):
        rows = self.db.execute("SELECT event_sha256, payload FROM events ORDER BY ts DESC").fetchall()
        hits = [r for r in rows if any(t.lower() in r[1].lower() for t in query_terms)]
        return hits[:limit]

def mint_retrieval_receipt(query, answer, source_shas):
    receipt = {
        "query_sha256": h(query),
        "answer": answer,
        "source_event_sha256s": source_shas,
        "ts": time.time(),
    }
    receipt["receipt_sha256"] = h(json.dumps({k: receipt[k] for k in ("query_sha256", "answer", "source_event_sha256s")}, sort_keys=True))
    return receipt

def verify_retrieval_receipt(receipt, query):
    if receipt["query_sha256"] != h(query):
        return False, "query hash mismatch"
    if not receipt.get("source_event_sha256s") and not str(receipt["answer"]).startswith("ABSTAIN:"):
        return False, "no sources bound and not an abstention"
    body = {k: receipt[k] for k in ("query_sha256", "answer", "source_event_sha256s")}
    if h(json.dumps(body, sort_keys=True)) != receipt["receipt_sha256"]:
        return False, "receipt hash mismatch"
    return True, ""

def run_probe(memory, query, query_terms):
    hits = memory.retrieve(query_terms)
    answer = hits[0][1] if hits else "ABSTAIN: no supporting event in the governed log"
    receipt = mint_retrieval_receipt(query, answer, [hh[0] for hh in hits])
    ok, why = verify_retrieval_receipt(receipt, query)
    return {"answer": answer, "receipt": receipt, "receipt_ok": ok, "receipt_fail_reason": why}
