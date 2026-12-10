"""Self-test: receipted retrieval round-trip incl. abstention case (propose-only)."""
import json
from harness import GovernedMemory, run_probe, verify_retrieval_receipt

mem = GovernedMemory()
mem.ingest("s1", "fact", "The estate hash standard is sha256.")
mem.ingest("s2", "fact", "The khipu braid chains daily knots.")
r1 = run_probe(mem, "What is the estate hash standard?", ["hash standard"])
r2 = run_probe(mem, "Who won the 1998 World Cup?", ["1998 world cup"])
results = {
    "probe1_supported": r1["receipt_ok"] and r1["answer"] != "ABSTAIN: no supporting event in the governed log",
    "probe2_abstains": r2["answer"].startswith("ABSTAIN") and r2["receipt_ok"],
    "all_ok": r1["receipt_ok"] and r2["receipt_ok"],
}
print(json.dumps(results))
