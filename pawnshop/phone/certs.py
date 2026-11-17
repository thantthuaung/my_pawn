# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The shop certificate authority and the laptop's certificate (PHONE_SIGNIN_PLAN.md).

The phones trust the authority once (installed as a CA certificate). It may only vouch
for the shop's own names and the laptop's own fixed address (X.509 name constraints),
so even if its key were copied it could not fake any other website on the boss's
phone. The laptop's certificate carries every one of those names and the address, so
switching between them needs nothing new on the phones; it starts a few days in the
past, in case the clocks differ, and is made again before it runs out.

The laptop's key stays when its certificate is made again (renewed, a new name or
address, a new authority): the Boss OK app trusts the laptop by that key's pin, carried
in Admin's QR code (PHONE_APP_PLAN.md), so it keeps trusting it.

Where the four PEM texts are kept is the caller's (`load` and `save`): the app keeps
them in its database, so every backup carries them; the test program in its folder.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import os
from collections.abc import Callable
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

CA_KEY, CA_CERT, LAPTOP_KEY, LAPTOP_CERT = "ca_key", "ca", "laptop_key", "laptop"


@dataclass(frozen=True)
class Certs:
    ca: x509.Certificate
    laptop: x509.Certificate
    chain_pem: bytes  # the laptop's certificate, then the authority's
    key_pem: bytes  # the laptop's key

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
    def laptop_pin(self) -> str:
        """What the Boss OK app checks: base64url SHA-256 of the laptop's public key (its
        SubjectPublicKeyInfo), the same for every certificate made for that key."""
        return key_pin(self.laptop.public_key())

    @property
    def names(self) -> list[str]:
        """The names the authority may vouch for."""
        return [n.value for n in _constraints(self.ca) if isinstance(n, x509.DNSName)]

    @property
    def addresses(self) -> list[str]:
        """The addresses it may vouch for (the laptop's own: one at most)."""
        return [str(n.value.network_address) for n in _constraints(self.ca) if isinstance(n, x509.IPAddress)]

    def write(self, folder: Path) -> tuple[Path, Path]:
        """The laptop's certificate and key as files, for the HTTPS server (only this user may read the key)."""
        folder.mkdir(parents=True, exist_ok=True)
        chain, key = folder / "laptop.pem", folder / "laptop-key.pem"
        chain.write_bytes(self.chain_pem)
        key.write_bytes(self.key_pem)
        try:
            os.chmod(key, 0o600)
        except OSError:
            pass
        return chain, key


def key_pin(public_key: ec.EllipticCurvePublicKey) -> str:
    spki = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(spki).digest()).rstrip(b"=").decode()


def _constraints(ca: x509.Certificate) -> list:
    return list(ca.extensions.get_extension_for_class(x509.NameConstraints).value.permitted_subtrees or [])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def _network(address: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    return ipaddress.ip_network(address)  # a single address: /32 (or /128)


def make_ca(names: list[str], address: str | None, now: datetime) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    """A new authority for exactly `names` and `address` (the phones must then install it again)."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Pawn shop"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Pawn shop phone sign-in"),
    ])
    permitted: list[x509.GeneralName] = [x509.DNSName(name) for name in names]
    if address:
        permitted.append(x509.IPAddress(_network(address)))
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
        .add_extension(x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return cert, key


def make_laptop(
    names: list[str], address: str | None, ca: x509.Certificate, ca_key: ec.EllipticCurvePrivateKey, now: datetime,
    key: ec.EllipticCurvePrivateKey | None = None,
) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    """The laptop's certificate for `names` (the first is its common name) and `address`,
    for its key as it is (`key`), or a new one."""
    key = key or ec.generate_private_key(ec.SECP256R1())
    alternatives: list[x509.GeneralName] = [x509.DNSName(name) for name in names]
    if address:
        alternatives.append(x509.IPAddress(ipaddress.ip_address(address)))
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - BACKDATE)
        .not_valid_after(now + timedelta(days=LAPTOP_DAYS))
        .add_extension(x509.SubjectAlternativeName(alternatives), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    return cert, key


def covers(ca: x509.Certificate, names: list[str], address: str | None) -> bool:
    """May the authority vouch for all of `names` and `address`?"""
    allowed = _constraints(ca)
    dns = {n.value for n in allowed if isinstance(n, x509.DNSName)}
    ips = {n.value for n in allowed if isinstance(n, x509.IPAddress)}
    return {name.lower() for name in names} <= dns and (not address or _network(address) in ips)


def needs_new_authority(ca_text: str | None, names: list[str], address: str | None) -> bool:
    """Would these names and address make a new authority (each phone installs it again)?
    Not when there is none yet."""
    if not ca_text:
        return False
    return not covers(x509.load_pem_x509_certificate(ca_text.encode()), names, address)


def ensure(
    load: Callable[[str], str | None],
    save: Callable[[str, str], None],
    names: list[str],
    address: str | None = None,
    now: datetime | None = None,
) -> Certs:
    """The certificates for `names` and `address`, made or made again only when needed: a
    new authority only if a name or the address is not one it may vouch for; a new laptop
    certificate if what it carries differs or it runs out within 30 days."""
    now = now or _now()
    names = [name.lower() for name in names]
    address = address or None
    ca_text, ca_key_text = load(CA_CERT), load(CA_KEY)
    ca = x509.load_pem_x509_certificate(ca_text.encode()) if ca_text and ca_key_text else None
    if ca is not None and (not covers(ca, names, address) or ca.not_valid_after_utc - now < RENEW_BEFORE):
        ca = None
    if ca is None:
        ca, ca_key = make_ca(names, address, now)
        save(CA_CERT, _pem(ca).decode())
        save(CA_KEY, _key_pem(ca_key).decode())
        save(LAPTOP_CERT, "")  # made again for the new authority
    else:
        ca_key = serialization.load_pem_private_key(ca_key_text.encode(), password=None)
    laptop_text, laptop_key_text = load(LAPTOP_CERT), load(LAPTOP_KEY)
    laptop = x509.load_pem_x509_certificate(laptop_text.encode()) if laptop_text and laptop_key_text else None
    if laptop is not None:
        carried = laptop.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        shown = set(carried.get_values_for_type(x509.DNSName))
        shown_ips = {str(ip) for ip in carried.get_values_for_type(x509.IPAddress)}
        if (shown != set(names) or shown_ips != ({address} if address else set())
                or laptop.not_valid_after_utc - now < RENEW_BEFORE or laptop.issuer != ca.subject
                or laptop.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value != names[0]):
            laptop = None
    if laptop is None:
        kept = serialization.load_pem_private_key(laptop_key_text.encode(), password=None) if laptop_key_text else None
        laptop, laptop_key = make_laptop(names, address, ca, ca_key, now, kept)
        save(LAPTOP_CERT, _pem(laptop).decode())
        save(LAPTOP_KEY, _key_pem(laptop_key).decode())
        laptop_key_text = _key_pem(laptop_key).decode()
    return Certs(ca, laptop, _pem(laptop) + _pem(ca), laptop_key_text.encode())
