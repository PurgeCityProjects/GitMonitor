"""Restart, revocation and cookie contracts with synthetic trust data only."""
import hashlib
import http.client
import json
from pathlib import Path
import ssl
import tempfile
import threading
import unittest
from git_monitor import mobile_monitor as m
from git_monitor.mobile_trust import PhoneTrust, COOKIE_MAX_AGE

class TrustTests(unittest.TestCase):
    def test_restart_and_hashed_storage(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            a=PhoneTrust(directory)
            self.assertFalse(a.remembered())
            token=a.pair()
            stored=(directory/"phone-trust-v1.json").read_text()
            self.assertNotIn(token,stored)
            self.assertEqual(json.loads(stored),{"schema":1,"digest":hashlib.sha256(token.encode()).hexdigest()})
            b=PhoneTrust(directory)
            self.assertTrue(b.remembered());self.assertTrue(b.authorized(token))
            self.assertFalse(b.authorized(""));self.assertFalse(b.authorized("bad"))
            self.assertTrue(b.revoke())
            self.assertFalse(PhoneTrust(directory).authorized(token))
            self.assertFalse(PhoneTrust(directory).remembered())
    def test_pair_replaces_phone_and_logout_only_self(self):
        with tempfile.TemporaryDirectory() as d:
            t=PhoneTrust(Path(d))
            first=t.pair();second=t.pair()
            self.assertFalse(t.authorized(first));self.assertTrue(t.authorized(second))
            self.assertFalse(t.revoke(first));self.assertTrue(t.authorized(second))
            self.assertTrue(t.revoke(second))
            self.assertFalse(PhoneTrust(Path(d)).authorized(second))
    def test_invalid_trust_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"phone-trust-v1.json"
            for obj in ({}, {"schema":1,"digest":"invalid"}, {"schema":True,"digest":None}, {"schema":1,"digest":None,"token":"unexpected"}):
                p.write_text(json.dumps(obj),encoding="utf-8")
                with self.assertRaises(RuntimeError):PhoneTrust(Path(d))
    def test_oversized_or_non_utf8_record_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            record = Path(d) / "phone-trust-v1.json"
            for raw in (b" " * 1025, bytes([255, 254, 253])):
                record.write_bytes(raw)
                with self.assertRaisesRegex(RuntimeError, "Invalid phone trust record"):
                    PhoneTrust(Path(d))

    def test_temporary_name_collision_preserves_unowned_file(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            trust = PhoneTrust(root)
            token = trust.pair()
            unrelated = root / (".phone-trust-" + "1" * 32 + ".tmp")
            unrelated.write_bytes(b"unrelated")
            with patch("git_monitor.mobile_trust.secrets.token_hex", return_value="1" * 32):
                with self.assertRaises(FileExistsError):
                    trust.pair()
            self.assertEqual(unrelated.read_bytes(), b"unrelated")
            self.assertTrue(trust.authorized(token))
            self.assertTrue(PhoneTrust(root).authorized(token))

    def test_failed_write_keeps_current_phone(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            t=PhoneTrust(Path(d));token=t.pair()
            with patch("git_monitor.mobile_trust.os.replace",side_effect=OSError("synthetic failure")):
                with self.assertRaises(OSError):t.pair()
                with self.assertRaises(OSError):t.revoke()
            self.assertTrue(t.authorized(token))
            self.assertTrue(PhoneTrust(Path(d)).authorized(token))
    def test_unprotected_new_record_is_never_promoted(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            check=Mock()
            trust=PhoneTrust(Path(d),prepare=check)
            token=trust.pair()
            check.assert_called_once()
            record=trust.path.read_bytes()
            check.side_effect=RuntimeError("New record ownership refused")
            with self.assertRaises(RuntimeError):trust.pair()
            self.assertTrue(trust.authorized(token))
            self.assertEqual(trust.path.read_bytes(),record)
            self.assertFalse(list(Path(d).glob("*.tmp")))

    def test_trusted_tls_cookie_survives_new_server(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);trust_dir=root/"trust"
            tls,ca=m.certificate(root/"tls","127.0.0.1")
            client = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca.read_bytes()))
            client.minimum_version = ssl.TLSVersion.TLSv1_2
            self.assertEqual(tls.minimum_version, ssl.TLSVersion.TLSv1_2)
            assets=m.assets(Path(m.__file__).parent/"mobile_web")
            code="a123456789bc"
            server=None;worker=None
            def start():
                s=m.LocalServer("127.0.0.1",0,"127.0.0.0/8",tls,m.Feed(),assets,m.open_phone_trust(trust_dir))
                s.host="127.0.0.1:"+str(s.server_address[1])
                w=threading.Thread(target=s.serve_forever,daemon=True);w.start()
                return s,w
            def stop(s,w):
                s.shutdown();s.server_close();w.join(3)
            def call(method,path,body=None,cookie=None):
                c=http.client.HTTPSConnection("127.0.0.1",server.server_address[1],context=client,timeout=5)
                headers={}
                if body is not None:headers.update({"Content-Type":"application/json","Origin":"https://"+server.host})
                if cookie:headers["Cookie"]=cookie
                try:
                    c.request(method,path,body=body,headers=headers)
                    r=c.getresponse();return r.status,r.getheader("Set-Cookie"),r.read()
                finally:c.close()
            try:
                server,worker=start()
                self.assertEqual(call("GET","/api/status")[0],401)
                code=server.begin_pairing()
                status,header,_=call("POST","/api/pair",json.dumps({"code":code}))
                self.assertEqual(status,200);self.assertIn("Max-Age="+str(COOKIE_MAX_AGE),header)
                self.assertIn("Secure; HttpOnly; SameSite=Strict",header)
                cookie=header.split(";")[0];token=cookie.split("=",1)[1]
                self.assertEqual(call("POST","/api/pair",json.dumps({"code":code}))[0],401)
                self.assertEqual(call("GET","/api/status",cookie=cookie)[0],200)
                stop(server,worker);server=None
                server,worker=start()
                status,renewal,_=call("GET","/api/status",cookie=cookie)
                self.assertEqual(status,200);self.assertTrue(renewal.startswith(cookie+";"))
                self.assertIn("Max-Age="+str(COOKIE_MAX_AGE),renewal)
                server.revoke_phone()
                self.assertEqual(call("GET","/api/status",cookie=cookie)[0],401)
                self.assertFalse(m.open_phone_trust(trust_dir).authorized(token))
                status,header,_=call("POST","/api/pair",json.dumps({"code":server.begin_pairing()}))
                self.assertEqual(status,200);cookie=header.split(";")[0]
                status,header,_=call("POST","/api/logout","{}",cookie)
                self.assertEqual(status,200);self.assertIn("Max-Age=0",header)
                self.assertEqual(call("GET","/api/status",cookie=cookie)[0],401)
                self.assertFalse(m.open_phone_trust(trust_dir).remembered())
            finally:
                if server:stop(server,worker)
            print("GM_PHONE_RESTART_COOKIE_REVOCATION=PASS")
if __name__=="__main__":unittest.main()
