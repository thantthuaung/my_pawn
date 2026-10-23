# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The one password for Night entry, Reports, Admin and History (spec 6.1).

Only a salted hash is kept (hashlib.pbkdf2_hmac), never the password. The hash
text says how it was made ("pbkdf2_sha256$<rounds>$<hex>"), so the number of
rounds can be raised later without breaking passwords already set. No Qt here.
"""
from __future__ import annotations

import hashlib
import hmac
import os

ALGORITHM = "pbkdf2_sha256"
ROUNDS = 300_000  # about 0.1 s on a normal PC: quick to unlock, slow to guess
MIN_LENGTH = 4


def hash_password(password: str) -> tuple[str, str]:
    """(hash text, salt as hex) for the settings password_hash and password_salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ROUNDS)
    return f"{ALGORITHM}${ROUNDS}${digest.hex()}", salt.hex()


def check_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    try:
        algorithm, rounds, expected = stored_hash.split("$")
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), expected)
