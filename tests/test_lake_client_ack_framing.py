"""Synthetic ACK framing regressions. Local wire only, no real sink."""
import hashlib
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
import szl_lake_client as client

ROW={"id":"strict-framing-fixture","organ":"test","value":1}
HASH=hashlib.sha3_256(json.dumps(ROW,sort_keys=True,separators=(",",":")).encode()).hexdigest()
ACK=json.dumps({"accepted":True,"duplicate":False,"receipt_id":ROW["id"],"receipt_body_hash":HASH,
                "organ":"test","chain_index":1,"ledger_offset":1,"chain_head":"b"*64}).encode()
CL=b"Content-Length: "+str(len(ACK)).encode()+b"\r\n"
TE=b"Transfer-Encoding: chunked\r\n"
CHUNK=f"{len(ACK):x}\r\n".encode()+ACK

class StrictWireTests(unittest.TestCase):
    def run_wire(self,headers,body,proxy=False):
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                calls.append((self.path,json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                try:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"+headers+b"\r\n"+body)
                    self.wfile.flush()
                except (OSError,ConnectionError):
                    pass
                self.close_connection=True
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            thread=threading.Thread(target=lambda:server.serve_forever(poll_interval=.01),daemon=True);thread.start()
            try:
                local=f"http://127.0.0.1:{server.server_port}"
                if proxy:
                    # Standard urllib proxy selection, synthetic destination
                    # never resolved or contacted outside this local proxy.
                    with patch.object(client.urllib.request,"getproxies",return_value={"http":local}), patch.object(client.urllib.request,"proxy_bypass",return_value=False):
                        result=client.emit_receipt(ROW,base_url="http://synthetic.invalid",timeout=1)
                else:
                    with patch.object(client.urllib.request,"getproxies",return_value={}):
                        result=client.emit_receipt(ROW,base_url=local,timeout=1)
            finally:
                server.shutdown();thread.join(2)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1],ROW)
        if proxy:self.assertTrue(calls[0][0].startswith("http://synthetic.invalid/"))
        return result

    def unknown(self,headers,body):
        result=self.run_wire(headers,body)
        self.assertFalse(result["ok"],result)
        self.assertEqual(result["delivery_state"],"UNKNOWN")
        self.assertNotIn("response",result)

    def test_invalid_chunk_terminators_are_never_ack(self):
        for body in (CHUNK+b"\r\n0\r\n",CHUNK+b"\r\n0\r\nX-Incomplete: trailer\r\n",
                     CHUNK+b"XX0\r\n\r\n"):
            with self.subTest(body=body[-30:]): self.unknown(TE,body)

    def test_unsupported_chunk_and_eof_framing(self):
        for headers,body in ((TE,CHUNK+b"\r\n0\r\n\r\n"),
                               (TE,CHUNK+b"\r\n0\r\nX-Synthetic: trailer\r\n\r\n"),
                               (b"",ACK)):
            with self.subTest(headers=headers): self.unknown(headers,body)

    def test_ambiguous_duplicate_and_short_length_fail_closed(self):
        for headers,body in ((CL+TE,CHUNK+b"\r\n0\r\n\r\n"),(CL+CL,ACK),
                             (CL+b"Content-Length: 0\r\n",ACK),(b"Content-Length: 1, 1\r\n",ACK),
                             (b"Content-Length: 00000000000000000000000000"+str(len(ACK)).encode()+b"\r\n",ACK),
                             (CL,ACK[:-1]),(b"Content-Length: -1\r\n",ACK)):
            with self.subTest(headers=headers): self.unknown(headers,body)

    def test_valid_exact_cl_and_proxy_preserve_scoped_ack(self):
        for proxy in (False,True):
            result=self.run_wire(CL,ACK,proxy=proxy)
            self.assertTrue(result["ok"],result)
            self.assertEqual(result["delivery_state"],"SINK_ACKNOWLEDGED")
            self.assertFalse(result["signature_verified"])
            self.assertFalse(result["durability_verified"])

    def test_stalled_https_proxy_connect_is_unknown_without_application_post(self):
        calls=[]
        entered=threading.Event()
        release=threading.Event()
        finished=threading.Event()
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_CONNECT(self):
                calls.append("CONNECT")
                entered.set()
                release.wait(2)
                self.close_connection=True
                finished.set()
            def do_POST(self):
                calls.append("POST")
                self.close_connection=True
        with ThreadingHTTPServer(("127.0.0.1",0),Proxy) as server:
            thread=threading.Thread(target=lambda:server.serve_forever(poll_interval=.01),daemon=True)
            thread.start()
            try:
                local=f"http://127.0.0.1:{server.server_port}"
                with patch.object(client.urllib.request,"getproxies",return_value={"https":local}), patch.object(client.urllib.request,"proxy_bypass",return_value=False):
                    start=time.monotonic()
                    result=client.emit_receipt(ROW,base_url="https://synthetic.invalid",timeout=.2)
                    self.assertLess(time.monotonic()-start,.8)
                    self.assertTrue(entered.is_set())
                    self.assertEqual(result["delivery_state"],"UNKNOWN")
                    release.set()
                    self.assertTrue(finished.wait(2))
            finally:
                release.set();server.shutdown();thread.join(2)
        self.assertEqual(calls,["CONNECT"])

if __name__=="__main__":unittest.main()
