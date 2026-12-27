"""Synthetic ASGI regressions for bounded receipt admission; no live data."""
from __future__ import annotations

import asyncio
import json
import importlib.util
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from szl_lake_store import ReceiptLedger

# Base package CI intentionally omits serve extras. The installed-server
# matrix installs them and must execute these tests rather than skip them.
if importlib.util.find_spec("fastapi") and importlib.util.find_spec("starlette"):
    import szl_lake_server as server
else:
    server = None

PATH = "/api/lake/v1/receipts"


@unittest.skipIf(server is None, "optional serve extra is not installed")
class IngestLimits(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ledger"
        self.ledger = ReceiptLedger(str(self.root))
        self.previous = getattr(server.app.state, "ledger", None)
        server.app.state.ledger = self.ledger
        self.addCleanup(self.restore_ledger)
        limits = patch.multiple(
            server, create=True, MAX_INGEST_BYTES=128, MAX_INGEST_RECEIPTS=2,
            INGEST_BODY_TIMEOUT_SECONDS=0.03,
            _INGEST_SLOTS=threading.BoundedSemaphore(1),
        )
        limits.start()
        self.addCleanup(limits.stop)

    def restore_ledger(self):
        if self.previous is None:
            del server.app.state.ledger
        else:
            server.app.state.ledger = self.previous

    async def post(self, chunks, headers=(), delay=0, disconnect=False):
        messages = []
        queue = list(chunks)
        reads = 0

        async def receive():
            nonlocal reads
            reads += 1
            if delay:
                await asyncio.sleep(delay)
            if not queue:
                return {"type": "http.disconnect"}
            data = queue.pop(0)
            return {"type": "http.request", "body": data,
                    "more_body": bool(queue) or disconnect}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1", "method": "POST", "scheme": "http",
            "path": PATH, "raw_path": PATH.encode(), "root_path": "",
            "query_string": b"", "headers": list(headers),
            "client": ("127.0.0.1", 10000), "server": ("test", 80),
        }
        await server.app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, json.loads(body), reads

    def clean(self):
        self.assertEqual(self.ledger.query(), [])
        self.assertEqual(list(self.root.rglob("*.ndjson")), [])

    async def test_declared_oversize_rejected_without_read_or_ledger(self):
        with patch.object(server, "_ledger", side_effect=AssertionError("ledger accessed")):
            status, _, reads = await self.post([b'{}'], [(b"content-length", b"129")])
        self.assertEqual((status, reads), (413, 0))
        self.clean()

    async def test_cumulative_size_and_exact_boundary(self):
        body = b'{"organ":"audit","id":"one"}'
        status, _, _ = await self.post([body + b" " * (129 - len(body))])
        self.assertEqual(status, 413)
        self.clean()
        padded = body + b" " * (128 - len(body))
        status, _, _ = await self.post([padded[:64], padded[64:]])
        self.assertEqual(status, 200)
        self.assertEqual(len(self.ledger.query()), 1)

    async def test_split_chunk_overflow_without_declared_length(self):
        status, _, _ = await self.post([b" " * 64, b" " * 64, b"x"])
        self.assertEqual(status, 413)
        self.clean()

    async def test_timeout_and_disconnect_are_no_write(self):
        status, _, _ = await self.post([b'{"organ":"audit"}'], delay=0.10)
        self.assertEqual(status, 408)
        self.clean()
        status, _, _ = await self.post([b'{"organ":"audit"}'], disconnect=True)
        self.assertEqual(status, 400)
        self.clean()

    async def test_wrong_and_ambiguous_length_rejected(self):
        header_sets = [
            [(b"content-length", b"3")],
            [(b"content-length", b"2"), (b"content-length", b"2")],
            [(b"content-length", b"-2")],
        ]
        for headers in header_sets:
            with self.subTest(headers=headers):
                status, _, _ = await self.post([b"{}"], headers)
                self.assertEqual(status, 400)
                self.clean()

    async def test_overlimit_batch_rejected_before_any_append(self):
        for body, ct in [
            (b'[{"organ":"audit","id":"one"},{"organ":"audit","id":"two"},{"organ":"audit","id":"three"}]', b"application/json"),
            (b'{"organ":"audit","id":"one"}\n{"organ":"audit","id":"two"}\n{"organ":"audit","id":"three"}', b"application/x-ndjson"),
        ]:
            with self.subTest(ct=ct):
                status, _, _ = await self.post([body], [(b"content-type", ct)])
                self.assertEqual(status, 413)
                self.clean()

    async def test_empty_array_and_deep_input_rejected(self):
        status, _, _ = await self.post([b"[]"])
        self.assertEqual(status, 400)
        self.clean()
        with patch.object(server, "MAX_INGEST_BYTES", 10000):
            status, _, _ = await self.post([b'{"nested":' + b"[" * 1500 + b"0" + b"]" * 1500 + b"}"])
        self.assertEqual(status, 400)
        self.clean()

    async def test_nesting_cap_rejects_later_batch_before_first_append(self):
        with patch.object(server, "MAX_INGEST_NESTING", 4):
            body = b'[{"organ":"audit","id":"one"},{"organ":"audit","nest":[[[[0]]]]}]'
            status, _, _ = await self.post([body])
            self.assertEqual(status, 400)
            self.clean()
            status, _, _ = await self.post([b'{"organ":"audit","nest":[[0]]}'])
            self.assertEqual(status, 200)

    async def test_busy_rejected_without_read_then_recovers(self):
        self.assertTrue(server._INGEST_SLOTS.acquire(blocking=False))
        try:
            status, _, reads = await self.post([b'{"organ":"audit"}'])
            self.assertEqual((status, reads), (503, 0))
            self.clean()
        finally:
            server._INGEST_SLOTS.release()
        status, _, _ = await self.post([b'{"organ":"audit"}'])
        self.assertEqual(status, 200)

    async def test_cancelled_caller_cannot_release_running_worker_slot(self):
        started, release = threading.Event(), threading.Event()
        original = self.ledger.append
        body = b'{"organ":"audit","id":"cancelled"}'

        def slow_append(receipt):
            started.set()
            if not release.wait(2):
                raise RuntimeError("synthetic barrier expired")
            return original(receipt)

        with patch.object(self.ledger, "append", side_effect=slow_append):
            task = asyncio.create_task(self.post([body]))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 1))
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                busy, _, reads = await self.post([body])
                self.assertEqual((busy, reads), (503, 0))
            finally:
                release.set()
            deadline = asyncio.get_running_loop().time() + 2
            while not server._INGEST_SLOTS.acquire(blocking=False):
                self.assertLess(asyncio.get_running_loop().time(), deadline)
                await asyncio.sleep(0.01)
            server._INGEST_SLOTS.release()
        status, receipt, _ = await self.post([body])
        self.assertEqual(status, 200)
        self.assertTrue(receipt["duplicate"])
        self.assertEqual(len(self.ledger.query()), 1)

    async def test_durable_append_runs_off_event_loop_and_idempotency_preserved(self):
        loop_thread = threading.get_ident()
        called = []
        original = self.ledger.append

        def record(receipt):
            called.append(threading.get_ident())
            return original(receipt)

        body = b'{"organ":"audit","id":"one"}'
        with patch.object(self.ledger, "append", side_effect=record):
            first = await self.post([body])
            second = await self.post([body])
        self.assertEqual(first[0], 200)
        self.assertTrue(first[1]["accepted"])
        self.assertEqual(second[0], 200)
        self.assertTrue(second[1]["duplicate"])
        self.assertEqual(len(called), 2)
        self.assertTrue(all(thread != loop_thread for thread in called))
        self.assertTrue(self.ledger.verify_chain("audit")["ok"])


if __name__ == "__main__":
    unittest.main()
