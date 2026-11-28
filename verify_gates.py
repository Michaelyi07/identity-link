# -*- coding: utf-8 -*-
"""verify_gates.py — per-gate verification skeleton.

每闸一条 gate(name, ok, detail)；退出码 0=全过。闸口清单按本单验收标准填。
"""
from __future__ import annotations

import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

results: list[tuple[str, bool, str]] = []


def gate(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))


def main() -> None:
    # TODO: 按订单验收标准逐条转机械断言（机制级，非存在性）
    gate("G1 TODO", False, "not implemented yet")

    print("=" * 60)
    ok_all = True
    for name, ok, detail in results:
        ok_all = ok_all and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\n       {detail}")
    print("=" * 60)
    print("ALL GATES:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
