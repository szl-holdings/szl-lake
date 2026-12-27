"""Synthetic ASGI regressions for bounded receipt admission; no live data."""
from __future__ import annotations

import asyncio
from collections import deque
import time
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

    async def post(self, chunks, headers=(), delay=0, disconnect=False, http_version='1.1', on_receive=None):
        messages = []
        queue = deque(chunks)
        reads = 0

        async def receive():
            nonlocal reads
            reads += 1
            if on_receive is not None:
                on_receive(reads)
            if delay:
                await asyncio.sleep(delay)
            if not queue:
                return {"type": "http.disconnect"}
            data = queue.popleft()
            return {"type": "http.request", "body": data,
                    "more_body": bool(queue) or disconnect}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": http_version, "method": "POST", "scheme": "http",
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

    async def test_immediately_ready_empty_frame_flood_does_not_bypass_deadline(self):
        body = b'{"organ":"audit","id":"flood"}'
        with patch.multiple(server, create=True, INGEST_BODY_TIMEOUT_SECONDS=0.001,
                            MAX_INGEST_FRAMES=200001):
            status, result, reads = await self.post([b""] * 100000 + [body])
        self.assertEqual((status, result.get("error")), (408, "receipt_body_timeout"))
        self.assertLess(reads, 100001)
        self.clean()

    async def test_frame_cap_includes_empty_frames_and_exact_cap_allowed(self):
        body = b'{"organ":"audit","id":"frame-limit"}'
        with patch.object(server, "MAX_INGEST_FRAMES", 4, create=True):
            status, result, reads = await self.post([b""] * 4 + [body])
            self.assertEqual((status, result.get("error"), reads),
                             (413, "receipt_body_too_many_frames", 4))
            self.clean()
            status, _, reads = await self.post([b"", body[:8], b"", body[8:]])
            self.assertEqual((status, reads), (200, 4))
            self.assertEqual(len(self.ledger.query()), 1)

    async def test_visible_transfer_framing_conflict_and_unsupported_values(self):
        body = b'{"organ":"audit","id":"framing"}'
        bad = [
            ([(b"content-length", str(len(body)).encode()), (b"transfer-encoding", b"chunked")], "1.1"),
            ([(b"Content-Length", str(len(body)).encode()), (b"Transfer-Encoding", b"chunked")], "1.1"),
            ([(b"transfer-encoding", b"chunked"), (b"transfer-encoding", b"chunked")], "1.1"),
            ([(b"transfer-encoding", b"gzip, chunked")], "1.1"),
            ([(b"transfer-encoding", b"gzip")], "1.1"),
            ([(b"transfer-encoding", b"chunked")], "2"),
        ]
        for headers, version in bad:
            with self.subTest(headers=headers, version=version):
                status, _, reads = await self.post([body], headers, http_version=version)
                self.assertEqual((status, reads), (400, 0))
                self.clean()

    async def test_immediate_frames_cooperatively_yield_to_other_task(self):
        body = b'{"organ":"audit","id":"fair"}'
        entered = asyncio.Event()
        serviced = asyncio.Event()
        async def watcher():
            await entered.wait()
            serviced.set()
        task = asyncio.create_task(watcher())
        def on_receive(count):
            if count == 1:
                entered.set()
            if count == server.INGEST_YIELD_EVERY_FRAMES + 1:
                self.assertTrue(serviced.is_set())
        try:
            with patch.object(server, "INGEST_BODY_TIMEOUT_SECONDS", 1):
                status, _, reads = await self.post(
                    [b""] * (server.INGEST_YIELD_EVERY_FRAMES * 2) + [body],
                    on_receive=on_receive)
            self.assertEqual(status, 200)
            self.assertEqual(reads, server.INGEST_YIELD_EVERY_FRAMES * 2 + 1)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_invalid_asgi_event_refused_without_append(self):
        # Invalid ASGI events are outside the protocol contract. Exercise
        # our defensive reader directly: framework telemetry middleware may
        # access message["type"] before the endpoint ever receives an event.
        # Conforming ASGI traffic remains covered through the full app above.
        for event in (None, {"type": "unexpected.event"},
                      {"type": "http.request", "body": "not bytes"},
                      {"type": "http.request", "body": b"{}", "more_body": 1}):
            reads = 0

            async def receive():
                nonlocal reads
                reads += 1
                return event

            request = server.Request(
                {"type": "http", "http_version": "1.1", "headers": []},
                receive=receive)
            with self.subTest(event=event), self.assertRaises(server._IngressRejected) as rejected:
                await server._read_ingest_body(
                    request, asyncio.get_running_loop().time() + 1)
            self.assertEqual((rejected.exception.status, rejected.exception.code, reads),
                             (400, "invalid_body_event", 1))
            self.clean()

    async def test_legitimate_dechunked_asgi_and_http2_body(self):
        body = b'{"organ":"audit","id":"dechunked"}'
        status, _, reads = await self.post([body[:12], b"", body[12:]],
                                         [(b"transfer-encoding", b"ChUnKeD")])
        self.assertEqual((status, reads), (200, 3))
        status, _, _ = await self.post([body], [], http_version="2")
        self.assertEqual(status, 200)
        self.assertEqual(len(self.ledger.query()), 1)

    async def test_expired_after_body_read_is_rejected_before_worker_admission(self):
        body = b'{"organ":"audit","id":"late-read"}'
        async def late(*_args):
            # Synthetic non-yielding return after the body budget.
            time.sleep(0.02)
            return body
        with patch.object(server, "_read_ingest_body", side_effect=late), \
             patch.object(server, "INGEST_BODY_TIMEOUT_SECONDS", 0.001), \
             patch.object(server, "_ingest", side_effect=AssertionError("worker entered")) as ingest:
            status, result, _ = await self.post([body])
        self.assertEqual((status, result.get("error")), (408, "receipt_body_timeout"))
        ingest.assert_not_called()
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
