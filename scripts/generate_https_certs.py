from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ipaddress
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from typing import List

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CERTS_DIR = PROJECT_ROOT / "certs"
PUBLIC_CA_DEST = PROJECT_ROOT / "frontend" / "public" / "desenhovivo-ca.crt"


def detect_local_ipv4_addresses() -> List[str]:
    ips: List[str] = []

    # 1. Detecta o IP da interface de rede local principal
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            primary_ip = sock.getsockname()[0]
            if primary_ip and not primary_ip.startswith("127."):
                ips.append(primary_ip)
    except Exception:
        pass

    # 2. Interfaces retornadas pelo hostname do sistema operacional
    try:
        _, _, host_ips = socket.gethostbyname_ex(socket.gethostname())
        for ip in host_ips:
            if ip not in ips and not ip.startswith("169.254.") and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass

    # 3. No Windows, lê ipconfig para garantir todas as interfaces Ethernet/Wi-Fi ativas
    if os.name == "nt":
        try:
            out = subprocess.check_output(["ipconfig"], text=True, errors="ignore")
            for match in re.findall(r"IPv4[^:]*:\s*(\d+\.\d+\.\d+\.\d+)", out):
                if match not in ips and not match.startswith("169.254.") and not match.startswith("127."):
                    ips.append(match)
        except Exception:
            pass

    ips.append("127.0.0.1")

    valid_ips: List[str] = []
    for candidate in ips:
        try:
            ipaddress.IPv4Address(candidate)
            if candidate not in valid_ips:
                valid_ips.append(candidate)
        except ValueError:
            continue
    return valid_ips


def _load_or_create_ca(ca_key_path: Path, ca_crt_path: Path):
    if ca_key_path.is_file() and ca_crt_path.is_file():
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_crt_path.read_bytes())
        return ca_key, ca_cert

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Desenho Vivo AR"),
            x509.NameAttribute(NameOID.COMMON_NAME, "Desenho Vivo AR Local Root CA"),
        ]
    )
    now = datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1825))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    ca_key_path.write_bytes(
        ca_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    ca_crt_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    return ca_key, ca_cert


def generate_certificates(extra_ips: List[str]) -> dict:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)

    all_ips = detect_local_ipv4_addresses()
    for ip in reversed(extra_ips):
        try:
            ipaddress.IPv4Address(ip)
            if ip in all_ips:
                all_ips.remove(ip)
            all_ips.insert(0, ip)
        except ValueError:
            pass

    primary_lan_ip = next((ip for ip in all_ips if ip != "127.0.0.1"), "127.0.0.1")

    ca_key_path = CERTS_DIR / "desenhovivo-ca.key"
    ca_crt_path = CERTS_DIR / "desenhovivo-ca.crt"
    server_key_path = CERTS_DIR / "server.key"
    server_crt_path = CERTS_DIR / "server.crt"

    ca_key, ca_cert = _load_or_create_ca(ca_key_path, ca_crt_path)

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "BR"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Desenho Vivo AR"),
            x509.NameAttribute(NameOID.COMMON_NAME, primary_lan_ip),
        ]
    )

    san_entries: List[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName("desenhovivo.local"),
    ]
    for ip_str in all_ips:
        san_entries.append(x509.IPAddress(ipaddress.IPv4Address(ip_str)))

    now = datetime.now(timezone.utc)
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(server_subject)
        .issuer_name(ca_cert.subject)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=825))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    server_key_path.write_bytes(
        server_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    server_crt_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))

    # Copia apenas o certificado público da CA para download opcional no celular
    if PUBLIC_CA_DEST.parent.is_dir():
        shutil.copyfile(ca_crt_path, PUBLIC_CA_DEST)

    return {
        "primary_ip": primary_lan_ip,
        "all_ips": all_ips,
        "server_crt": str(server_crt_path),
        "server_key": str(server_key_path),
        "ca_crt": str(ca_crt_path),
    }


if __name__ == "__main__":
    user_ips = [arg.strip() for arg in sys.argv[1:] if arg.strip()]
    info = generate_certificates(user_ips)
    print(f"[HTTPS] Certificados TLS gerados em: {CERTS_DIR}")
    print(f"[HTTPS] IPs locais incluídos no certificado (SAN): {', '.join(info['all_ips'])}")
    print(f"[HTTPS] Acesse pelo navegador do celular: https://{info['primary_ip']}:5173")
