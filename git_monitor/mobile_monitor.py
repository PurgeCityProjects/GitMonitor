"""Private LAN PWA for the existing standalone Git Monitor.

The desktop's verified snapshot is the only data source. No GitHub token,
API proxy, additional collector, Ledger dependency, or remote command route.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import hmac
import http.cookies
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import threading
import time
import zlib
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .mobile_trust import PhoneTrust, COOKIE_MAX_AGE
from .icon import rgba

STATES={"IDLE","BUSY","OFFLINE","UNKNOWN"}
JOB=re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[1-9]\d*/job/[1-9]\d*")
PORT=8765
MAX_AGE=60
PAIR_SECONDS=120
COOKIE="__Host-gm_session"
ASSETS={"/":("index.html","text/html; charset=utf-8"),
        "/app.js":("app.js","text/javascript; charset=utf-8"),
        "/app.css":("app.css","text/css; charset=utf-8"),
        "/manifest.webmanifest":("manifest.webmanifest","application/manifest+json"),
        "/sw.js":("sw.js","text/javascript; charset=utf-8")}
NETWORKS=tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))

def private(addr):
    return any(addr in net for net in NETWORKS)

def select_lan(rows):
    if isinstance(rows,dict):rows=[rows]
    valid=set()
    for row in rows or []:
        try:
            ip=ipaddress.IPv4Address(row["ip"])
            network=ipaddress.IPv4Network((ip,int(row["prefix"])),strict=False)
            if private(ip) and any(network.subnet_of(n) for n in NETWORKS) and 16<=network.prefixlen<=30 and ip not in (network.network_address,network.broadcast_address):
                valid.add((str(ip),str(network)))
        except (ValueError,KeyError,TypeError):continue
    if len(valid)!=1:raise RuntimeError("One active private LAN with a default gateway is required.")
    return valid.pop()

def command(args,timeout=15):
    return subprocess.run([str(x) for x in args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,check=True,timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout

def system_exe(name):
    return Path(os.environ["SystemRoot"])/"System32"/name

def lan():
    ps=system_exe("WindowsPowerShell")/"v1.0"/"powershell.exe"
    script=(
        "$ErrorActionPreference='Stop'; $r=@(Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up'} | "
        "ForEach-Object {foreach($a in $_.IPv4Address){[pscustomobject]@{ip=$a.IPAddress;prefix=$a.PrefixLength}}}); "
        "ConvertTo-Json -InputObject $r -Compress"
    )
    return select_lan(json.loads(command([ps,"-NoProfile","-NonInteractive","-Command",script]).decode("utf-8-sig")))

def ordinary(path,directory=False):
    for q in (*reversed(path.parents),path):
        st=q.lstat()
        if q.is_symlink() or getattr(st,"st_file_attributes",0)&1024:raise RuntimeError("Redirected mobile path.")
    if not (path.is_dir() if directory else path.is_file()):raise RuntimeError("Invalid mobile path.")
    return path

def verify_private_paths(paths,protected=(),new=False):
    # Only pass new=True for files/directories just created by this process.
    # An elevated Windows token may default ownership to Administrators;
    # do not accept that group on existing private data.
    for path in paths:ordinary(path,path.is_dir())
    if os.name!="nt":
        for path in paths:
            st=path.stat()
            if st.st_uid!=os.getuid() or st.st_mode&0o077:
                raise RuntimeError("Phone key/trust permissions are not private.")
        return
    # Resolve security identifiers rather than localized account names. Check
    # effective allow ACEs, ownership and the protected directory boundary.
    # Literal paths are passed in child-only environment data, never code.
    script=(
        "$ErrorActionPreference='Stop';"
        "$me=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;"
        "$items=ConvertFrom-Json -InputObject $env:GM_ACL_ITEMS;"
        "foreach($item in $items){"
        "$acl=Get-Acl -LiteralPath $item.path;"
        "if($item.protected -and -not $acl.AreAccessRulesProtected){Write-Output 'INHERITED_ACL';throw 'Inherited directory ACL'};"
        "$rules=@($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
        "$mine=$false;foreach($rule in $rules){"
        "if($rule.AccessControlType -eq 'Allow'){"
        "$sid=$rule.IdentityReference.Value;"
        "if($sid -notin @($me,'S-1-5-18')){Write-Output 'UNEXPECTED_GRANT';throw 'Unexpected access grant'};"
        "if($sid -eq $me){$mine=$true}"
        "}};if(-not $mine){Write-Output 'OWNER_ACCESS_MISSING';throw 'Owner access missing'};"
        "if($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me){"
        "if(-not $item.new){Write-Output 'OWNER_MISMATCH';throw 'Owner mismatch'};"
        "$acl.SetOwner([Security.Principal.SecurityIdentifier]::new($me));"
        "Set-Acl -LiteralPath $item.path -AclObject $acl;"
        "$acl=Get-Acl -LiteralPath $item.path;"
        "if($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me){Write-Output 'OWNER_MISMATCH';throw 'Owner mismatch'};"
        "if($item.protected -and -not $acl.AreAccessRulesProtected){Write-Output 'INHERITED_ACL';throw 'Inherited directory ACL'};"
        "$rules=@($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
        "foreach($rule in $rules){if($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin @($me,'S-1-5-18')){Write-Output 'UNEXPECTED_GRANT';throw 'Unexpected access grant'}}"
        "}};Write-Output 'PRIVATE_ACL_OK'"
    )
    env=dict(os.environ,GM_ACL_ITEMS=json.dumps([{"path":str(path),"protected":path in protected,"new":new} for path in paths]))
    ps=system_exe("WindowsPowerShell")/"v1.0"/"powershell.exe"
    try:
        result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-Command",script],
            env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            check=True,timeout=15,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.stdout.strip()!=b"PRIVATE_ACL_OK":raise RuntimeError("Phone ACL verification failed.")
    except (OSError,subprocess.SubprocessError) as exc:
        # Retain only a fixed reason code, never paths, SIDs or child diagnostics.
        reasons={b"OWNER_MISMATCH":"owner mismatch",b"INHERITED_ACL":"inherited directory ACL",
                 b"UNEXPECTED_GRANT":"unexpected access grant",b"OWNER_ACCESS_MISSING":"owner access missing"}
        reason=reasons.get(getattr(exc,"stdout",b"").strip() if isinstance(getattr(exc,"stdout",None),bytes) else b"",
                           "Windows ACL operation failed")
        raise RuntimeError("Phone key/trust permissions are not private ("+reason+"); access refused.") from None

def create_private_windows_directory(path):
    """Create a new directory with an exact protected DACL, atomically.

    Editing an inherited/default ACL with icacls /grant:r replaces grants
    only for the specified identities; unrelated explicit grants may survive.
    CreateDirectoryW receives a complete security descriptor instead.
    """
    import csv
    import ctypes
    from ctypes import wintypes as W
    raw=command([system_exe("whoami.exe"),"/user","/fo","csv","/nh"]).decode("utf-8",errors="replace")
    sid=list(csv.reader(raw.splitlines()))[0][-1].strip()
    if not re.fullmatch(r"S-1-[0-9-]+",sid):raise RuntimeError("Local owner identity unavailable.")
    adv=ctypes.WinDLL("advapi32.dll",use_last_error=True,winmode=0x00000800)
    kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True,winmode=0x00000800)

    class SecurityAttributes(ctypes.Structure):
        _fields_=[("nLength",W.DWORD),("lpSecurityDescriptor",ctypes.c_void_p),("bInheritHandle",W.BOOL)]

    convert=adv.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes=[W.LPCWSTR,W.DWORD,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(W.ULONG)]
    convert.restype=W.BOOL
    create=kernel.CreateDirectoryW
    create.argtypes=[W.LPCWSTR,ctypes.POINTER(SecurityAttributes)]
    create.restype=W.BOOL
    free=kernel.LocalFree
    free.argtypes=[ctypes.c_void_p]
    free.restype=ctypes.c_void_p
    # Protected DACL: only the current user and SYSTEM receive inheritable
    # full control. The owner is explicitly the user, even when elevated.
    sddl="O:"+sid+"D:P(A;OICI;FA;;;"+sid+")(A;OICI;FA;;;SY)"
    descriptor=ctypes.c_void_p()
    if not convert(sddl,1,ctypes.byref(descriptor),None):
        raise RuntimeError("Could not create private directory security descriptor.")
    try:
        attributes=SecurityAttributes(ctypes.sizeof(SecurityAttributes),descriptor,False)
        if not create(str(path),ctypes.byref(attributes)):
            raise RuntimeError("Could not create new private phone directory (Windows error "+str(ctypes.get_last_error())+").")
    finally:
        free(descriptor)

def private_folder(path):
    if path.exists() or path.is_symlink():
        ordinary(path,True)
        verify_private_paths((path,),(path,))
        return
    ordinary(path.parent,True)
    if os.name=="nt":
        create_private_windows_directory(path)
    else:
        path.mkdir(mode=0o700)
        os.chmod(path,0o700)
    # No ownership repair or replacement of an existing ACL. Native creation
    # either installed the requested descriptor or we refuse to use it.
    verify_private_paths((path,),(path,))

def prepare_new_trust_file(path):
    verify_private_paths((path,),new=True)

def open_phone_trust(folder):
    private_folder(folder)
    record=folder/"phone-trust-v1.json"
    if record.exists() or record.is_symlink():verify_private_paths((record,))
    return PhoneTrust(folder,prepare=prepare_new_trust_file)

def certificate(folder,ip):
    # The per-address root signing key is never kept. A change of LAN
    # address requires a new CA import; prior certificates stay intact.
    private_folder(folder)
    identity=folder/("tls-"+ip.replace(".","-"))
    files=("phone-ca.cer","chain.pem","server-key.pem")
    if not identity.exists():
        stage=folder/(".tls-"+secrets.token_hex(8))
        private_folder(stage)
        try:
            from .mobile_tls_windows import generate
            generate(stage,ip)
            # New files inherit the private DACL; explicitly normalize their
            # owner before using or promoting the generated identity.
            verify_private_paths(tuple(stage/name for name in files),new=True)
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version=ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(stage/"chain.pem",stage/"server-key.pem")
            os.rename(stage,identity)
        finally:
            if stage.exists():shutil.rmtree(stage)
    ordinary(identity,True)
    verify_private_paths((identity,*(identity/name for name in files)),(identity,))
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(identity/"chain.pem",identity/"server-key.pem")
    return context,identity/"phone-ca.cer"

def clean(s,n=300):return " ".join(s.split())[:n] if isinstance(s,str) else ""

def rows_for(lights):
    rows=[]
    for light in lights or ():
        state=light.state if light.state in STATES else "UNKNOWN"
        job=light.assignment if state=="BUSY" else None
        url=job.url if job is not None and JOB.fullmatch(job.url) else ""
        rows.append({"name":clean(light.label,60),"state":state,
                     "process":clean(job.job or job.workflow) if url else "",
                     "tag":clean(job.tag,10) if url else "",
                     "url":url,"started_at":job.started_at if url else None})
    return rows

class Feed:
    def __init__(self,clock=time.monotonic,wall=time.time):
        self.lock=threading.Lock();self.clock=clock;self.wall=wall
        self.rows=[];self.observed=None;self.events=deque(maxlen=12);self.seq=0
    def publish(self,result):
        with self.lock:
            if result is None:
                self.observed=None;return
            self.rows=rows_for(result.lights);self.observed=result.captured_at
            for success in result.alerts:
                if type(success) is bool:
                    self.seq+=1
                    self.events.append({"id":self.seq,"at":self.wall(),"outcome":"success" if success else "failure"})
    def clear(self):
        """Erase prior-account runner names, job data and completion history."""
        with self.lock:
            self.rows=[]
            self.observed=None
            self.events.clear()

    def snapshot(self):
        with self.lock:
            age=None if self.observed is None else max(0,self.clock()-self.observed)
            fresh=age is not None and age<=MAX_AGE
            rows=[dict(r) for r in self.rows] if fresh else [dict(name=r['name'],state='UNKNOWN',process='',tag='',url='',started_at=None) for r in self.rows]
            return {"fresh":fresh,"age_seconds":round(age) if age is not None else None,
                    "runners":rows,"completions":list(self.events),"server_time":self.wall()}

def icon(size):
    def chunk(k,v):return struct.pack(">I",len(v))+k+v+struct.pack(">I",zlib.crc32(k+v)&0xffffffff)
    raw=bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            p=rgba((x+.5)/size,(y+.5)/size)
            c=p[:3] if p[3] else (23,10,40)
            raw.extend(c)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",size,size,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True;request_queue_size=8;allow_reuse_address=False
    def __init__(self,ip,port,network,context,feed,assets,trust):
        self.network=ipaddress.ip_network(network);self.host=ip+":"+str(port);self.context=context
        self.feed=feed;self.assets=assets;self.code=None;self.pair_deadline=0;self.trust=trust
        self.attempts=deque();self.attempt_lock=threading.Lock()
        self.slots=threading.BoundedSemaphore(8)
        super().__init__((ip,port),Handler)
        self.timeout=.5
    def verify_request(self,request,address):
        try:return ipaddress.ip_address(address[0]) in self.network
        except ValueError:return False
    def process_request(self,request,address):
        if not self.slots.acquire(False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:
            self.slots.release();raise
    def process_request_thread(self,request,address):
        try:
            request.settimeout(5)
            with self.context.wrap_socket(request,server_side=True) as wrapped:
                wrapped.settimeout(5)
                self.finish_request(wrapped,address)
        except (OSError,ssl.SSLError):pass
        finally:
            request.close();self.slots.release()
    def handle_error(self,*args):pass
    def begin_pairing(self):
        with self.attempt_lock:
            self.code=secrets.token_hex(6)
            self.pair_deadline=time.monotonic()+PAIR_SECONDS
            self.attempts.clear()
            return self.code
    def _close_pairing(self):
        self.code=None
        self.pair_deadline=0
        self.attempts.clear()
    def cancel_pairing(self):
        with self.attempt_lock:self._close_pairing()
    def _pair_open(self,now):
        if self.code is None or now>=self.pair_deadline:
            self._close_pairing()
            return False
        return True
    def pair(self,value):
        with self.attempt_lock:
            now=time.monotonic()
            if not self._pair_open(now):return 401,None
            while self.attempts and now-self.attempts[0]>60:self.attempts.popleft()
            if len(self.attempts)>=8:return 429,None
            if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{12}",value) or not hmac.compare_digest(value,self.code):
                self.attempts.append(now);return 401,None
            try:token=self.trust.pair()
            except (RuntimeError,OSError):return 503,None
            self._close_pairing()
            return 200,token
    def pairing_state(self):
        with self.attempt_lock:
            return (self.code if self._pair_open(time.monotonic()) else ""),self.trust.remembered()
    def revoke_phone(self,token=None):
        with self.attempt_lock:
            revoked=self.trust.revoke(token)
            if revoked:self._close_pairing()
            return revoked

class Handler(BaseHTTPRequestHandler):
    server_version="GitMonitor";sys_version=""
    def log_message(self,*args):pass
    def respond(self,status,body=b"",mime="text/plain; charset=utf-8",cookie=None,cache=False):
        self.send_response(status)
        headers={"Content-Type":mime,"Content-Length":str(len(body)),
          "Cache-Control":"public, max-age=300" if cache else "no-store, private",
          "X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY",
          "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
          "Connection":"close"}
        if cookie:headers["Set-Cookie"]=cookie
        for k,v in headers.items():self.send_header(k,v)
        self.end_headers()
        if body:self.wfile.write(body)
        self.close_connection=True
    def json(self,status,obj,cookie=None):
        self.respond(status,json.dumps(obj,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8",cookie)
    def local(self):
        return self.headers.get_all("Host")==[self.server.host] and not any(self.headers.get(k) for k in ("Forwarded","X-Forwarded-For","X-Forwarded-Host"))
    def phone_token(self):
        try:
            cookies=http.cookies.SimpleCookie(self.headers.get("Cookie",""))
            return cookies[COOKIE].value if COOKIE in cookies else ""
        except (ValueError,http.cookies.CookieError):return ""
    def authorized(self):
        return self.server.trust.authorized(self.phone_token())
    def session_cookie(self,token,age=COOKIE_MAX_AGE):
        return COOKIE+"="+token+"; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age="+str(age)
    def do_GET(self):
        if not self.local():return self.respond(403)
        if self.path=="/api/status":
            token=self.phone_token()
            if not self.server.trust.authorized(token):return self.json(401,{"error":"pairing_required"})
            return self.json(200,self.server.feed.snapshot(),self.session_cookie(token))
        asset=self.server.assets.get(self.path)
        if asset:return self.respond(200,asset[0],asset[1],cache=self.path!="/sw.js")
        return self.respond(404)
    def bounded_post_body(self):
        """Consume only valid, small HTTP bodies before sending a rejection.

        Closing a Windows socket with unread request bytes can reset the
        connection and discard the 403 response. Never drain unbounded or
        ambiguous framing. A fixed deadline also bounds slow body delivery.
        This does not interpret a body or authorize a request.
        """
        lengths=self.headers.get_all("Content-Length") or []
        if (len(lengths)!=1 or not lengths[0].isascii() or
                not lengths[0].isdigit() or len(lengths[0])>3 or
                not 0<int(lengths[0])<=256 or
                self.headers.get_all("Transfer-Encoding")):
            return None
        remaining=int(lengths[0])
        chunks=[]
        deadline=time.monotonic()+5
        original_timeout=self.connection.gettimeout()
        try:
            while remaining:
                budget=deadline-time.monotonic()
                if budget<=0:return None
                self.connection.settimeout(budget)
                chunk=self.rfile.read1(remaining)
                if not chunk:return None
                chunks.append(chunk)
                remaining-=len(chunk)
            return b"".join(chunks)
        except OSError:
            return None
        finally:
            self.connection.settimeout(original_timeout)
    def do_POST(self):
        permitted_origin=self.local() and self.headers.get_all("Origin")==["https://"+self.server.host]
        body=self.bounded_post_body()
        # Read bounded framing first so a rejection can be delivered reliably.
        # No parsing, trust access or pairing side effects before authorization.
        if not permitted_origin:return self.respond(403)
        if self.path not in ("/api/pair","/api/logout"):return self.respond(405)
        if body is None or self.headers.get_content_type()!="application/json":return self.respond(400)
        try:obj=json.loads(body)
        except (ValueError,UnicodeError):return self.respond(400)
        if self.path=="/api/logout":
            try:self.server.revoke_phone(self.phone_token())
            except (RuntimeError,OSError):return self.json(503,{"error":"trust_storage_unavailable"})
            return self.json(200,{"ok":True},self.session_cookie("",0))
        code=obj.get("code") if isinstance(obj,dict) else None
        if not isinstance(code,str) or not 1<=len(code)<=64:return self.respond(400)
        status,token=self.server.pair(code)
        if status!=200:return self.json(status,{"error":"pairing_failed" if status==401 else "try_later"})
        return self.json(200,{"ok":True},self.session_cookie(token))
    def do_PUT(self):self.respond(405)
    def do_DELETE(self):self.respond(405)
    def do_OPTIONS(self):self.respond(405)

def assets(path):
    result={}
    for url,(file,mime) in ASSETS.items():
        p=ordinary(path/file)
        if p.stat().st_size>256000:raise RuntimeError("Oversized mobile asset.")
        result[url]=(p.read_bytes(),mime)
    for size in (192,512):result["/icon-"+str(size)+".png"]=(icon(size),"image/png")
    return result

class Companion:
    def __init__(self,directory):
        self.feed=Feed();self.directory=Path(directory).resolve()
        self.stop=threading.Event();self.thread=None;self.server=None;self.info=None;self.dialog=None
        self.message="Starting private mobile access..."
    def start(self):
        if os.name!="nt" or os.environ.get("GITHUB_ACTIONS"):return
        if self.thread and self.thread.is_alive():return
        self.thread=threading.Thread(target=self.run,name="GitMonitorMobile",daemon=True)
        self.thread.start()
    def run(self):
        try:
            ip,network=lan()
            if self.stop.is_set():return
            context,ca=certificate(self.directory,ip)
            web=assets(Path(__file__).resolve().parent/"mobile_web")
            trust_dir=self.directory/"trusted-phone"
            trust=open_phone_trust(trust_dir)
            if self.stop.is_set():return
            self.server=LocalServer(ip,PORT,network,context,self.feed,web,trust)
            self.info={"url":"https://"+ip+":"+str(PORT)+"/","certificate":str(ca),
                       "fingerprint":hashlib.sha256(ca.read_bytes()).hexdigest().upper()}
            self.message="Private LAN mobile access is running."
            while not self.stop.is_set():self.server.handle_request()
        except (RuntimeError,OSError,ValueError,subprocess.SubprocessError,ImportError) as exc:
            # Controlled local diagnostics only. Never print codes, keys,
            # GitHub data or raw child-process output.
            self.message=("Mobile setup unavailable: "+str(exc) if isinstance(exc,RuntimeError)
                          else "Mobile setup unavailable ("+type(exc).__name__+").")
        finally:
            if self.server:self.server.server_close()
            self.server=None
    def publish(self,result):
        try:self.feed.publish(result)
        except Exception:self.feed.publish(None)

    def clear(self):
        self.feed.clear()

    def close(self):
        self.stop.set()
        if self.server:self.server.cancel_pairing()
        if self.thread and self.thread.is_alive():self.thread.join(1)
    def show(self,root):
        import tkinter as tk
        from tkinter import messagebox
        self.start()
        if not self.info or self.server is None:
            messagebox.showinfo("Git Monitor · Phone access",self.message+" Reopen Phone access to see pairing details.",parent=root);return
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift();return
        win=self.dialog=tk.Toplevel(root);win.title("Git Monitor · Phone access")
        win.configure(bg="#170a28")
        win.transient(root)
        win.attributes("-topmost",True)
        frame=tk.Frame(win,bg="#170a28");frame.pack(padx=16,pady=14)
        def label(s):tk.Label(frame,text=s,bg="#170a28",fg="#ffffff",justify="left",wraplength=470).pack(anchor="w",pady=3)
        label("Same home Wi-Fi · local HTTPS · read-only")
        label("1. Copy ONLY phone-ca.cer to your phone using a trusted transfer such as USB. Install it as a CA certificate in Android Security settings. Do not transfer the server key.")
        label("2. Open this HTTPS address on your phone. Do not bypass certificate warnings. Start pairing below; the code expires after two minutes or one use. Closing this window cancels pairing.")
        server=self.server
        code,remembered=server.pairing_state()
        code_var=tk.StringVar(value=code)
        trust_var=tk.StringVar(value="Phone remembered" if remembered else "No phone paired")
        tk.Label(frame,textvariable=trust_var,bg="#170a28",fg="#b8f27a",justify="left").pack(anchor="w",pady=3)
        for key,value in (("Address",self.info["url"]),("Pairing code",code_var),("Public CA file",self.info["certificate"]),("CA SHA-256",self.info["fingerprint"])):
            label(key)
            var=value if isinstance(value,tk.StringVar) else tk.StringVar(value=value)
            e=tk.Entry(frame,width=64,fg="#ffffff",bg="#482960",textvariable=var);e.configure(state="readonly",readonlybackground="#482960");e.pack(fill="x",pady=2)
            def copy(v=var):root.clipboard_clear();root.clipboard_append(v.get())
            tk.Button(frame,text="Copy "+key,command=copy,bg="#482960",fg="#ffffff").pack(anchor="w",pady=2)
        def begin():
            if self.server is server:code_var.set(server.begin_pairing())
        tk.Button(frame,text="Start 2-minute pairing",command=begin,bg="#482960",fg="#ffffff").pack(anchor="w",pady=4)
        def update():
            if not win.winfo_exists() or self.server is not server:return
            code,remembered=server.pairing_state()
            code_var.set(code);trust_var.set("Phone remembered" if remembered else "No phone paired")
            win.after(1000,update)
        def forget():
            if not messagebox.askyesno("Forget phone?","The current phone will lose access and must pair again.",parent=win):return
            try:server.revoke_phone()
            except (RuntimeError,OSError):
                messagebox.showerror("Phone access","Could not revoke the saved phone. Access has not changed.",parent=win)
        tk.Button(frame,text="Forget paired phone",command=forget,bg="#482960",fg="#ffffff").pack(anchor="w",pady=4)
        update()
        label("3. Enter the active code on your phone. Pair once. Your phone stays remembered across normal monitor restarts. Use your browser's home-screen option to save Git Monitor. A new pairing replaces the old phone. If the LAN address changes, install the new CA and pair at the new address.")
        label("If unreachable, check the private Windows firewall/network permission. No port forwarding is needed.")
        def close():
            server.cancel_pairing();self.dialog=None;win.destroy()
        win.protocol("WM_DELETE_WINDOW",close)
        win.bind("<Escape>",lambda event:close())
        tk.Button(frame,text="Close",command=close,bg="#482960",fg="#ffffff").pack(anchor="e",pady=4)
