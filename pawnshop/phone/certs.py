# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The laptop's key and certificate for the phone link (spec 6.12, PHONE_APP_PLAN.md).

The Boss OK app trusts the laptop only by its key's pin, carried in Admin's QR code: no
certificate authority, no name, no address. So the key is made once and kept (a backup
carries it to a new laptop), and the certificate is the laptop's own (self-signed). It
starts a few days in the past, in case the clocks differ, and is made again with the
same key before it runs out: the pin stays, and the app keeps trusting it.

Where the PEM texts are kept is the caller's (`load` and `save`): the app keeps them in
its database, so every backup carries them.
"""
from __future__ import annotations

import base64
import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

LAPTOP_DAYS = 397
BACKDATE = timedelta(days=3)  # valid from 3 days ago: the phones' clocks may differ
RENEW_BEFORE = timedelta(days=30)
NAME = "Pawn shop laptop"

LAPTOP_KEY, LAPTOP_CERT = "laptop_key", "laptop"


@dataclass(frozen=True)
class Certs:
    laptop: x509.Certificate
    key_pem: bytes  # the laptop's key

    @property
    def laptop_pin(self) -> str:
        """What the Boss OK app checks: base64url SHA-256 of the laptop's public key (its
        SubjectPublicKeyInfo), the same for every certificate made for that key."""
        return key_pin(self.laptop.public_key())

    def write(self, folder: Path) -> tuple[Path, Path]:
        """The laptop's certificate and key as files, for the HTTPS server (only this user may read the key)."""
        folder.mkdir(parents=True, exist_ok=True)
        cert, key = folder / "laptop.pem", folder / "laptop-key.pem"
        cert.write_bytes(_pem(self.laptop))
        key.write_bytes(self.key_pem)
        try:
            os.chmod(key, 0o600)
        except OSError:
            pass
        return cert, key


def key_pin(public_key: ec.EllipticCurvePublicKey) -> str:
    spki = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(spki).digest()).rstrip(b"=").decode()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def make_laptop(key: ec.EllipticCurvePrivateKey, now: datetime) -> x509.Certificate:
    """The laptop's own certificate for `key`."""
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAME)])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now + timedelta(days=LAPTOP_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )


def _usable(cert: x509.Certificate, key: ec.EllipticCurvePrivateKey, now: datetime) -> bool:
    """The laptop's own, for this key, and not running out within 30 days."""
    return (cert.issuer == cert.subject and key_pin(cert.public_key()) == key_pin(key.public_key())
            and cert.not_valid_after_utc - now >= RENEW_BEFORE)


def ensure(load: Callable[[str], str | None], save: Callable[[str, str], None], now: datetime | None = None) -> Certs:
    """The laptop's key (made once, then kept) and its certificate, made again only when
    needed: none yet, another key's, one an authority made (before B5), or running out."""
    now = now or _now()
    key_text = load(LAPTOP_KEY)
    if key_text:
        key = serialization.load_pem_private_key(key_text.encode(), password=None)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        key_text = _key_pem(key).decode()
        save(LAPTOP_KEY, key_text)
    cert_text = load(LAPTOP_CERT)
    cert = x509.load_pem_x509_certificate(cert_text.encode()) if cert_text else None
    if cert is None or not _usable(cert, key, now):
        cert = make_laptop(key, now)
        save(LAPTOP_CERT, _pem(cert).decode())
    return Certs(cert, key_text.encode())
