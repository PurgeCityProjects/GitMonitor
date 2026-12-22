"""Ephemeral RSA/X.509 issuance using Windows CNG (bcrypt.dll).
No third-party runtime, certificate store modification, persisted CA key,
network access or custom RSA implementation. ASN.1 is limited to the fixed
local CA and IPv4 TLS server certificate profiles; OpenSSL verifies them in
the HTTPS integration test.
"""
from contextlib import contextmanager
import base64
import ctypes as C
import datetime as dt
import hashlib
import ipaddress
import os
import secrets
import struct
import textwrap

ULONG=C.c_ulong
HANDLE=C.c_void_p
PU=C.POINTER(ULONG)
PH=C.POINTER(HANDLE)
P=C.c_void_p
W=C.c_wchar_p

class Padding(C.Structure):
    _fields_=[("algorithm",W)]

def native():
    if os.name!="nt":raise RuntimeError("Windows CNG is unavailable.")
    lib=C.WinDLL("bcrypt.dll",winmode=0x00000800)
    declarations={
      "BCryptOpenAlgorithmProvider":[PH,W,W,ULONG],
      "BCryptCloseAlgorithmProvider":[HANDLE,ULONG],
      "BCryptGenerateKeyPair":[HANDLE,PH,ULONG,ULONG],
      "BCryptFinalizeKeyPair":[HANDLE,ULONG],
      "BCryptDestroyKey":[HANDLE],
      "BCryptExportKey":[HANDLE,HANDLE,W,P,ULONG,PU,ULONG],
      "BCryptSignHash":[HANDLE,P,P,ULONG,P,ULONG,PU,ULONG],
    }
    for name,args in declarations.items():
        f=getattr(lib,name);f.argtypes=args;f.restype=C.c_long
    return lib

def check(status):
    if status<0:raise RuntimeError("Windows CNG operation failed (%08X)."% (status&0xffffffff))

@contextmanager
def rsa(lib,provider):
    key=HANDLE()
    check(lib.BCryptGenerateKeyPair(provider,C.byref(key),2048,0))
    try:
        check(lib.BCryptFinalizeKeyPair(key,0))
        yield key
    finally:lib.BCryptDestroyKey(key)

def export(lib,key,kind):
    count=ULONG()
    check(lib.BCryptExportKey(key,None,kind,None,0,C.byref(count),0))
    if not 24<count.value<=4096:raise RuntimeError("Unexpected CNG key format.")
    out=C.create_string_buffer(count.value)
    check(lib.BCryptExportKey(key,None,kind,out,len(out),C.byref(count),0))
    return out.raw[:count.value]

def parts(blob,full=False):
    magic,bits,ce,cn,cp,cq=struct.unpack_from("<6I",blob)
    if bits!=2048 or cn!=256 or ce not in (3,4) or magic!=(0x33415352 if full else 0x31415352):
        raise RuntimeError("Unexpected CNG RSA key profile.")
    sizes=(ce,cn,cp,cq,cp,cq,cp,cn) if full else (ce,cn)
    if full and (cp!=128 or cq!=128):raise RuntimeError("Unexpected RSA prime sizes.")
    if not full and (cp or cq):raise RuntimeError("Unexpected public RSA blob.")
    if len(blob)!=24+sum(sizes):raise RuntimeError("Truncated CNG key blob.")
    vals=[];offset=24
    for n in sizes:
        vals.append(int.from_bytes(blob[offset:offset+n],"big"));offset+=n
    if vals[0]!=65537 or any(v<=0 for v in vals):raise RuntimeError("Unexpected CNG RSA parameters.")
    return vals

def sign(lib,key,body):
    digest=hashlib.sha256(body).digest()
    padding=Padding("SHA256");src=C.create_string_buffer(digest);count=ULONG()
    check(lib.BCryptSignHash(key,C.byref(padding),src,len(digest),None,0,C.byref(count),2))
    if count.value!=256:raise RuntimeError("Unexpected CNG signature size.")
    out=C.create_string_buffer(count.value)
    check(lib.BCryptSignHash(key,C.byref(padding),src,len(digest),out,len(out),C.byref(count),2))
    if count.value!=256:raise RuntimeError("Unexpected CNG signature size.")
    return out.raw[:count.value]

