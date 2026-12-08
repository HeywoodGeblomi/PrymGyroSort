#!/usr/bin/env python3
"""Capped California housing rank-1 front under the two batch rules.

tests/fixtures/housing_10k_capped.csv is the 10,000-row slice named in
docs/stranger/SOURCE.md (sha256 HOUSING_SHA). Both columns are higher-is-better,
so the kernel ranks the negated pair. Identical-(x, y) batching leaves 31
rank-1 ids. Equal-x grouping, the legacy gyro_code_v1 sweep, adds H01566.
The file is read as committed. This test does not rebuild it.
"""
from __future__ import annotations

import csv
import hashlib
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from prym_gyro import exact_rank_2d

HOUSING = ROOT / "tests" / "fixtures" / "housing_10k_capped.csv"
HOUSING_SHA = "46ebf512a8b6f169ff3de79dd51fafd33b27d6152a9cfed6297d0324d8418216"
WEAK_IDENTITY = "22cc811f06d78cf00792d4ccf941e96a09cd62b26170d9e58a93bcbc722fa67a"
LEGACY_IDENTITY = "3a94ab3104a0f77f7378639f08b816ca7f76b9b00bde432542c7afd682bdb417"
# Rank-1 ids under identical-(x, y) batching, file order.
WEAK_FRONT = [
    "H04352", "H04604", "H04605", "H04606", "H04626", "H04678",
    "H05242", "H05247", "H05248", "H05257", "H05275", "H05281", "H05291",
    "H06391", "H06399", "H06590", "H06591", "H06592", "H06727", "H06736",
    "H08805", "H08846", "H08847", "H08848", "H08849", "H08850", "H08851",
    "H08852", "H08853", "H08854", "H08878",
]
EQUAL_X_ONLY = "H01566"


class _FenwickMax:
    """Inclusive prefix-max tree, same index arithmetic as the C++ kernel."""

    def __init__(self, n: int) -> None:
        self.n = max(n, 1)
        self.bit = [0] * (self.n + 4)

    def update(self, idx: int, val: int) -> None:
        x = idx + 1
        limit = self.n + 1
        bit = self.bit
        while x <= limit and x < len(bit):
            if val > bit[x]:
                bit[x] = val
            x += x & -x

    def prefix_max(self, idx: int) -> int:
        if idx < 0:
            return 0
        best = 0
        x = idx + 1
        bit = self.bit
        while x > 0:
            if x < len(bit) and bit[x] > best:
                best = bit[x]
            x -= x & -x
        return best


def _y_rank(ys: list[float]) -> tuple[list[int], int]:
    order = sorted(range(len(ys)), key=lambda i: (ys[i], i))
    rank = [0] * len(ys)
    r = 0
    for k, idx in enumerate(order):
        if k and ys[idx] != ys[order[k - 1]]:
            r += 1
        rank[idx] = r
    return rank, r


def sweep_ranks(xs: list[float], ys: list[float], *, equal_x: bool) -> list[int]:
    """Layer ranks from a direct Fenwick sweep.

    equal_x False batches identical (x, y) pairs (weak dominance, lower better).
    equal_x True batches the whole equal-x group before inserting it, which is
    the legacy gyro_code_v1 rule: same x does not dominate.
    """
    n = len(xs)
    y_rank, max_y = _y_rank(ys)
    order = sorted(range(n), key=lambda i: (xs[i], ys[i], i))
    ranks = [1] * n
    fenwick = _FenwickMax(max_y + 2)
    i = 0
    while i < n:
        x0 = xs[order[i]]
        y0 = ys[order[i]]
        j = i + 1
        if equal_x:
            while j < n and xs[order[j]] == x0:
                j += 1
        else:
            while j < n and xs[order[j]] == x0 and ys[order[j]] == y0:
                j += 1
        for k in range(i, j):
            idx = order[k]
            better = fenwick.prefix_max(y_rank[idx])
            if better > 0:
                ranks[idx] = better + 1
        for k in range(i, j):
            idx = order[k]
            fenwick.update(y_rank[idx], ranks[idx])
        i = j
    return ranks


def sha256_ranks(ranks) -> str:
    arr = np.ascontiguousarray(ranks, dtype=np.int32)
    return hashlib.sha256(arr.tobytes()).hexdigest()


def front_ids(ranks) -> list[str]:
    return [f"H{i:05d}" for i, rank in enumerate(ranks) if int(rank) == 1]


def load_negated(path: Path) -> tuple[list[float], list[float]]:
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    xs = [-float(r["median_income"]) for r in rows]
    ys = [-float(r["median_house_value"]) for r in rows]
    return xs, ys


def main() -> int:
    fails: list[str] = []

    digest = hashlib.sha256(HOUSING.read_bytes()).hexdigest()
    if digest != HOUSING_SHA:
        fails.append(f"file sha256 {digest}")
        print(f"FAIL file_sha256: {digest}")
    else:
        print(f"PASS file_sha256: {digest}")

    xs, ys = load_negated(HOUSING)
    if len(xs) != 10000 or len(ys) != 10000:
        fails.append(f"row count {len(xs)}")
        print(f"FAIL row_count: {len(xs)}")
    else:
        print("PASS row_count: 10000")

    kernel = exact_rank_2d(xs, ys)
    kernel_sha = sha256_ranks(kernel)
    kernel_front = front_ids(kernel)
    if kernel_sha != WEAK_IDENTITY:
        fails.append(f"identity {kernel_sha}")
        print(f"FAIL identity: {kernel_sha}")
    else:
        print(f"PASS identity: {kernel_sha}")
    if kernel_front != WEAK_FRONT:
        fails.append(f"front {kernel_front}")
        print(f"FAIL front: {kernel_front}")
    else:
        print(f"PASS front: {len(kernel_front)} ids")

    weak_front = front_ids(sweep_ranks(xs, ys, equal_x=False))
    if weak_front != kernel_front:
        fails.append(f"weak sweep front {weak_front}")
        print(f"FAIL weak_sweep_front: {weak_front}")
    else:
        print(f"PASS weak_sweep_front: {len(weak_front)} ids")

    legacy = sweep_ranks(xs, ys, equal_x=True)
    legacy_sha = sha256_ranks(legacy)
    legacy_front = front_ids(legacy)
    extra = [i for i in legacy_front if i not in set(WEAK_FRONT)]
    missing = [i for i in WEAK_FRONT if i not in set(legacy_front)]
    if extra != [EQUAL_X_ONLY] or missing:
        fails.append(f"equal-x front extra={extra} missing={missing}")
        print(f"FAIL equal_x_front: extra={extra} missing={missing}")
    else:
        print(f"PASS equal_x_front: {len(WEAK_FRONT)} ids plus {EQUAL_X_ONLY}")
    if legacy_sha != LEGACY_IDENTITY:
        fails.append(f"legacy identity {legacy_sha}")
        print(f"FAIL legacy_identity: {legacy_sha}")
    else:
        print(f"PASS legacy_identity: {legacy_sha}")

    if fails:
        print(f"FAIL {len(fails)}")
        return 1
    print("GREEN: housing front tie")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
