"""Malformed persisted JSON schema values must not escape recovery as TypeError."""
import json
from pathlib import Path
import tempfile
import unittest

from szl_lake_store import LedgerCorruptionError, ReceiptLedger


class SchemaTypeRecoveryTests(unittest.TestCase):
    def seeded_corruption(self, root, schema):
        ledger = ReceiptLedger(str(root))
        receipt = {"id": "first", "organ": "audit",
                   "ts": "2026-09-30T00:00:00Z", "decision": "ADMIT"}
        ledger.append(receipt)
        ledger.append(dict(receipt, id="second"))
        path = root / "audit" / "2026-09-30.ndjson"
        clean = path.read_bytes()
        lines = clean.splitlines(keepends=True)
        record = json.loads(lines[1])
        record["schema"] = schema
        lines[1] = (json.dumps(record, sort_keys=True, separators=(",", ":"))
                    + "\n").encode("utf-8")
        malformed = b"".join(lines)
        path.write_bytes(malformed)
        return path, clean, malformed, dict(receipt, id="third")

    def test_unhashable_schema_health_and_append_fail_closed(self):
        for schema in ([], {}):
            with self.subTest(schema=schema), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "ledger"
                path, clean, malformed, receipt = self.seeded_corruption(root, schema)
                ledger = ReceiptLedger(str(root))
                with self.assertRaises(LedgerCorruptionError) as caught:
                    ledger.append(receipt)
                self.assertEqual(caught.exception.reason, "malformed_envelope")
                self.assertEqual(caught.exception.line, 2)
                self.assertEqual(caught.exception.position, 2)
                health = ledger.health()
                self.assertIs(health["ok"], False)
                self.assertEqual(health["corrupted_organs"], ["audit"])
                self.assertEqual(health["organs"]["audit"]["count"], 1)
                self.assertEqual(health["organs"]["audit"]["corruption"]["reason"],
                                 "malformed_envelope")
                with self.assertRaises(LedgerCorruptionError):
                    ledger.chain_head("audit")
                self.assertEqual(path.read_bytes(), malformed)
                # External restoration still requires explicit operator reload.
                path.write_bytes(clean)
                with self.assertRaises(LedgerCorruptionError):
                    ledger.append(receipt)
                self.assertEqual(path.read_bytes(), clean)
                ledger.reload()
                self.assertEqual(ledger.append(receipt)["chain_index"], 3)
                self.assertIs(ledger.verify_chain("audit")["ok"], True)

    def test_unhashable_schema_verify_reports_malformed_envelope(self):
        for schema in ([], {}):
            with self.subTest(schema=schema), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "ledger"
                path, _, malformed, _ = self.seeded_corruption(root, schema)
                report = ReceiptLedger(str(root)).verify_chain("audit")
                self.assertIs(report["ok"], False)
                self.assertTrue(any(
                    entry["position"] == 2 and entry["kind"] == "malformed_envelope"
                    for entry in report["broken"]
                ))
                self.assertEqual(path.read_bytes(), malformed)


if __name__ == "__main__":
    unittest.main()
