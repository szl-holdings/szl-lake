"""Offline transport deadlines with actual loopback HTTP and synthetic receipt."""
import hashlib
import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import szl_lake_client as client

ROW={"id":"deadline-fixture","organ":"test","value":1}
BODYHASH=hashlib.sha3_256(json.dumps(ROW,sort_keys=True,separators=(",",":"),
                                   ensure_ascii=True).encode()).hexdigest()
ACK=json.dumps({"accepted":True,"duplicate":False,"receipt_id":ROW["id"],
    "receipt_body_hash":BODYHASH,"organ":"test","ledger_offset":1,"chain_index":1,
    "chain_head":"a"*64}).encode()

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,case):
        self.requests=0
        self.case=case
        self.finished=threading.Event()
        super().__init__(("127.0.0.1",0),Handler)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests+=1
        header=(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "+
                str(len(ACK)).encode()+b"\r\nConnection: close\r\n\r\n")
        try:
            if self.server.case=="headers":
                for part in [header[i:i+4] for i in range(0,len(header),4)]:
                    self.wfile.write(part); self.wfile.flush(); time.sleep(.04)
                self.wfile.write(ACK)
            elif self.server.case=="body":
                self.wfile.write(header)
                for part in [ACK[i:i+8] for i in range(0,len(ACK),8)]:
                    self.wfile.write(part); self.wfile.flush(); time.sleep(.04)
            else:
                self.wfile.write(header+ACK)
            self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError,OSError):
            pass
        finally:
            self.server.finished.set()

class DeadlineTests(unittest.TestCase):
    def start(self,case):
        s=Server(case)
        th=threading.Thread(target=s.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        th.start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return s,f"http://127.0.0.1:{s.server_address[1]}"

    def check_slow(self,case):
        s,url=self.start(case)
        start=time.monotonic()
        result=client.emit_receipt(ROW,base_url=url,timeout=.25)
        elapsed=time.monotonic()-start
        self.assertEqual(result["delivery_state"],"UNKNOWN")
        self.assertLess(elapsed,.85)
        self.assertEqual(s.requests,1)
        self.assertTrue(s.finished.wait(2))
        self.assertEqual(s.requests,1)

    def test_trickled_headers(self): self.check_slow("headers")
    def test_trickled_body(self): self.check_slow("body")

    def test_valid_complete_response(self):
        s,url=self.start("normal")
        result=client.emit_receipt(ROW,base_url=url,timeout=1)
        self.assertTrue(result["ok"],result)
        self.assertEqual(s.requests,1)
        self.assertFalse(result["signature_verified"])
        self.assertFalse(result["durability_verified"])

    def test_verified_tls_is_preserved(self):
        import ipaddress,ssl,tempfile
        from datetime import datetime,timedelta,timezone
        from pathlib import Path
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes,serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.x509.oid import NameOID
        except ImportError:
            self.skipTest("TLS fixture certificate generator not installed; TLS qualification still required")
        key=ec.generate_private_key(ec.SECP256R1())
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"synthetic loopback")])
        now=datetime.now(timezone.utc)
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(minutes=5))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),critical=False)
            .add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True)
            .sign(key,hashes.SHA256()))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);certfile=p/"cert.pem";keyfile=p/"key.pem"
            certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
            server=Server("normal")
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certfile,keyfile)
            server.socket=context.wrap_socket(server.socket,server_side=True)
            t=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True);t.start()
            self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            url=f"https://127.0.0.1:{server.server_address[1]}"
            # Untrusted local cert must never authorize application POST.
            self.assertFalse(client.emit_receipt(ROW,base_url=url,timeout=1)["ok"])
            self.assertEqual(server.requests,0)
            trusted=ssl.create_default_context(cafile=str(certfile))
            with patch.object(ssl,"_create_default_https_context",return_value=trusted):
                result=client.emit_receipt(ROW,base_url=url,timeout=1)
            self.assertTrue(result["ok"],result)
            self.assertEqual(server.requests,1)

    def test_expired_dns_worker_retains_slot_and_cannot_late_post(self):
        s,url=self.start("normal")
        real=socket.getaddrinfo
        entered=threading.Event()
        release=threading.Event()
        exited=threading.Event()
        slot=threading.BoundedSemaphore(1)
        def slow(*a,**kw):
            entered.set()
            if not release.wait(4):
                raise OSError("test resolver guard")
            try: return real(*a,**kw)
            finally: exited.set()
        # Only the resolver is synthetic; the transport uses real loopback.
        # Test starts one worker and ensures no second request is admitted.
        self.addCleanup(release.set)
        with patch.object(client,"_IN_FLIGHT",slot,create=True), patch.object(socket,"getaddrinfo",side_effect=slow):
            result=client.emit_receipt(ROW,base_url=url,timeout=.2)
            self.assertTrue(entered.is_set())
            self.assertEqual(result["delivery_state"],"UNKNOWN")
            second=client.emit_receipt(ROW,base_url=url,timeout=.2)
            self.assertEqual(second["delivery_state"],"NOT_SENT")
            self.assertEqual(s.requests,0)
            release.set()
            self.assertTrue(exited.wait(2))
            # A slot is returned only when the real worker exits.
            self.assertTrue(slot.acquire(timeout=2))
            slot.release()
            self.assertEqual(s.requests,0)
        self.assertTrue(client.emit_receipt(ROW,base_url=url,timeout=1)["ok"])
        self.assertEqual(s.requests,1)

if __name__=="__main__": unittest.main()
