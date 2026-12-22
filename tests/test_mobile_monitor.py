"""Offline PWA contracts; only synthetic feed, in-memory auth and loopback TLS."""
import datetime as dt
import hashlib
import ipaddress
import json
from pathlib import Path
import ssl
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from git_monitor import mobile_monitor as m
from git_monitor import mobile_storage as storage
from git_monitor.monitor import Runner, Light, Assignment, Snapshot

class Mobile(unittest.TestCase):
    def test_lan_scope(self):
        self.assertEqual(m.select_lan([{"ip":"192.168.1.8","prefix":24}]),("192.168.1.8","192.168.1.0/24"))
        for rows in ([],[{"ip":"8.8.8.8","prefix":24}],[{"ip":"192.168.1.8","prefix":24},{"ip":"10.0.0.2","prefix":24}]):
            with self.assertRaises(RuntimeError):m.select_lan(rows)
    def test_snapshot_exact_job_and_stale(self):
        clock=[100]
        feed=m.Feed(lambda:clock[0],lambda:1000)
        runner=Runner(1,"builder","BUSY",("example/project",))
        job=Assignment("example/project",7,6,1,"builder","[APP:BUILD] Compile","Build",900)
        lights=(Light(runner,"Builder","BUSY",job),Light(Runner(2,"test","IDLE",()),"Test","IDLE",None))
        feed.publish(Snapshot(lights,(True,False),0,100))
        data=feed.snapshot()
        self.assertEqual([r["name"] for r in data["runners"]],["Builder","Test"])
        self.assertEqual(data["runners"][0]["url"],job.url)
        self.assertEqual(data["runners"][0]["tag"],"APP:BUILD")
        self.assertEqual(data["runners"][0]["started_at"],900)
        self.assertEqual(data["runners"][1]["url"],"")
        self.assertEqual([x["outcome"] for x in data["completions"]],["success","failure"])
        clock[0]=161
        self.assertFalse(feed.snapshot()["fresh"])
        self.assertTrue(all(r["state"]=="UNKNOWN" and not r["url"] for r in feed.snapshot()["runners"]))
        feed.publish(None)
        self.assertIsNone(feed.snapshot()["age_seconds"])
        self.assertTrue(feed.snapshot()["runners"])  # A transient error preserves unknown rows.
        feed.clear()
        reset=feed.snapshot()
        self.assertFalse(reset["fresh"])
        self.assertEqual(reset["runners"],[])
        self.assertEqual(reset["completions"],[])
        self.assertIsNone(reset["age_seconds"])
        feed.publish(Snapshot(lights,(True,),0,100))
        self.assertEqual(feed.snapshot()["completions"][0]["id"],3)
    def test_pwa_shell(self):
        assets=m.assets(Path(m.__file__).parent/"mobile_web")
        manifest=json.loads(assets["/manifest.webmanifest"][0])
        self.assertEqual(manifest["display"],"standalone")
        for size in (192,512):
            icon=assets["/icon-"+str(size)+".png"][0]
            self.assertEqual(icon[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(int.from_bytes(icon[16:20],"big"),size)
        self.assertNotIn(b"/api/",assets["/sw.js"][0])
        self.assertNotIn(b"innerHTML",assets["/app.js"][0])
    def test_pair_rate_limit_and_one_use_code(self):
        s=m.LocalServer.__new__(m.LocalServer)
        from collections import deque
        from unittest.mock import patch
        s.attempts=deque();s.attempt_lock=threading.Lock();s.code=None;s.pair_deadline=0
        with tempfile.TemporaryDirectory() as d:
            s.trust=m.PhoneTrust(Path(d))
            self.assertEqual(s.pair("123456abcdef"),(401,None))
            code=s.begin_pairing()
            for _ in range(8):self.assertEqual(s.pair("bad"),(401,None))
            self.assertEqual(s.pair(code),(429,None))
            code=s.begin_pairing()
            with patch("git_monitor.mobile_monitor.time.monotonic",return_value=s.pair_deadline):
                self.assertEqual(s.pair(code),(401,None))
            code=s.begin_pairing()
            s.cancel_pairing()
            self.assertEqual(s.pair(code),(401,None))
            code=s.begin_pairing()
            status,token=s.pair(code)
            self.assertEqual(status,200);self.assertTrue(s.trust.authorized(token))
            self.assertEqual(s.pairing_state(),("",True))
            self.assertEqual(s.pair(code),(401,None))

    def test_phone_storage_shares_path_validation(self):
        from git_monitor import mobile_trust
        self.assertIs(mobile_trust.ordinary, storage.ordinary)
        self.assertIs(m.ordinary, storage.ordinary)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            file = root / "record"
            file.write_text("fixture", encoding="utf-8")
            self.assertEqual(storage.ordinary(root, True), root)
            self.assertEqual(storage.ordinary(file), file)
            with self.assertRaises(RuntimeError):
                storage.ordinary(file, True)
            with self.assertRaises(RuntimeError):
                storage.ordinary(root)

    def test_reject_broad_phone_key_folder_access(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d)/"parent"
            parent.mkdir()
            if m.os.name=="nt":
                # A broader parent DACL must not leak into the new directory.
                storage.command([storage.system_exe("icacls.exe"),parent,"/grant","*S-1-1-0:(OI)(CI)R"])
            folder=parent/"private"
            storage.private_folder(folder)
            storage.verify_private_paths((folder,),(folder,))
            if m.os.name=="nt":
                # Check a real broad Windows ACL, not just a simulated error.
                storage.command([storage.system_exe("icacls.exe"),folder,"/grant","*S-1-1-0:(OI)(CI)R"])
                try:
                    with self.assertRaisesRegex(RuntimeError,"unexpected access grant"):
                        storage.verify_private_paths((folder,),(folder,))
                    with self.assertRaisesRegex(RuntimeError,"unexpected access grant"):
                        storage.private_folder(folder)
                finally:
                    storage.command([storage.system_exe("icacls.exe"),folder,"/remove:g","*S-1-1-0"])
                storage.verify_private_paths((folder,),(folder,))
            else:
                folder.chmod(0o755)
                with self.assertRaises(RuntimeError):
                    storage.verify_private_paths((folder,),(folder,))

    def test_bounded_post_rejects_ambiguous_framing_without_reading(self):
        from unittest.mock import Mock
        from email.message import Message
        h=m.Handler.__new__(m.Handler)
        h.connection=Mock()
        h.rfile=Mock()
        for lengths,transfer in (([],None),(["257"],None),(["1","1"],None),
                                 (["0"],None),(["1"],"chunked"),(["x"],None)):
            h.headers=Message()
            for length in lengths:h.headers.add_header("Content-Length",length)
            if transfer:h.headers.add_header("Transfer-Encoding",transfer)
            self.assertIsNone(h.bounded_post_body())
        h.rfile.read1.assert_not_called()
        h.connection.settimeout.assert_not_called()

    def test_transport_uses_read_only_fixed_routes(self):
        import ast
        tree=ast.parse(Path(m.__file__).read_bytes())
        handler=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="Handler")
        self.assertEqual({n.name for n in handler.body if isinstance(n,ast.FunctionDef) and n.name.startswith("do_")},
                         {"do_GET","do_POST","do_PUT","do_DELETE","do_OPTIONS"})
        self.assertNotIn("gh_api",Path(m.__file__).read_text("utf-8"))
    def test_windows_cng_tls_and_authenticated_read(self):
        import http.client
        self.assertEqual(m.os.name,"nt","Windows native TLS must be qualified on the installed workstation")
        with tempfile.TemporaryDirectory(prefix="gm-tls-") as d:
            folder=Path(d)/"tls";context,ca=m.certificate(folder,"127.0.0.1")
            self.assertEqual({p.name for p in ca.parent.iterdir()},{"phone-ca.cer","chain.pem","server-key.pem"})
            self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
            reopened, same = m.certificate(folder, "127.0.0.1")
            self.assertEqual(same, ca)
            self.assertEqual(reopened.minimum_version, ssl.TLSVersion.TLSv1_2)
            # Specify the protocol floor in tests as well as production; do not
            # rely on Python/OpenSSL's version-dependent defaults.
            client_context = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca.read_bytes()))
            client_context.minimum_version = ssl.TLSVersion.TLSv1_2
            trust_dir=Path(d)/"trust";s=m.LocalServer("127.0.0.1",0,"127.0.0.0/8",context,m.Feed(),m.assets(Path(m.__file__).parent/"mobile_web"),m.open_phone_trust(trust_dir))
            port=s.server_address[1];s.host="127.0.0.1:"+str(port)
            worker=threading.Thread(target=s.serve_forever,daemon=True);worker.start()
            def call(method,path,body=None,headers=None):
                conn=http.client.HTTPSConnection("127.0.0.1",port,context=client_context,timeout=5)
                try:
                    conn.request(method,path,body=body,headers=headers or {})
                    r=conn.getresponse();return r.status,r.getheader("Set-Cookie"),r.read()
                finally:conn.close()
            try:
                untrusted_context = ssl.create_default_context()
                untrusted_context.minimum_version = ssl.TLSVersion.TLSv1_2
                untrusted = http.client.HTTPSConnection("127.0.0.1", port, context=untrusted_context, timeout=5)
                try:
                    with self.assertRaises(ssl.SSLCertVerificationError):untrusted.request("GET","/")
                finally:untrusted.close()
                wrong = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca.read_bytes()))
                wrong.minimum_version = ssl.TLSVersion.TLSv1_2
                import socket
                # Confirm an actual verified TLS 1.2 connection, not just a
                # property assignment. Preserve support for modern TLS 1.3.
                client_context.maximum_version = ssl.TLSVersion.TLSv1_2
                with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                    with client_context.wrap_socket(raw, server_hostname="127.0.0.1") as secure:
                        self.assertEqual(secure.version(), "TLSv1.2")
                client_context.maximum_version = ssl.TLSVersion.MAXIMUM_SUPPORTED
                if ssl.HAS_TLSv1_3:
                    client_context.minimum_version = ssl.TLSVersion.TLSv1_3
                    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                        with client_context.wrap_socket(raw, server_hostname="127.0.0.1") as secure:
                            self.assertEqual(secure.version(), "TLSv1.3")
                    client_context.minimum_version = ssl.TLSVersion.TLSv1_2
                with socket.create_connection(("127.0.0.1",port),timeout=5) as raw:
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        with wrong.wrap_socket(raw,server_hostname="127.0.0.2"):pass
                self.assertEqual(call("GET","/api/status")[0],401)
                self.assertEqual(call("GET","/")[0],200)
                self.assertEqual(call("POST","/api/pair",b'{"code":"123456abcdef"}',{"Content-Type":"application/json","Origin":"https://wrong.invalid"})[0],403)
                self.assertEqual(call("POST","/api/pair",b'{"code":"123456abcdef"}',{"Content-Type":"application/json","Origin":"https://"+s.host})[0],401)
                active=s.begin_pairing()
                # A valid active code sent from a foreign origin must produce
                # a complete 403 and must not consume the code or pair a phone.
                for _ in range(3):
                    status,header,body=call("POST","/api/pair",json.dumps({"code":active}),{"Content-Type":"application/json","Origin":"https://wrong.invalid"})
                    self.assertEqual((status,header,body),(403,None,b""))
                    self.assertEqual(s.pairing_state(),(active,False))
                self.assertEqual(call("POST","/api/pair",b"not-json",{"Content-Type":"application/json","Origin":"https://wrong.invalid"})[0],403)
                self.assertEqual(call("POST","/api/pair",b"not-json",{"Content-Type":"application/json","Origin":"https://"+s.host})[0],400)
                self.assertEqual(s.pairing_state(),(active,False))
                code,cookie,_=call("POST","/api/pair",json.dumps({"code":active}),{"Content-Type":"application/json","Origin":"https://"+s.host})
                self.assertEqual(code,200);self.assertIn("Secure; HttpOnly; SameSite=Strict",cookie)
                self.assertEqual(call("GET","/api/status",headers={"Cookie":cookie.split(";")[0]})[0],200)
                self.assertEqual(call("PUT","/api/status")[0],405)
                self.assertEqual(call("GET","/../server-key.pem")[0],404)
                self.assertEqual(call("GET","/api/status",headers={"Host":"wrong.invalid","Cookie":cookie.split(";")[0]})[0],403)
                print("GM_TLS_LOOPBACK=PASS;CNG;TRUSTED_CHAIN;WRONG_HOST_AND_UNTRUSTED_REJECTED;PAIRING;READ_ONLY")
            finally:s.shutdown();s.server_close();worker.join(2)
if __name__=="__main__":unittest.main()
