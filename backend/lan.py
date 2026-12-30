"""Explicit foreground Windows LAN entry point. Keep checks separate from binding."""
import argparse
from datetime import datetime, timezone
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys

from cryptography import x509
from cryptography.x509.oid import ExtendedKeyUsageOID
import uvicorn


PRIVATE_RANGES = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def targets(ip, net, host):
    try:
        addr = ipaddress.IPv4Address(ip)
        if not re.fullmatch(r"[0-9.]+/[0-9]{1,2}", net):
            raise ValueError
        allowed = ipaddress.IPv4Network(net, strict=True)
    except ValueError as exc:
        raise ValueError("請填合法 IPv4 和對齊網段起點的 CIDR，例如 192.168.30.0/24。") from exc
    if not any(addr in block for block in PRIVATE_RANGES):
        raise ValueError("只可使用 RFC1918 私有 IPv4。")
    if not any(allowed.subnet_of(block) for block in PRIVATE_RANGES):
        raise ValueError("教職員 CIDR 須完整位於 RFC1918 私有網段。")
    host = host.lower()
    if host and (
        host == "localhost" or host.endswith(".localhost") or len(host) > 253
        or not re.search("[a-z]",host)
        or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",label)
               for label in host.split("."))
    ):
        raise ValueError("主機名稱應為校內 DNS 名稱，請勿加入網址或連接埠。")
    return addr, allowed, host


def check_interface(addr):
    # Never interpolate a user-supplied string into a PowerShell command.
    ps = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    query = r"""
    $ErrorActionPreference='Stop'
    $addresses = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred |
        Where-Object { $_.IPAddress -eq $env:EDU_INTERFACE_CHECK })
    if ($addresses.Count -ne 1) { exit 4 }
    $profiles = @(Get-NetConnectionProfile -InterfaceIndex $addresses[0].InterfaceIndex)
    if ($profiles.Count -ne 1) { exit 5 }
    Write-Output ([string]$profiles[0].NetworkCategory)
    """
    out = subprocess.run(
        [str(ps),"-NoProfile","-NonInteractive","-Command",query],
        env={**os.environ,"EDU_INTERFACE_CHECK":str(addr)}, capture_output=True, timeout=12,
    )
    if out.returncode or out.stdout.strip() not in (b"Private", b"DomainAuthenticated"):
        raise ValueError("請選擇已連接、屬於私人或網域網絡的本機 IPv4 介面。")


def check_certificate(cert, key, addr, host):
    paths = [Path(name).resolve(strict=True) for name in (cert, key)]
    if any(not p.is_file() for p in paths) or paths[0] == paths[1]:
        raise ValueError("請分別提供 PEM 憑證鏈及私鑰檔案。")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        # Disable OpenSSL's interactive password prompt during preflight.
        ctx.load_cert_chain(*paths, password=b"")
        leaf = x509.load_pem_x509_certificate(paths[0].read_bytes())
    except (ssl.SSLError, ValueError) as exc:
        raise ValueError("無法載入 PEM 憑證及私鑰，請確認兩者匹配且私鑰可直接讀取。") from exc
    current = datetime.now(timezone.utc)
    if not leaf.not_valid_before_utc <= current < leaf.not_valid_after_utc:
        raise ValueError("伺服器憑證不在有效期內。")
    try:
        usage = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if ExtendedKeyUsageOID.SERVER_AUTH not in usage:
            raise ValueError("憑證未授權伺服器驗證用途。")
    except x509.ExtensionNotFound:
        pass
    try:
        san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound as exc:
        raise ValueError("憑證缺少 SAN。") from exc
    if host:
        names = {name.lower() for name in san.get_values_for_type(x509.DNSName)}
        if host not in names:
            raise ValueError("憑證 SAN 須明確列出提供的 DNS 主機名稱。")
    elif addr not in san.get_values_for_type(x509.IPAddress):
        raise ValueError("請提供 SAN 列有此 IP 的憑證，或指定憑證所列的校內 DNS 主機名稱。")
    return tuple(map(str, paths))


def local_json(path):
    conn = http.client.HTTPConnection("127.0.0.1", 8790, timeout=4)
    try:
        conn.request("GET", path, headers={"Accept":"application/json"})
        result = conn.getresponse()
        if result.status != 200:
            raise ValueError
        value = json.loads(result.read(8192))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise ValueError("主機本機服務未回應，請先啟動 School.cmd。") from exc
    finally:
        conn.close()


def check_local():
    health = local_json("/api/health")
    if health.get("app") != "edu-local" or health.get("status") != "ok":
        raise ValueError("8790 上的本機服務不符，請核對。")
    if health.get("registration") != 1:
        raise ValueError("本機服務版本不符，請先停止舊服務再用 School.cmd 重新啟動。")
    state = local_json("/api/auth/me")
    if state.get("school") is not True:
        raise ValueError("請先在主機停止試排站，再用 School.cmd 開啟正式校務庫。")
    if state.get("setup") is not False or state.get("lan") is not False:
        raise ValueError("請先在 http://127.0.0.1:8790 完成本機管理員設定。")


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("ip","allow-net","cert","key"):
        parser.add_argument("--"+option,required=True)
    parser.add_argument("--host",default="")
    parser.add_argument("--check-only",action="store_true")
    args = parser.parse_args(argv)
    addr, allowed, host = targets(args.ip,args.allow_net,args.host)
    check_interface(addr)
    cert,key = check_certificate(args.cert,args.key,addr,host)
    check_local()
    print(f"校內入口 https://{host or addr}:8791/　允許來源 {allowed}", flush=True)
    if args.check_only:
        print("啟動檢查通過。未開啟監聽，請另外確認手機信任憑證鏈。")
        return
    # main.py and auth.py pick up the mode when imported by Uvicorn.
    if "main" in sys.modules or "auth" in sys.modules:
        raise ValueError("請在獨立程序中啟動校內服務。")
    os.environ.update(EDU_LAN_IP=str(addr), EDU_ALLOW_NET=str(allowed), EDU_DB="edu_school")
    os.environ.pop("EDU_HOST", None)
    if host:
        os.environ["EDU_HOST"]=host
    print("按 Ctrl+C 停止校內服務。", flush=True)
    uvicorn.run("main:app", host=str(addr), port=8791, proxy_headers=False,
                ssl_keyfile=key, ssl_certfile=cert, access_log=False, workers=1)


if __name__ == "__main__":
    try:
        run()
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"未能啟動校內 HTTPS。{exc}")
    except KeyboardInterrupt:
        pass
