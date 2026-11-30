#!/usr/bin/env python3
"""verify_handoff.py: HANDOFF.md の主張を再実行し、説明漏れを検出する。

使い方:
  python verify_handoff.py                  # コマンドは実行せず、構造チェックと一覧
  python verify_handoff.py --run            # claim の cmd を実行して確かめる
  python verify_handoff.py --base main --run
  python verify_handoff.py --json           # 結果を JSON で出す

終了コード: 0 = FAIL なし, 1 = FAIL あり, 2 = HANDOFF が見つからない等の使い方の誤り
Python 3.9+、標準ライブラリのみ。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

# Windows (cp932) でも日本語を出せるようにする
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass

LIST_KEYS = {"expect_contains", "expect_not_contains"}
KNOWN_KEYS = {
    "id", "criteria", "claim", "cmd", "cwd", "expect_exit", "manual", "timeout",
} | LIST_KEYS
HANDOFF_DIR = ".handoff"
OUTPUT_TAIL = 1500


# ---------- データ ----------

@dataclass
class Claim:
    id: str
    claim: str = ""
    criteria: list[str] = field(default_factory=list)
    cmd: str = ""
    cwd: str = ""
    expect_exit: int = 0
    expect_contains: list[str] = field(default_factory=list)
    expect_not_contains: list[str] = field(default_factory=list)
    manual: str = ""
    timeout: int = 300
    line: int = 0
    unknown_keys: list[str] = field(default_factory=list)


@dataclass
class Result:
    level: str  # PASS / FAIL / MANUAL / LISTED / WARN / INFO
    subject: str
    message: str
    output: str = ""


@dataclass
class RiskItem:
    priority: str
    path: str
    line_no: Optional[int]
    reason: str


# ---------- 解析 ----------

def split_sections(md: str) -> dict[str, str]:
    """`## 見出し` ごとに本文を分ける(コードフェンス内の # は無視)。"""
    sections: dict[str, str] = {}
    current = ""
    buf: list[str] = []
    in_fence = False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            sections[current] = "\n".join(buf)
            current = m.group(1)
            buf = []
        else:
            buf.append(line)
    sections[current] = "\n".join(buf)
    return sections


def find_section(sections: dict[str, str], *keywords: str) -> Optional[str]:
    for title, body in sections.items():
        low = title.lower()
        if any(k.lower() in low for k in keywords):
            return body
    return None


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def parse_claims(md: str) -> tuple[list[Claim], list[Result]]:
    claims: list[Claim] = []
    problems: list[Result] = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        if re.match(r"^\s*```\s*claim\s*$", lines[i]):
            start = i + 1
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                body.append(lines[i])
                i += 1
            claims.append(_parse_claim_block(body, start, problems))
        i += 1
    return claims, problems


def _parse_claim_block(body: list[str], line_no: int, problems: list[Result]) -> Claim:
    data: dict[str, list[str]] = {}
    last_key: Optional[str] = None
    for raw in body:
        if not raw.strip():
            continue
        m = re.match(r"^([A-Za-z_]+)\s*:\s?(.*)$", raw)
        if m and not raw.startswith((" ", "\t")):
            last_key = m.group(1).strip().lower()
            data.setdefault(last_key, []).append(m.group(2).strip())
        elif last_key is not None:
            # インデントされた継続行
            if last_key in LIST_KEYS:
                data[last_key].append(raw.strip())
            else:
                data[last_key][-1] = (data[last_key][-1] + "\n" + raw.strip()).strip()
    first = lambda k: (data.get(k) or [""])[0]  # noqa: E731
    cid = first("id") or f"(line {line_no})"
    c = Claim(id=cid, line=line_no)
    c.claim = first("claim")
    c.criteria = [x.strip() for x in re.split(r"[,、\s]+", first("criteria")) if x.strip()]
    c.cmd = first("cmd")
    c.cwd = first("cwd")
    c.manual = first("manual")
    c.expect_contains = [x for x in data.get("expect_contains", []) if x]
    c.expect_not_contains = [x for x in data.get("expect_not_contains", []) if x]
    for key, attr, default in (("expect_exit", "expect_exit", 0), ("timeout", "timeout", 300)):
        val = first(key)
        if val:
            try:
                setattr(c, attr, int(val))
            except ValueError:
                problems.append(Result("FAIL", cid, f"{key} が整数ではありません: {val!r}"))
                setattr(c, attr, default)
    c.unknown_keys = sorted(set(data) - KNOWN_KEYS)
    return c


def parse_criteria(intent_md: str) -> list[tuple[str, str]]:
    sec = find_section(split_sections(strip_comments(intent_md)), "受け入れ", "acceptance")
    if sec is None:
        return []
    out = []
    for m in re.finditer(r"^\s*[-*]\s*(AC\d+)\s*[:：]\s*(.*)$", sec, flags=re.M):
        out.append((m.group(1), m.group(2).strip()))
    return out


RISK_RE = re.compile(
    r"^\s*[-*]\s*\[(高|中|低|high|medium|med|low)\]\s*`?([^\s`:]+)(?::(\d+))?`?(?:\s+[—–-]+\s*(.*?))?\s*$",
    re.I,
)


def parse_risks(section: str) -> tuple[list[RiskItem], list[str]]:
    items: list[RiskItem] = []
    bad: list[str] = []
    for line in strip_comments(section).splitlines():
        if not re.match(r"^\s*[-*]\s+\S", line):
            continue
        m = RISK_RE.match(line)
        if m:
            items.append(RiskItem(m.group(1), m.group(2), int(m.group(3)) if m.group(3) else None,
                                  (m.group(4) or "").strip()))
        else:
            bad.append(line.strip())
    return items, bad


# ---------- git ----------

def git(args: list[str], cwd: Path) -> Optional[str]:
    try:
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    return p.stdout if p.returncode == 0 else None


def changed_files(root: Path, base: Optional[str]) -> Optional[set[str]]:
    if git(["rev-parse", "--is-inside-work-tree"], root) is None:
        return None
    files: set[str] = set()
    if base:
        out = git(["diff", "--name-only", f"{base}...HEAD"], root)
        if out is None:
            return None
        files |= set(out.split())
    has_head = git(["rev-parse", "--verify", "HEAD"], root) is not None
    if has_head:
        files |= set((git(["diff", "--name-only", "HEAD"], root) or "").split())
    else:
        files |= set((git(["diff", "--name-only", "--cached"], root) or "").split())
    files |= set((git(["ls-files", "--others", "--exclude-standard"], root) or "").split())
    return {f for f in files if not f.startswith(HANDOFF_DIR + "/")}


def is_mentioned(path: str, text: str) -> bool:
    if path in text:
        return True
    # ディレクトリ単位の言及(`tests/` など)も説明とみなす
    # `shop/cart.py` の一部の `shop/` は数えない(ディレクトリとして単独で書かれたものだけ)
    for m in re.finditer(r"(?<![\w.\-/])([\w.\-/]+/)(?![\w.\-])", text):
        prefix = m.group(1)
        if len(prefix) > 1 and path.startswith(prefix):
            return True
    return False


# ---------- 実行 ----------

def run_claim(c: Claim, root: Path) -> Result:
    cwd = (root / c.cwd) if c.cwd else root
    try:
        p = subprocess.run(c.cmd, shell=True, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=c.timeout)
    except subprocess.TimeoutExpired:
        return Result("FAIL", c.id, f"{c.timeout}秒でタイムアウト: {c.cmd}")
    except OSError as e:
        return Result("FAIL", c.id, f"実行できません ({e}): {c.cmd}")
    out = (p.stdout or "") + (p.stderr or "")
    tail = out[-OUTPUT_TAIL:]
    problems = []
    if p.returncode != c.expect_exit:
        problems.append(f"終了コード {p.returncode}(期待 {c.expect_exit})")
    for s in c.expect_contains:
        if s not in out:
            problems.append(f"出力に {s!r} がない")
    for s in c.expect_not_contains:
        if s in out:
            problems.append(f"出力に {s!r} が含まれる")
    if problems:
        return Result("FAIL", c.id, " / ".join(problems), tail)
    return Result("PASS", c.id, c.claim or c.cmd)


# ---------- 本体 ----------

def verify(root: Path, handoff: Path, intent: Path, base: Optional[str], run: bool) -> list[Result]:
    results: list[Result] = []
    md = handoff.read_text(encoding="utf-8")
    sections = split_sections(md)

    # 必須の節
    for label, keys in (("要約", ("要約", "summary")), ("判断ログ", ("判断", "decision")),
                        ("主張と証拠", ("主張", "claim", "evidence")),
                        ("リスク地図", ("リスク", "risk")), ("未検証", ("未検証", "unverified"))):
        body = find_section(sections, *keys)
        if body is None:
            level = "FAIL" if label in ("未検証", "主張と証拠") else "WARN"
            results.append(Result(level, "構造", f"「{label}」の節がありません"))
        elif label != "主張と証拠" and not re.sub(r"[\s\-*:：]", "", strip_comments(body)):
            level = "FAIL" if label == "未検証" else "WARN"
            results.append(Result(level, "構造", f"「{label}」の節が空です"))

    # 差分は claim のコマンドを実行する前に取る(__pycache__ など実行の副産物を拾わないため)
    changed = changed_files(root, base)

    # claim
    claims, problems = parse_claims(md)
    results += problems
    if not claims:
        results.append(Result("FAIL", "主張", "```claim ブロックが1つもありません"))
    seen: set[str] = set()
    for c in claims:
        if c.id in seen:
            results.append(Result("FAIL", c.id, "id が重複しています"))
        seen.add(c.id)
        if c.unknown_keys:
            results.append(Result("WARN", c.id, f"知らないキー: {', '.join(c.unknown_keys)}"))
        if not c.claim:
            results.append(Result("WARN", c.id, "claim(主張の文)が空です"))
        if c.cmd:
            if re.search(r"\|\|\s*true\b|;\s*exit\s+0\b", c.cmd):
                results.append(Result("WARN", c.id, f"失敗を隠すコマンドに見えます: {c.cmd}"))
            if run:
                results.append(run_claim(c, root))
            else:
                results.append(Result("LISTED", c.id, f"未実行(--run で実行): {c.cmd}"))
        elif c.manual:
            results.append(Result("MANUAL", c.id, f"目視・手作業のみ: {c.manual}"))
        else:
            results.append(Result("FAIL", c.id, "cmd も manual もなく、証拠がありません"))

    # 受け入れ条件との対応
    if intent.exists():
        criteria = parse_criteria(intent.read_text(encoding="utf-8"))
        if not criteria:
            results.append(Result("WARN", "intent", "受け入れ条件(- AC1: …)が見つかりません"))
        linked = {a for c in claims for a in c.criteria}
        for ac, text in criteria:
            backing = [c for c in claims if ac in c.criteria]
            if not backing:
                results.append(Result("FAIL", ac, f"どの主張にも結びついていません: {text}"))
            elif all(not c.cmd for c in backing):
                results.append(Result("WARN", ac, "目視の証拠しかありません"))
        known = {ac for ac, _ in criteria}
        for a in sorted(linked - known):
            results.append(Result("WARN", a, "intent にない受け入れ条件を参照しています"))
    else:
        results.append(Result("WARN", "intent", f"{intent} がありません(受け入れ条件を照合できません)"))

    # リスク地図
    risk_body = find_section(sections, "リスク", "risk")
    risks: list[RiskItem] = []
    if risk_body is not None:
        risks, bad = parse_risks(risk_body)
        for b in bad:
            results.append(Result("WARN", "リスク地図", f"形式が読めません(- [高] path:行 — 理由): {b}"))
        for r in risks:
            if not r.reason:
                results.append(Result("WARN", "リスク地図", f"{r.path} に理由がありません"))

    # 差分との照合
    if changed is None:
        results.append(Result("INFO", "差分", "git の差分を取得できないため、説明漏れチェックを省略しました"))
    else:
        for f in sorted(changed):
            if not is_mentioned(f, md):
                results.append(Result("WARN", f, "差分にあるのに HANDOFF に出てきません(説明漏れ?)"))
        for r in risks:
            if r.path not in changed and not (root / r.path).exists():
                results.append(Result("WARN", "リスク地図", f"存在しないファイルを指しています: {r.path}"))
            elif r.path not in changed and not r.path.endswith("/"):
                results.append(Result("INFO", "リスク地図", f"差分外のファイルです: {r.path}"))
        if changed and risks:
            ratio = len({r.path for r in risks}) / len(changed)
            if ratio > 0.5 and len(changed) >= 4:
                results.append(Result("WARN", "リスク地図",
                                      f"変更ファイルの{ratio:.0%}が地図に載っています。読む場所を絞ってください"))
        if changed and not risks:
            results.append(Result("WARN", "リスク地図", "差分があるのにリスク地図が空です"))
    return results


ICON = {"PASS": "✓", "FAIL": "✗", "MANUAL": "◐", "LISTED": "·", "WARN": "!", "INFO": "i"}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="HANDOFF.md の主張と証拠を検証する")
    ap.add_argument("--root", default=".", help="リポジトリのルート(既定: カレント)")
    ap.add_argument("--handoff", help=f"HANDOFF のパス(既定: {HANDOFF_DIR}/HANDOFF.md)")
    ap.add_argument("--intent", help=f"intent のパス(既定: {HANDOFF_DIR}/intent.md)")
    ap.add_argument("--base", help="比較元のブランチ/コミット(例: main)。省略時は未コミットの変更のみ")
    ap.add_argument("--run", action="store_true", help="claim の cmd を実際に実行する")
    ap.add_argument("--json", action="store_true", help="JSON で出力する")
    ap.add_argument("--strict", action="store_true", help="WARN も失敗として扱う")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    handoff = Path(args.handoff) if args.handoff else root / HANDOFF_DIR / "HANDOFF.md"
    intent = Path(args.intent) if args.intent else root / HANDOFF_DIR / "intent.md"
    if not handoff.exists():
        print(f"HANDOFF が見つかりません: {handoff}", file=sys.stderr)
        return 2

    results = verify(root, handoff, intent, args.base, args.run)
    counts: dict[str, int] = {}
    for r in results:
        counts[r.level] = counts.get(r.level, 0) + 1
    failed = counts.get("FAIL", 0) > 0 or (args.strict and counts.get("WARN", 0) > 0)

    if args.json:
        print(json.dumps({"ok": not failed, "counts": counts,
                          "results": [asdict(r) for r in results]}, ensure_ascii=False, indent=2))
    else:
        order = ["FAIL", "WARN", "MANUAL", "LISTED", "PASS", "INFO"]
        for level in order:
            for r in (x for x in results if x.level == level):
                print(f"{ICON[level]} {level:<6} {r.subject}: {r.message}")
                if r.output:
                    for ln in r.output.rstrip().splitlines()[-15:]:
                        print(f"           | {ln}")
        summary = " / ".join(f"{k} {counts[k]}" for k in order if counts.get(k))
        print("\n" + ("NG  " if failed else "OK  ") + summary)
        if counts.get("LISTED") and not args.run:
            print("    コマンドは実行していません。中身を確かめてから --run を付けて再実行してください。")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
