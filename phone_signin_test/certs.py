# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The shop certificate authority and the laptop's certificate (PHONE_SIGNIN_PLAN.md).

The phones trust the authority once (installed as a CA certificate). It may only vouch
for the shop's own names (X.509 name constraints), so even if its key were copied it
could not fake any other website on the boss's phone. The laptop's certificate names
every candidate name, so a different one can be tried at the shop without installing
again; it starts a few days in the past, in case the clocks differ, and is made again
before it runs out.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_DAYS = 3650
LAPTOP_DAYS = 397  # what browsers accept for a site certificate
BACKDATE = timedelta(days=3)  # valid from 3 days ago: the phones' clocks may differ
RENEW_BEFORE = timedelta(days=30)

CA_KEY, CA_CERT = "shop-ca-key.pem", "shop-ca.pem"
LAPTOP_KEY, LAPTOP_CERT = "laptop-key.pem", "laptop.pem"


@dataclass(frozen=True)
class Certs:
    ca: x509.Certificate
    laptop: x509.Certificate
    laptop_chain: Path  # the laptop's certificate then the authority's, for the server
    laptop_key: Path

    @property
    def ca_der(self) -> bytes:
        """The authority as the phone downloads it (shop-ca.crt)."""
        return self.ca.public_bytes(serialization.Encoding.DER)

    @property
    def fingerprint(self) -> str:
        """SHA-256 of the authority, as AB:CD:…, to compare with what the phone shows."""
        digest = hashlib.sha256(self.ca_der).hexdigest().upper()
        return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))

    @property
    def names(self) -> list[str]:
        """The names the authority may vouch for."""
        constraints = self.ca.extensions.get_extension_for_class(x509.NameConstraints).value
        return [name.value for name in constraints.permitted_subtrees or []]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    data = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    path.write_bytes(data)
    try:
        os.chmod(path, 0o600)  # only this user
    except OSError:
        pass


def _read_key(path: Path) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def _read_cert(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def make_ca(folder: Path, names: list[str], now: datetime | None = None) -> x509.Certificate:
    """A new authority for exactly `names` (the phones must then install it again)."""
    now = now or _now()
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Pawn shop"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Pawn shop phone sign-in"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now + timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.NameConstraints(permitted_subtrees=[x509.DNSName(name) for name in names], excluded_subtrees=None),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_key(folder / CA_KEY, key)
    (folder / CA_CERT).write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    for name in (LAPTOP_KEY, LAPTOP_CERT):  # made again for the new authority
        (folder / name).unlink(missing_ok=True)
    return cert


def make_laptop(folder: Path, names: list[str], now: datetime | None = None) -> x509.Certificate:
    """The laptop's certificate for `names`, signed by the authority."""
    now = now or _now()
    ca_key, ca = _read_key(folder / CA_KEY), _read_cert(folder / CA_CERT)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now + timedelta(days=LAPTOP_DAYS))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name) for name in names]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_key(folder / LAPTOP_KEY, key)
    pem = cert.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM)
    (folder / LAPTOP_CERT).write_bytes(pem)
    return cert


def ensure(folder: Path, names: list[str], now: datetime | None = None) -> Certs:
    """The certificates for `names`, made or made again only when needed: a new authority
    only if a name is not one it may vouch for; a new laptop certificate if its names
    differ or it runs out within 30 days."""
    now = now or _now()
    names = [name.lower() for name in names]
    ca = _read_cert(folder / CA_CERT) if (folder / CA_CERT).exists() and (folder / CA_KEY).exists() else None
    if ca is not None:
        allowed = {n.value for n in ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees}
        if not set(names) <= allowed or ca.not_valid_after_utc - now < RENEW_BEFORE:
            ca = None
    if ca is None:
        ca = make_ca(folder, names, now)
    laptop = _read_cert(folder / LAPTOP_CERT) if (folder / LAPTOP_CERT).exists() else None
    if laptop is not None:
        shown = set(laptop.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
            x509.DNSName
        ))
        if shown != set(names) or laptop.not_valid_after_utc - now < RENEW_BEFORE or laptop.issuer != ca.subject:
            laptop = None
    if laptop is None:
        laptop = make_laptop(folder, names, now)
    return Certs(ca, laptop, folder / LAPTOP_CERT, folder / LAPTOP_KEY)