def tlv(tag,data):
    n=len(data)
    if n<128:ln=bytes([n])
    else:
        b=n.to_bytes((n.bit_length()+7)//8,"big");ln=bytes([0x80|len(b)])+b
    return bytes([tag])+ln+data

def seq(*items):return tlv(0x30,b"".join(items))
def integer(n):
    if n<0:raise ValueError("Positive DER integer expected.")
    raw=n.to_bytes(max(1,(n.bit_length()+7)//8),"big")
    if raw[0]&128:raw=b"\x00"+raw
    return tlv(2,raw)
def oid(value):
    nums=[int(x) for x in value.split(".")]
    chunks=[]
    for n in [40*nums[0]+nums[1],*nums[2:]]:
        b=[n&127];n>>=7
        while n:b.append(128|(n&127));n>>=7
        chunks.extend(reversed(b))
    return tlv(6,bytes(chunks))
def boolean(value):return tlv(1,b"\xff" if value else b"\x00")
def octet(data):return tlv(4,data)
def bit(data,unused=0):return tlv(3,bytes([unused])+data)
def algorithm(value):return seq(oid(value),b"\x05\x00")
def name(value):return seq(tlv(0x31,seq(oid("2.5.4.3"),tlv(0x0c,value.encode("utf-8")))))
def utc(value):
    if not 1950<=value.year<2050:raise RuntimeError("Certificate time out of profile.")
    return tlv(0x17,value.strftime("%y%m%d%H%M%SZ").encode("ascii"))
def extension(value,data,critical=False):
    return seq(oid(value),*([boolean(True)] if critical else []),octet(data))
def public(lib,key):
    e,n=parts(export(lib,key,"RSAPUBLICBLOB"))
    raw=seq(integer(n),integer(e))
    return seq(algorithm("1.2.840.113549.1.1.1"),bit(raw)),hashlib.sha1(raw).digest()

def certificate(lib,signer,subject,issuer,spki,subject_id,issuer_id,now,days,ip=None):
    ca=ip is None
    sigalg=algorithm("1.2.840.113549.1.1.11")
    extensions=[
        extension("2.5.29.19",seq(boolean(True),integer(0)) if ca else seq(),True),
        extension("2.5.29.15",bit(b"\x06",1) if ca else bit(b"\xa0",5),True),
        extension("2.5.29.14",octet(subject_id)),
        extension("2.5.29.35",seq(tlv(0x80,issuer_id))),
    ]
    if not ca:
        extensions.extend([extension("2.5.29.17",seq(tlv(0x87,ip.packed))),
                           extension("2.5.29.37",seq(oid("1.3.6.1.5.5.7.3.1")))])
    serial=secrets.randbits(127)|1
    body=seq(tlv(0xa0,integer(2)),integer(serial),sigalg,issuer,
             seq(utc(now-dt.timedelta(minutes=5)),utc(now+dt.timedelta(days=days))),
             subject,spki,tlv(0xa3,seq(*extensions)))
    return seq(body,sigalg,bit(sign(lib,signer,body)))

def pem(kind,raw):
    return ("-----BEGIN "+kind+"-----\n"+
            "\n".join(textwrap.wrap(base64.b64encode(raw).decode("ascii"),64))+
            "\n-----END "+kind+"-----\n").encode("ascii")

def generate(folder,address):
    ip=ipaddress.IPv4Address(address)
    lib=native();provider=HANDLE()
    check(lib.BCryptOpenAlgorithmProvider(C.byref(provider),"RSA",None,0))
    try:
        with rsa(lib,provider) as root,rsa(lib,provider) as leaf:
            now=dt.datetime.now(dt.timezone.utc)
            rootname=name("Git Monitor Local CA "+secrets.token_hex(3))
            leafname=name(str(ip))
            rootpub,rootid=public(lib,root)
            leafpub,leafid=public(lib,leaf)
            ca=certificate(lib,root,rootname,rootname,rootpub,rootid,rootid,now,370)
            server=certificate(lib,root,leafname,rootname,leafpub,leafid,rootid,now,365,ip)
            e,n,p,q,dp,dq,iq,d=parts(export(lib,leaf,"RSAFULLPRIVATEBLOB"),True)
            # Native CNG performs key generation/signing; encode its private
            # parameters in standard PKCS#1 for Python's TLS library.
            key=seq(*(integer(x) for x in (0,n,e,d,p,q,dp,dq,iq)))
            (folder/"phone-ca.cer").write_bytes(ca)
            (folder/"chain.pem").write_bytes(pem("CERTIFICATE",server)+pem("CERTIFICATE",ca))
            (folder/"server-key.pem").write_bytes(pem("RSA PRIVATE KEY",key))
    finally:lib.BCryptCloseAlgorithmProvider(provider,0)
