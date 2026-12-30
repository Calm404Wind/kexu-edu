"""Offline LAN preflight tests. No sockets or firewall changes."""
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import pytest

import lan

IP = "192.168.30.10"
NET = "192.168.30.0/24"
HOST = "edu.school.example"


@pytest.mark.parametrize("ip,net,host",[
    ("127.0.0.1",NET,""), ("0.0.0.0",NET,""), ("169.254.2.1",NET,""),
    ("100.64.2.1",NET,""), ("::1",NET,""), (IP,"0.0.0.0/0",""),
    (IP,"10.0.0.0/7",""), (IP,"192.168.30.27/24",""), (IP,"10.0.1.1",""),
    (IP,NET,"https://edu.example"), (IP,NET,"*.local"), (IP,NET,"localhost"),
    (IP,NET,"edu.example:8791"), (IP,NET,"127.0.0.1"),
])
def test_invalid_targets(ip,net,host):
    with pytest.raises(ValueError):
        lan.targets(ip,net,host)


def test_interface_and_scope(monkeypatch):
    addr,net,host = lan.targets(IP, "172.31.12.0/24", HOST.upper())
    assert str(addr)==IP and str(net)=="172.31.12.0/24" and host==HOST
    monkeypatch.setenv("SystemRoot", "C:/Windows")
    for category in (b"Private", b"DomainAuthenticated", b"Public", b""):
        def simulate(command, **kwargs):
            assert "Get-NetConnectionProfile" in command[-1] and IP not in command[-1]
            assert kwargs["env"]["EDU_INTERFACE_CHECK"]==IP
            return SimpleNamespace(returncode=0, stdout=category+b"\r\n")
        monkeypatch.setattr(lan.subprocess, "run", simulate)
        if category in (b"Public", b""):
            with pytest.raises(ValueError):
                lan.check_interface(addr)
        else:
            lan.check_interface(addr)


def test_setup(monkeypatch):
    state = {"setup":True, "lan":False, "school":True}
    def fake(path):
        return {"app":"edu-local","status":"ok","registration":1} if path=="/api/health" else state
    monkeypatch.setattr(lan,"local_json",fake)
    for invalid in (True,None,0,"false"):
        state["setup"]=invalid
        with pytest.raises(ValueError):
            lan.check_local()
    state.update(setup=False)
    lan.check_local()
    state.update(school=False)
    with pytest.raises(ValueError):
        lan.check_local()
    state.update(lan=True,school=True)
    with pytest.raises(ValueError):
        lan.check_local()


def pair(path,offset=0):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])
    now = datetime.now(timezone.utc)+timedelta(days=offset)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(hours=1)).not_valid_after(now+timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([
                x509.DNSName(HOST),x509.IPAddress(IPv4Address(IP))]),critical=False)
            .sign(key,hashes.SHA256()))
    pem = serialization.Encoding.PEM
    certfile = path / f"cert{offset}.pem"
    keyfile = path / f"key{offset}.pem"
    certfile.write_bytes(cert.public_bytes(pem))
    keyfile.write_bytes(key.private_bytes(pem,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    return str(certfile),str(keyfile)


@pytest.fixture
def cert_folder():
    with TemporaryDirectory(prefix="edu-lan-pair-") as directory:
        yield Path(directory)


def test_certificates(cert_folder):
    tmp_path = cert_folder
    cert,key = pair(tmp_path)
    old,other = pair(tmp_path, -1)
    addr = IPv4Address(IP)
    for host in (HOST,""):
        assert lan.check_certificate(cert,key,addr,host)==(cert,key)
    with pytest.raises(ValueError,match="匹配"):
        lan.check_certificate(cert,other,addr,HOST)
    with pytest.raises(ValueError,match="有效期"):
        lan.check_certificate(old,other,addr,HOST)
    with pytest.raises(ValueError,match="DNS"):
        lan.check_certificate(cert,key,addr,"wrong.school.example")
    with pytest.raises(ValueError,match="SAN"):
        lan.check_certificate(cert,key,IPv4Address("192.168.30.11"),"")


def test_launcher(monkeypatch,cert_folder):
    cert,key = pair(cert_folder)
    args=["--ip",IP,"--allow-net",NET,"--cert",cert,"--key",key]
    calls=[]
    def server(app, **options):
        calls.append((app,options))
    for module in ("main","auth"):
        monkeypatch.delitem(lan.sys.modules,module,raising=False)
    for key_name in ("EDU_LAN_IP","EDU_ALLOW_NET","EDU_HOST","EDU_DB"):
        monkeypatch.setenv(key_name,"inherited")
    monkeypatch.setattr(lan,"check_interface",lambda addr:None)
    monkeypatch.setattr(lan,"check_local",lambda:None)
    monkeypatch.setattr(lan.uvicorn,"run",server)
    lan.run(args+["--check-only"])
    assert not calls
    lan.run(args)
    assert "EDU_HOST" not in lan.os.environ
    lan.run(args+["--host",HOST])
    assert lan.os.environ["EDU_DB"]=="edu_school"
    assert lan.os.environ["EDU_LAN_IP"]==IP
    assert lan.os.environ["EDU_ALLOW_NET"]==NET
    assert lan.os.environ["EDU_HOST"]==HOST
    app, opts = calls[-1]
    assert app=="main:app" and opts["host"]==IP and opts["port"]==8791
    assert not opts["proxy_headers"] and opts["ssl_certfile"]==cert and opts["ssl_keyfile"]==key
    assert len(calls)==2
