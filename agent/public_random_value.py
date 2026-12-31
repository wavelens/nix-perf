# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import json
import math
from hashlib import sha256
from urllib.request import urlopen

from py_ecc.bls.hash_to_curve import hash_to_G1
from py_ecc.bls.point_compression import decompress_G1, decompress_G2
from py_ecc.bls.typing import G1Compressed, G2Compressed
from py_ecc.optimized_bls12_381 import G2, curve_order, is_inf, multiply, pairing

CHAIN_HASH = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"
CHAIN_PUBLIC_KEY = bytes.fromhex(
    "83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c"
    "8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bcb"
    "5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a"
)
CHAIN_START_TIME = 1692803367
SECONDS_PER_ROUND = 3
SECONDS_PER_DAY = 24 * 60 * 60
RULE_CHANGE_TIME = 1798675200
SIGNATURE_DOMAIN = b"BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_"


def time_of_round(round_number: int) -> int:
    return CHAIN_START_TIME + (round_number - 1) * SECONDS_PER_ROUND


def round_number_after_commit(commit_time: int) -> int:
    if commit_time >= RULE_CHANGE_TIME:
        return 2 + (commit_time - CHAIN_START_TIME) // SECONDS_PER_ROUND
    return 1 + math.ceil((commit_time + SECONDS_PER_DAY - CHAIN_START_TIME) / SECONDS_PER_ROUND)


def verify_round_signature(round_number: int, signature: bytes) -> bytes:
    if len(signature) != 48:
        raise ValueError(f"The signature of round {round_number} has {len(signature)} bytes instead of 48.")
    public_key = decompress_G2(
        G2Compressed((int.from_bytes(CHAIN_PUBLIC_KEY[:48]), int.from_bytes(CHAIN_PUBLIC_KEY[48:])))
    )
    signature_point = decompress_G1(G1Compressed(int.from_bytes(signature)))
    message_point = hash_to_G1(sha256(round_number.to_bytes(8)).digest(), SIGNATURE_DOMAIN, sha256)  # type: ignore[arg-type]
    is_valid = (
        not is_inf(signature_point)
        and is_inf(multiply(signature_point, curve_order))
        and pairing(G2, signature_point) == pairing(public_key, message_point)
    )
    if not is_valid:
        raise ValueError(f"The signature of round {round_number} is wrong.")
    return sha256(signature).digest()


def fetch_round_signature(round_number: int) -> bytes:
    with urlopen(f"https://api.drand.sh/{CHAIN_HASH}/public/{round_number}", timeout=30) as reply:
        published = json.load(reply)
    if published["round"] != round_number:
        raise ValueError(f"Asked for round {round_number}, but got round {published['round']}.")
    return bytes.fromhex(published["signature"])
