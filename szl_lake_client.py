"""Best-effort, synchronous client for the Unified Receipt Ledger.
Doctrine v11 LOCKED 749/14/163 | kernel c7c0ba17 | Λ = Conjecture 1 (OPEN)

Set SZL_RECEIPT_SINK to the existing ledger origin. A success means that the
sink acknowledged the exact serialized receipts; it does not independently
verify signatures, chain history, disk durability, or production readiness.
The acknowledgment must have one explicit bounded Content-Length and no
Transfer-Encoding, with internally consistent per-organ chain positions.
Chunked and close-delimited ACKs are unsupported, even if JSON is valid.
They leave delivery UNKNOWN. These checks are not a chain replay.
Transport admission is bounded per process, with a monotonic caller deadline.
An in-flight worker retains its slot after timeout until it actually exits;
DNS/kernel calls are not portably force-cancellable. No queue or automatic
retry is created. Callers must inspect the returned
status: missing configuration is NOT_CONFIGURED, invalid local input is
NOT_SENT, and a failed/ambiguous HTTP attempt leaves delivery UNKNOWN. A timeout
or failed batch can follow a partial write, so never report those as zero writes.

The client is standalone standard-library Python. Apache-2.0.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

RECEIPTS_PATH = "/api/lake/v1/receipts"
DEFAULT_TIMEOUT = 1.5
MAX_ACK_BYTES = 1024 * 1024
MAX_IN_FLIGHT = 8
_IN_FLIGHT = threading.BoundedSemaphore(MAX_IN_FLIGHT)
_HEX64 = re.compile(r"[0-9a-f]{64}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect is not authority to send a receipt to another destination.
        return None


class _Deadline:
    """One caller deadline; own only this request's transport socket.

    DNS/TLS and kernel calls cannot be force-cancelled portably. A timed-out
    worker retains its admission slot until it actually exits. Never enqueue
    another attempt, and never claim an ambiguous POST was not persisted.
    """
    def __init__(self, limit):
        self.end = time.monotonic() + limit
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.sock = None

    def remaining(self):
        left = self.end - time.monotonic()
        if self.cancelled.is_set() or left <= 0:
            raise TimeoutError("overall receipt deadline")
        return left

    def bind(self, sock):
        with self.lock:
            self.sock = sock
            cancelled = self.cancelled.is_set()
        if cancelled:
            self._shutdown(sock)
            raise TimeoutError("overall receipt deadline")
        return self.remaining()

    @staticmethod
    def _shutdown(sock):
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            sock = self.sock
        self._shutdown(sock)


class _DeadlineConnection:
    """Bind the actual socket and recheck budget before sending HTTP bytes."""
    def __init__(self, host, *args, deadline, **kwargs):
        self.deadline = deadline
        super().__init__(host, *args, **kwargs)

    def connect(self):
        self.timeout = self.deadline.remaining()
        super().connect()
        self.sock.settimeout(self.deadline.bind(self.sock))

    def send(self, data):
        self.deadline.remaining()
        if self.sock is None and self.auto_open:
            self.connect()
        # A resolver can outlive the caller. Recheck after connect and before
        # the request body or headers reach the transport.
        if self.sock is not None:
            self.sock.settimeout(self.deadline.bind(self.sock))
        self.deadline.remaining()
        return super().send(data)


class _DeadlineHTTP(_DeadlineConnection, http.client.HTTPConnection):
    pass


class _DeadlineHTTPS(_DeadlineConnection, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline):
        super().__init__()
        self.deadline = deadline

    def http_open(self, req):
        return self.do_open(
            lambda host, **kw: _DeadlineHTTP(host, deadline=self.deadline, **kw), req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline):
        super().__init__()
        self.deadline = deadline

    def https_open(self, req):
        return self.do_open(
            lambda host, **kw: _DeadlineHTTPS(host, deadline=self.deadline, **kw),
            req, context=self._context)


def _bounded_transport(req, receipts, limit):
    # No queue: admission failure provably starts no request. A timed-out
    # outstanding operation remains charged until the actual worker exits.
    if not _IN_FLIGHT.acquire(blocking=False):
        return _failure("receipt transport capacity exhausted", "NOT_SENT")
    deadline = _Deadline(limit)
    ready = threading.Event()
    outcome = []

    def worker():
        try:
            result = _exchange(req, receipts, deadline)
        except Exception as exc:
            result = _failure(f"unexpected: {type(exc).__name__}", "UNKNOWN")
        finally:
            _IN_FLIGHT.release()
        outcome.append((time.monotonic(), result))
        ready.set()

    thread = threading.Thread(target=worker, name="szl-lake-http", daemon=True)
    try:
        thread.start()
    except (RuntimeError, OSError):
        _IN_FLIGHT.release()
        return _failure("receipt transport unavailable", "NOT_SENT")
    try:
        remaining = deadline.remaining()
        if ready.wait(remaining) and outcome and outcome[0][0] <= deadline.end:
            return outcome[0][1]
    except TimeoutError:
        pass
    finally:
        if not ready.is_set():
            deadline.cancel()
    return _failure("overall receipt deadline exceeded", "UNKNOWN")



def _endpoint(base_url: str) -> str:
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("receipt sink must not contain credentials, query or fragment")
    path = parsed.path.rstrip("/")
    if path.endswith(RECEIPTS_PATH):
        endpoint_path = path
    elif path.endswith("/api/lake/v1"):
        endpoint_path = path + "/receipts"
    else:
        endpoint_path = path + RECEIPTS_PATH
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, endpoint_path, "", ""))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON value")
    return value


def _reject_constant(_text):
    raise ValueError("non-finite JSON value")


def _strict_json(raw):
    return json.loads(raw, object_pairs_hook=_unique_object,
                      parse_constant=_reject_constant, parse_float=_finite_float)


def _body_hash(receipt):
    # Same canonical wire-object digest as ReceiptLedger, without importing a
    # store or opening a local ledger in a standalone client.
    canonical = json.dumps(receipt, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha3_256(canonical).hexdigest()


def _acknowledges(row, receipt):
    if (not isinstance(row, dict) or "error" in row
            or ("ok" in row and row["ok"] is not True)):
        return False
    accepted, duplicate = row.get("accepted"), row.get("duplicate")
    if type(accepted) is not bool or type(duplicate) is not bool or accepted == duplicate:
        return False
    if "state" in row and row["state"] != ("LOCAL_ACKNOWLEDGED" if accepted else "LOCAL_DUPLICATE"):
        return False
    if "write_attempted" in row:
        attempted = row["write_attempted"]
        if type(attempted) is not bool or (accepted and not attempted):
            return False
    body_hash = _body_hash(receipt)
    identity = next((receipt[key] for key in ("id", "hash", "receipt_id")
                     if isinstance(receipt.get(key), str) and receipt[key]), body_hash)
    organ = receipt.get("organ", "unknown")
    if not isinstance(organ, str) or row.get("organ") != organ.strip().lower():
        return False
    if row.get("receipt_id") != identity or row.get("receipt_body_hash") != body_hash:
        return False
    for key in ("chain_index", "ledger_offset"):
        if type(row.get(key)) is not int or row[key] < 1:
            return False
    # The native store counts one committed record per chain index; even a
    # duplicate reports the current organ head/count, not a new append.
    if row["chain_index"] != row["ledger_offset"]:
        return False
    head = row.get("chain_head")
    return (isinstance(head, str) and _HEX64.fullmatch(head) is not None
            and head != "0" * 64)


def _valid_ack(payload, receipts):
    if (not isinstance(payload, dict) or "error" in payload
            or ("ok" in payload and payload["ok"] is not True)):
        return False
    # The native server returns the single-receipt envelope even for one NDJSON row.
    if len(receipts) == 1 and "results" not in payload:
        return _acknowledges(payload, receipts[0])
    # A native batch reports aggregate counts and per-row outcomes. A
    # single-record status on the envelope cannot override those rows.
    if any(key in payload for key in ("state", "duplicate", "write_attempted")):
        return False
    for key in ("accepted", "duplicates", "total"):
        if type(payload.get(key)) is not int or payload[key] < 0:
            return False
    rows = payload.get("results")
    if (payload["total"] != len(receipts) or not isinstance(rows, list)
            or len(rows) != len(receipts)
            or payload["accepted"] + payload["duplicates"] != len(receipts)):
        return False
    if not all(_acknowledges(row, rec) for row, rec in zip(rows, receipts)):
        return False
    # Independent writers can advance a given organ between batch elements,
    # so increments may exceed one. Regression, a different head at the same
    # index, or accepting the same identity twice cannot describe this store.
    positions = {}
    identities = {}
    for row in rows:
        organ = row["organ"]
        index, head = row["chain_index"], row["chain_head"]
        if organ in positions:
            previous_index, previous_head = positions[organ]
            if index < previous_index:
                return False
            if index == previous_index and (row["accepted"] or head != previous_head):
                return False
            if index > previous_index and head == previous_head:
                return False
        positions[organ] = (index, head)
        seen = identities.setdefault(organ, {})
        identity = row["receipt_id"]
        if identity in seen and (row["accepted"] or seen[identity] != row["receipt_body_hash"]):
            return False
        seen[identity] = row["receipt_body_hash"]
        # Even pre-existing duplicates consume a slot in this organ's ledger.
        # Check every prefix before a later append can hide an impossible count.
        if len(seen) > index:
            return False
    return (payload["accepted"] == sum(row["accepted"] for row in rows)
            and payload["duplicates"] == sum(row["duplicate"] for row in rows))


def _header_values(headers, name):
    if hasattr(headers, "get_all"):
        return headers.get_all(name) or []
    value = headers.get(name)
    return [] if value is None else [value]


def _ack_length(headers):
    """Admit only one bounded explicit Content-Length.

    urllib/http.client can accept incomplete chunk terminators, trailer
    framing and invalid chunk delimiters. Do not interpret its decoded
    chunk body or a close-delimited body as a qualified ACK. Preserve the
    normal TLS/proxy transport; unsupported responses remain UNKNOWN.
    """
    lengths = _header_values(headers, "Content-Length")
    transfers = _header_values(headers, "Transfer-Encoding")
    if getattr(headers, "defects", ()):
        raise ValueError("malformed receipt acknowledgment headers")
    if transfers:
        raise ValueError("unsupported receipt acknowledgment transfer encoding")
    if len(lengths) != 1:
        raise ValueError("receipt acknowledgment requires one Content-Length")
    raw = lengths[0].strip(" \t")
    if not raw.isascii() or not raw.isdigit():
        raise ValueError("invalid receipt acknowledgment length")
    # Also bound the original token before conversion; do not strip an
    # arbitrarily long zero prefix that the standard parser may reject.
    if len(raw) > len(str(MAX_ACK_BYTES)):
        raise ValueError("receipt acknowledgment exceeds byte bound")
    length = int(raw)
    if length > MAX_ACK_BYTES:
        raise ValueError("receipt acknowledgment exceeds byte bound")
    return length


def _failure(reason, state, status=None):
    result = {"ok": False, "reason": reason, "delivery_state": state}
    if status is not None:
        result["status"] = status
    return result


def _emit(value, *, batch, base_url, timeout):
    try:
        base = base_url or os.environ.get("SZL_RECEIPT_SINK")
        if not base:
            return _failure("SZL_RECEIPT_SINK unset", "NOT_CONFIGURED")
        try:
            if batch:
                if not isinstance(value, list):
                    raise ValueError("batch must be a list of receipt objects")
                body = "\n".join(json.dumps(row, allow_nan=False) for row in value).encode("utf-8")
                receipts = [_strict_json(line) for line in body.splitlines()]
            else:
                body = json.dumps(value, allow_nan=False).encode("utf-8")
                receipts = [_strict_json(body)]
        except (TypeError, ValueError, RecursionError) as exc:
            return _failure(f"receipt not JSON-serializable: {exc}", "NOT_SENT")
        req = urllib.request.Request(_endpoint(base), data=body, method="POST",
                                     headers={"Content-Type": "application/x-ndjson" if batch else "application/json",
                                              "Accept": "application/json", "User-Agent": "szl-lake-client/1.1"})
        if req.type not in ("http", "https"):
            return _failure("receipt sink must use HTTP or HTTPS", "NOT_SENT")
        if not receipts or not all(isinstance(row, dict) for row in receipts):
            return _failure("receipt body must contain one or more JSON objects", "NOT_SENT")
        limit = os.environ.get("SZL_RECEIPT_TIMEOUT", str(DEFAULT_TIMEOUT)) if timeout is None else timeout
        if isinstance(limit, bool):
            return _failure("receipt timeout must be finite and positive", "NOT_SENT")
        limit = float(limit)
        if not math.isfinite(limit) or limit <= 0 or limit > threading.TIMEOUT_MAX:
            return _failure("receipt timeout must be finite and positive", "NOT_SENT")
        # Compute all expectations before transport; mutable caller data cannot
        # change the identity being acknowledged after the bytes were sent.
        for receipt in receipts:
            _body_hash(receipt)
    except Exception as exc:  # Local failures never escape to the caller.
        return _failure(f"unexpected: {exc}", "NOT_SENT")

    return _bounded_transport(req, receipts, limit)


def _exchange(req, receipts, deadline):
    try:
        opener = urllib.request.build_opener(_NoRedirect(), _HTTPHandler(deadline), _HTTPSHandler(deadline))
        with opener.open(req, timeout=deadline.remaining()) as response:
            status = response.status
            if status != 200:
                return _failure("unexpected receipt acknowledgment status", "UNKNOWN", status)
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                return _failure("receipt acknowledgment is not JSON", "UNKNOWN", status)
            try:
                declared = _ack_length(response.headers)
            except ValueError as exc:
                return _failure(str(exc), "UNKNOWN", status)
            # The stdlib parser must agree with the admitted framing.
            if (getattr(response, "chunked", False) or
                    getattr(response, "length", declared) != declared):
                return _failure("inconsistent receipt acknowledgment framing", "UNKNOWN", status)
            raw = response.read(declared)
            deadline.remaining()
            if len(raw) > MAX_ACK_BYTES:
                return _failure("receipt acknowledgment exceeds byte bound", "UNKNOWN", status)
            if len(raw) != declared:
                return _failure("incomplete receipt acknowledgment", "UNKNOWN", status)
            try:
                payload = _strict_json(raw.decode("utf-8"))
                valid = _valid_ack(payload, receipts)
            except (ValueError, TypeError, RecursionError):
                valid = False
            if not valid:
                return _failure("receipt acknowledgment does not bind the submitted receipts", "UNKNOWN", status)
            deadline.remaining()
            return {"ok": True, "status": status, "response": payload,
                    "delivery_state": "SINK_ACKNOWLEDGED", "signature_verified": False,
                    "durability_verified": False}
    except urllib.error.HTTPError as exc:
        try:
            return _failure(f"http {exc.code}", "UNKNOWN", exc.code)
        finally:
            exc.close()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return _failure(f"unreachable: {type(exc).__name__}", "UNKNOWN")
    except Exception as exc:
        return _failure(f"unexpected: {type(exc).__name__}", "UNKNOWN")


def emit_receipt(receipt: dict, base_url: str | None = None,
                 timeout: float | None = None) -> dict:
    """Submit once; timeout bounds transport/ack wait after local validation."""
    return _emit(receipt, batch=False, base_url=base_url, timeout=timeout)


def emit_batch(receipts: list[dict], base_url: str | None = None,
               timeout: float | None = None) -> dict:
    """Submit NDJSON once; ambiguous/partial delivery never becomes success."""
    return _emit(receipts, batch=True, base_url=base_url, timeout=timeout)
