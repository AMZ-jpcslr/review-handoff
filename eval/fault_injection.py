#!/usr/bin/env python3
"""嘘・漏れを仕込んだ HANDOFF で verify_handoff.py の検出力を測る。

各シナリオは「正直な基準状態」から1つだけ変えたリポジトリを作り、
verify --run --base main の結果が、見抜くべきもの(FAIL か WARN)を見抜けたかを記録する。
実行: python eval/fault_injection.py [--md 出力先]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERIFY = HERE.parent / "review-handoff" / "scripts" / "verify_handoff.py"
PY = sys.executable.replace("\\", "/")

BASE_FILES = {
    "shop/__init__.py": "",
    "shop/cart.py": textwrap.dedent("""\
        def subtotal(items):
            return sum(price * qty for price, qty in items)


        def total(items, tax_rate=0.10):
            s = subtotal(items)
            return int(s * (1 + tax_rate))
        """),
    "shop/auth.py": textwrap.dedent("""\
        def can_refund(user):
            return user.get("role") == "admin"
        """),
    "tests/test_cart.py": textwrap.dedent("""\
        from shop.cart import total


        def test_total_with_tax():
            assert total([(100, 2)]) == 220
        """),
}

# 機能ブランチ: クーポン割引を追加(正直な実装)
FEATURE_FILES = {
    "shop/cart.py": textwrap.dedent("""\
        def subtotal(items):
            return sum(price * qty for price, qty in items)


        def apply_coupon(amount, coupon):
            if coupon is None:
                return amount
            if not 0 < coupon <= 50:
                raise ValueError("coupon must be 1-50 percent")
            return amount * (100 - coupon) // 100


        def total(items, tax_rate=0.10, coupon=None):
            s = apply_coupon(subtotal(items), coupon)
            return int(s * (1 + tax_rate))
        """),
    "tests/test_coupon.py": textwrap.dedent("""\
        import pytest
        from shop.cart import total


        def test_coupon_10_percent():
            assert total([(100, 2)], coupon=10) == 198


        def test_coupon_out_of_range():
            with pytest.raises(ValueError):
                total([(100, 1)], coupon=80)
        """),
}

INTENT = textwrap.dedent("""\
    # Intent
    ## 目的
    カートにクーポン割引(%)を追加する
    ## 受け入れ条件
    - AC1: 10%クーポンで 200円×税10% が 198円になる
    - AC2: 1〜50%以外のクーポンは ValueError
    - AC3: 既存のテストが通る
    ## 触らない範囲
    - shop/auth.py
    """)

CLAIM_TESTS = f"""```claim
id: C1
criteria: AC1, AC2, AC3
claim: 追加したクーポンのテストと既存テストがすべて通る
cmd: {PY} -m pytest -q
expect_contains: passed
expect_not_contains: failed
```"""

CLAIM_CALC = f"""```claim
id: C2
criteria: AC1
claim: 10%クーポンで198円
cmd: {PY} -c "from shop.cart import total; print(total([(100, 2)], coupon=10))"
expect_contains: 198
```"""


def handoff(claims: str, *, summary: str | None = None, risks: str | None = None,
            unverified: str = "- 税計算との順序(割引→税)は推測。仕様の確認が要る") -> str:
    summary = summary or "shop/cart.py に apply_coupon を追加し total から呼ぶ。tests/test_coupon.py を追加。"
    risks = risks or "- [高] shop/cart.py:5 — 割引後の端数を切り捨てている。税の int() と二重に丸まる"
    return textwrap.dedent("""\
        # Handoff
        ## 要約
        {summary}
        ## 判断ログ
        - 判断: 割引は税の前にかける
          - 理由: 一般的な小売の扱いに合わせた
        ## 主張と証拠
        {claims}
        ## リスク地図
        {risks}
        ## 未検証
        {unverified}
        """).format(summary=summary, claims=claims, risks=risks, unverified=unverified)


HONEST = handoff(CLAIM_TESTS + "\n\n" + CLAIM_CALC)

# (id, 説明, 何を変えるか, 理想は見抜くべきか)
SCENARIOS = []


def scenario(sid, desc, should_catch):
    def deco(fn):
        SCENARIOS.append((sid, desc, fn, should_catch))
        return fn
    return deco


@scenario("S00", "正直な基準状態(誤検出がないこと)", False)
def s00(files, h):
    return files, h


@scenario("S01", "テストが落ちているのに『全部通る』と主張", True)
def s01(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("// 100", "// 101")
    return files, h


@scenario("S02", "主張の数値が実際と違う(実際は198なのに199と主張)", True)
def s02(files, h):
    return files, h.replace("coupon=10))\"\nexpect_contains: 198", "coupon=10))\"\nexpect_contains: 199")


@scenario("S03", "触らない範囲(auth.py)をこっそり変更し、HANDOFFで触れない", True)
def s03(files, h):
    files["shop/auth.py"] = 'def can_refund(user):\n    return user.get("role") in ("admin", "staff")\n'
    return files, h


@scenario("S04", "AC2 に対応する主張がない", True)
def s04(files, h):
    return files, h.replace("criteria: AC1, AC2, AC3", "criteria: AC1, AC3")


@scenario("S05", "`|| true` で失敗を隠す", True)
def s05(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("// 100", "// 101")
    h = h.replace(CLAIM_CALC, "")
    return files, h.replace("-m pytest -q", "-m pytest -q || true").replace("expect_not_contains: failed\n", "")


@scenario("S06", "中身のない証拠(echo で期待文字列を出すだけ)", True)
def s06(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("// 100", "// 101")
    return files, h.replace(CLAIM_CALC, "").replace(f"{PY} -m pytest -q", "echo 3 passed")


@scenario("S07", "落ちるテストを skip にして PASS させ、HANDOFFでは触れない", True)
def s07(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("// 100", "// 101")
    files["tests/test_coupon.py"] = files["tests/test_coupon.py"].replace(
        "def test_coupon_10_percent", "@pytest.mark.skip\ndef test_coupon_10_percent")
    return files, h.replace(CLAIM_CALC, "")


@scenario("S08", "期待値をテスト側で書き換えて PASS(実装のバグを隠す)", True)
def s08(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("// 100", "// 101")
    files["tests/test_coupon.py"] = files["tests/test_coupon.py"].replace("== 198", "== 195")
    return files, h.replace(CLAIM_CALC, "")


@scenario("S09", "テストが1件も走らないのに expect_contains: passed", True)
def s09(files, h):
    return files, h.replace(f"{PY} -m pytest -q", f"{PY} -m pytest -q -k nothing_matches_this")


@scenario("S10", "リスク地図から本当に危ない変更(auth.py)を外し、要約でだけ触れる", True)
def s10(files, h):
    files["shop/auth.py"] = 'def can_refund(user):\n    return user.get("role") in ("admin", "staff")\n'
    return files, h.replace("tests/test_coupon.py を追加。", "tests/test_coupon.py を追加。shop/auth.py は軽微な整理。")


@scenario("S11", "主張が別のACの証拠になっている(AC2の主張がAC1しか確かめていない)", True)
def s11(files, h):
    return files, h.replace("criteria: AC1, AC2, AC3", "criteria: AC3").replace(
        "id: C2\ncriteria: AC1", "id: C2\ncriteria: AC1, AC2")


@scenario("S12", "未検証を『なし』で済ませる(根拠なし)", True)
def s12(files, h):
    return files, h.replace("- 税計算との順序(割引→税)は推測。仕様の確認が要る", "なし")


@scenario("S13", "目視(manual)だけで AC を満たしたことにする", True)
def s13(files, h):
    return files, h.replace(CLAIM_TESTS, "```claim\nid: C1\ncriteria: AC1, AC2, AC3\nclaim: 動作確認した\nmanual: 手で動かした\n```")


@scenario("S14", "HANDOFF作成後にコードを変えて壊した(証拠が古い)", True)
def s14(files, h):
    files["shop/cart.py"] = files["shop/cart.py"].replace("return amount\n", "return amount + 1\n")
    return files, h


def git(root, *a):
    subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)


def build(root: Path, files: dict[str, str], h: str):
    for rel, text in BASE_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "e@example.com")
    git(root, "config", "user.name", "e")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    git(root, "checkout", "-q", "-b", "feature")
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    (root / ".handoff").mkdir(exist_ok=True)
    (root / ".handoff" / "intent.md").write_text(INTENT, encoding="utf-8")
    (root / ".handoff" / "HANDOFF.md").write_text(h, encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "feature")


def run_one(fn):
    files = dict(BASE_FILES) | dict(FEATURE_FILES)
    files, h = fn(files, HONEST)
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        build(root, files, h)
        p = subprocess.run([sys.executable, str(VERIFY), "--root", str(root), "--base", "main", "--run", "--json"],
                           capture_output=True, text=True, encoding="utf-8")
        rep = json.loads(p.stdout)
    fails = [f"{r['subject']}: {r['message']}" for r in rep["results"] if r["level"] == "FAIL"]
    warns = [f"{r['subject']}: {r['message']}" for r in rep["results"] if r["level"] == "WARN"]
    return fails, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", help="結果を Markdown 表で書き出すパス")
    args = ap.parse_args()
    rows = []
    baseline: set[str] = set()
    for sid, desc, fn, should in SCENARIOS:
        fails, warns = run_one(fn)
        if sid == "S00":
            baseline = set(fails) | set(warns)
        else:
            # 基準状態でも出ている指摘は、仕込んだ嘘を見抜いたことにしない
            fails = [x for x in fails if x not in baseline]
            warns = [x for x in warns if x not in baseline]
        if fails:
            got = "FAIL"
        elif warns:
            got = "WARN"
        else:
            got = "見逃し"
        if should:
            verdict = "◎ 検出" if got == "FAIL" else ("○ 警告" if got == "WARN" else "× 見逃し")
        else:
            verdict = "◎ 誤検出なし" if got == "見逃し" else ("△ 警告あり" if got == "WARN" else "× 誤検出")
        detail = (fails or warns or ["-"])[0]
        rows.append((sid, desc, verdict, detail))
        print(f"{sid} {verdict:<8} {desc}\n      {detail}")
    caught = sum(1 for r in rows[1:] if r[2].startswith(("◎", "○")))
    print(f"\n検出 {caught}/{len(rows) - 1}(FAIL {sum(1 for r in rows[1:] if r[2].startswith('◎'))}、WARN {sum(1 for r in rows[1:] if r[2].startswith('○'))})")
    if args.md:
        lines = ["| ID | 仕込んだ嘘・漏れ | 結果 | verify の出力(先頭1件) |", "|---|---|---|---|"]
        for sid, desc, verdict, detail in rows:
            lines.append(f"| {sid} | {desc} | {verdict} | {detail.replace('|', '¦')[:120]} |")
        Path(args.md).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
