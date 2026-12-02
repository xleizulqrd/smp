"""
LAN IP discovery & automatic self-signed TLS certificate generator (SAN)
so mobile browsers on the same Wi-Fi/hotspot can access microphone & WebRTC over HTTPS.
"""

import os
import ipaddress
import socket
from datetime import datetime, timedelta, timezone
from typing import List, Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


CERT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "certs")
CERT_FILE = os.path.join(CERT_DIR, "cert.pem")
KEY_FILE = os.path.join(CERT_DIR, "key.pem")


def _ip_priority(ip: str) -> int:
    """Чем меньше число, тем выше приоритет реального Wi-Fi / мобильной точки доступа."""
    if ip.startswith("172.20."):  # iPhone USB/Wi-Fi hotspot
        return 0
    if ip.startswith("192.168.") and not ip.startswith("192.168.56."):
        return 1
    if ip.startswith("10."):
        return 2
    if ip.startswith("172."):
        return 4  # Часто WSL / Docker / Hyper-V
    return 5


def get_lan_ips() -> List[str]:
    """Возвращает реальные локальные IPv4-адреса ноутбука с приоритетом Wi-Fi / Hotspot."""
    ips: List[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.3)
        s.connect(("8.8.8.8", 80))
        primary = s.getsockname()[0]
        s.close()
        if primary and not primary.startswith("127.") and primary not in ips:
            ips.append(primary)
    except Exception:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if (
                ip
                and not ip.startswith("127.")
                and not ip.startswith("169.254.")
                and not ip.startswith("192.168.56.")
                and ip not in ips
            ):
                ips.append(ip)
    except Exception:
        pass

    ips.sort(key=_ip_priority)
    return ips


def ensure_local_tls_cert() -> Tuple[str, str]:
    """Генерирует или обновляет самоподписанный TLS-сертификат со всеми текущими LAN IP."""
    os.makedirs(CERT_DIR, exist_ok=True)
    lan_ips = get_lan_ips()

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, lan_ips[0] if lan_ips else "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "AIS SMP-103 Local Call"),
    ])

    san_entries: List[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    for ip_str in lan_ips:
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(key, hashes.SHA256())
    )

    with open(KEY_FILE, "wb") as f:
        f.write(
            key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
    with open(CERT_FILE, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))

    return CERT_FILE, KEY_FILE
