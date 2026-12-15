"""Generate the local staging CA and TLS leaf certificates for Phase 3.

Outputs (under certs/ by default, git-ignored):
    ca.crt, ca.key            root CA (key encrypted with the phase 3 passphrase)
    edge.crt, edge.key        HTTPS edge certificate (localhost / 127.0.0.1 / ::1)
    sqlserver.crt, .key       SQL Server certificate (sqlserver / localhost / 127.0.0.1)
    ca-bundle.crt             system CA bundle + staging CA (for ODBC/Python trust)
    metadata.json             public metadata (serials, SANs, fingerprints, validity)

Private key material is never printed. The script refuses to overwrite an
existing certificates directory unless --force is supplied.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env.staging.phase3"


def read_passphrase() -> str:
    if not ENV_FILE.exists():
        raise SystemExit(
            "Missing .env.staging.phase3. Run scripts/apply_phase3_secrets.ps1 first."
        )
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("STAGING_CA_KEY_PASSPHRASE="):
            value = line.split("=", 1)[1].strip()
            if len(value) >= 16:
                return value
    raise SystemExit("STAGING_CA_KEY_PASSPHRASE missing or too short.")


def write_private_key(path: Path, key: rsa.RSAPrivateKey, passphrase: bytes | None) -> None:
    if passphrase:
        encryption = serialization.BestAvailableEncryption(passphrase)
    else:
        encryption = serialization.NoEncryption()
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=encryption,
        )
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def write_certificate(path: Path, cert: x509.Certificate) -> None:
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass


def build_leaf(
    *,
    common_name: str,
    san: list[x509.GeneralName],
    ca_cert: x509.Certificate,
    ca_key: rsa.RSAPrivateKey,
    days: int,
) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    now = datetime.now(timezone.utc)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ProofChain AI Staging"),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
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
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    return key, cert


def verify_leaf(cert: x509.Certificate, ca_cert: x509.Certificate) -> None:
    if cert.issuer != ca_cert.subject:
        raise SystemExit("Leaf issuer does not match the CA subject.")
    ca_cert.public_key().verify(
        cert.signature,
        cert.tbs_certificate_bytes,
        padding.PKCS1v15(),
        cert.signature_hash_algorithm,
    )


def build_ca_bundle(ca_cert: x509.Certificate) -> bytes:
    try:
        import certifi

        base = Path(certifi.where()).read_bytes()
    except Exception:
        base = b""
    ca_pem = ca_cert.public_bytes(serialization.Encoding.PEM)
    if ca_pem in base:
        return base
    if base and not base.endswith(b"\n"):
        base += b"\n"
    return base + ca_pem


def fingerprint(cert: x509.Certificate) -> str:
    return cert.fingerprint(hashes.SHA256()).hex()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate staging TLS certificates.")
    parser.add_argument("--out", default=str(ROOT / "certs"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing certs directory.")
    args = parser.parse_args()

    out = Path(args.out)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"REFUSED: {out} already contains files. Use --force only to rotate certificates.")
        return 2
    out.mkdir(parents=True, exist_ok=True)

    passphrase = read_passphrase().encode("utf-8")
    now = datetime.now(timezone.utc)

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    ca_subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ProofChain AI Staging"),
            x509.NameAttribute(NameOID.COMMON_NAME, "ProofChain Staging Root CA"),
        ]
    )
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_subject)
        .issuer_name(ca_subject)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1825))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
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

    edge_key, edge_cert = build_leaf(
        common_name="proofchain-staging-edge",
        san=[
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            x509.IPAddress(ipaddress.ip_address("::1")),
        ],
        ca_cert=ca_cert,
        ca_key=ca_key,
        days=397,
    )
    sql_key, sql_cert = build_leaf(
        common_name="sqlserver",
        san=[
            x509.DNSName("sqlserver"),
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        ],
        ca_cert=ca_cert,
        ca_key=ca_key,
        days=397,
    )

    for leaf in (edge_cert, sql_cert):
        verify_leaf(leaf, ca_cert)

    write_private_key(out / "ca.key", ca_key, passphrase)
    write_certificate(out / "ca.crt", ca_cert)
    write_private_key(out / "edge.key", edge_key, None)
    write_certificate(out / "edge.crt", edge_cert)
    write_private_key(out / "sqlserver.key", sql_key, None)
    write_certificate(out / "sqlserver.crt", sql_cert)
    (out / "ca-bundle.crt").write_bytes(build_ca_bundle(ca_cert))

    metadata = {
        "generated_at": now.isoformat(),
        "ca": {
            "subject": ca_cert.subject.rfc4514_string(),
            "not_after": ca_cert.not_valid_after_utc.isoformat(),
            "sha256": fingerprint(ca_cert),
        },
        "edge": {
            "subject": edge_cert.subject.rfc4514_string(),
            "san": ["DNS:localhost", "IP:127.0.0.1", "IP:::1"],
            "not_after": edge_cert.not_valid_after_utc.isoformat(),
            "sha256": fingerprint(edge_cert),
        },
        "sqlserver": {
            "subject": sql_cert.subject.rfc4514_string(),
            "san": ["DNS:sqlserver", "DNS:localhost", "IP:127.0.0.1"],
            "not_after": sql_cert.not_valid_after_utc.isoformat(),
            "sha256": fingerprint(sql_cert),
        },
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    print(f"WROTE: {out}")
    for name in ("ca.crt", "edge.crt", "sqlserver.crt", "ca-bundle.crt", "metadata.json"):
        print(f"  {name}")
    print("Keys written with restricted permissions; values are not displayed.")
    print("CHAIN_VERIFY=OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
