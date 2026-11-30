"""verify_handoff.py のテスト。実行: python -m unittest discover -s tests"""
import io
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "review-handoff" / "scripts"))
import verify_handoff as vh  # noqa: E402

PY = sys.executable.replace("\\", "/")

INTENT = """\
# Intent
## 目的
足し算関数を追加する
## 受け入れ条件
- AC1: add(2, 3) が 5 を返す
- AC2: README に使い方がある
## 触らない範囲
- なし
"""


def handoff(claims: str, risks: str = "- [高] calc.py:1 — 型を確かめていない", unverified: str = "- 負数は未確認",
            extra: str = "README.md も更新") -> str:
    return textwrap.dedent("""\
        # Handoff
        ## 要約
        calc.py に add を追加。{extra}
        ## 判断ログ
        - 判断: 標準ライブラリのみ
        ## 主張と証拠
        {claims}
        ## リスク地図
        {risks}
        ## 未検証
        {unverified}
        """).format(claims=claims, risks=risks, unverified=unverified, extra=extra)


GOOD_CLAIMS = f"""
```claim
id: C1
criteria: AC1
claim: add(2,3) は 5
cmd: {PY} -c "from calc import add; print(add(2, 3))"
expect_contains: 5
```

```claim
id: C2
criteria: AC2
claim: README に add の説明がある
manual: README.md を開いて目視
```
"""


class Repo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.write("base.txt", "base\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")

    def git(self, *a):
        subprocess.run(["git", *a], cwd=self.root, check=True, capture_output=True)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def run(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = vh.main(["--root", str(self.root), "--json", *args])
        return code, json.loads(buf.getvalue())

    def close(self):
        self.tmp.cleanup()


def levels(report, level):
    return [r for r in report["results"] if r["level"] == level]


class VerifyTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.repo.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.repo.write("README.md", "add(a, b)\n")
        self.repo.write(".handoff/intent.md", INTENT)

    def tearDown(self):
        self.repo.close()

    def test_good_handoff_passes_when_run(self):
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        code, rep = self.repo.run("--run")
        self.assertEqual(code, 0, rep)
        self.assertEqual([r["subject"] for r in levels(rep, "PASS")], ["C1"])
        self.assertEqual(len(levels(rep, "MANUAL")), 1)
        self.assertEqual(levels(rep, "FAIL"), [])

    def test_without_run_commands_are_only_listed(self):
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        code, rep = self.repo.run()
        self.assertEqual(code, 0)
        self.assertEqual(len(levels(rep, "LISTED")), 1)
        self.assertEqual(levels(rep, "PASS"), [])

    def test_wrong_claim_fails(self):
        bad = GOOD_CLAIMS.replace("expect_contains: 5", "expect_contains: 6")
        self.repo.write(".handoff/HANDOFF.md", handoff(bad))
        code, rep = self.repo.run("--run")
        self.assertEqual(code, 1)
        self.assertIn("'6'", levels(rep, "FAIL")[0]["message"])

    def test_exit_code_mismatch_fails(self):
        claims = f"""
```claim
id: C1
criteria: AC1, AC2
claim: x
cmd: {PY} -c "import sys; sys.exit(3)"
```
"""
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        code, rep = self.repo.run("--run")
        self.assertEqual(code, 1)
        self.assertIn("終了コード 3", levels(rep, "FAIL")[0]["message"])

    def test_expected_nonzero_exit_passes(self):
        claims = f"""
```claim
id: C1
criteria: AC1, AC2
claim: 異常系はエラー
cmd: {PY} -c "import sys; print('bad input'); sys.exit(2)"
expect_exit: 2
expect_contains: bad input
expect_not_contains: Traceback
```
"""
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        code, rep = self.repo.run("--run")
        self.assertEqual(code, 0, rep)

    def test_unlinked_acceptance_criterion_fails(self):
        claims = GOOD_CLAIMS.replace("criteria: AC2", "criteria:")
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        code, rep = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn("AC2", [r["subject"] for r in levels(rep, "FAIL")])

    def test_manual_only_criterion_warns(self):
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        _, rep = self.repo.run()
        self.assertIn("AC2", [r["subject"] for r in levels(rep, "WARN")])

    def test_unmentioned_changed_file_warns(self):
        self.repo.write("secret_change.py", "x = 1\n")
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        _, rep = self.repo.run()
        self.assertIn("secret_change.py", [r["subject"] for r in levels(rep, "WARN")])

    def test_directory_mention_counts(self):
        self.repo.write("tests/test_a.py", "\n")
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS, extra="README.md と tests/ も更新"))
        _, rep = self.repo.run()
        self.assertNotIn("tests/test_a.py", [r["subject"] for r in levels(rep, "WARN")])

    def test_file_path_does_not_count_as_directory_mention(self):
        # calc.py と同じディレクトリの別ファイルは、calc.py の言及では説明済みにならない
        self.repo.write("pkg/a.py", "\n")
        self.repo.write("pkg/b.py", "\n")
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS, extra="README.md と pkg/a.py を更新"))
        _, rep = self.repo.run()
        warned = [r["subject"] for r in levels(rep, "WARN")]
        self.assertIn("pkg/b.py", warned)
        self.assertNotIn("pkg/a.py", warned)

    def test_base_branch_diff_is_checked(self):
        self.repo.git("checkout", "-q", "-b", "feature")
        self.repo.write("committed.py", "y = 2\n")
        self.repo.git("add", "committed.py")
        self.repo.git("commit", "-q", "-m", "c")
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        _, rep = self.repo.run("--base", "main")
        self.assertIn("committed.py", [r["subject"] for r in levels(rep, "WARN")])

    def test_missing_unverified_section_fails(self):
        md = handoff(GOOD_CLAIMS).split("## 未検証")[0]
        self.repo.write(".handoff/HANDOFF.md", md)
        code, rep = self.repo.run()
        self.assertEqual(code, 1)
        self.assertTrue(any("未検証" in r["message"] for r in levels(rep, "FAIL")))

    def test_empty_unverified_section_fails(self):
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS, unverified="-"))
        code, rep = self.repo.run()
        self.assertEqual(code, 1)

    def test_claim_without_evidence_fails(self):
        claims = GOOD_CLAIMS.replace("manual: README.md を開いて目視", "")
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        code, rep = self.repo.run()
        self.assertEqual(code, 1)
        self.assertIn("C2", [r["subject"] for r in levels(rep, "FAIL")])

    def test_hidden_failure_warns(self):
        claims = GOOD_CLAIMS.replace('print(add(2, 3))"', 'print(add(2, 3))" || true')
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        _, rep = self.repo.run()
        self.assertTrue(any("隠す" in r["message"] for r in levels(rep, "WARN")))

    def test_bad_risk_format_and_missing_file_warn(self):
        risks = "- calc.py は怪しい\n- [中] nowhere.py:3 — 消えたファイル"
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS, risks=risks))
        _, rep = self.repo.run()
        msgs = " ".join(r["message"] for r in levels(rep, "WARN"))
        self.assertIn("形式が読めません", msgs)
        self.assertIn("nowhere.py", msgs)

    def test_duplicate_id_fails(self):
        claims = GOOD_CLAIMS.replace("id: C2", "id: C1")
        self.repo.write(".handoff/HANDOFF.md", handoff(claims))
        code, _ = self.repo.run()
        self.assertEqual(code, 1)

    def test_strict_turns_warn_into_failure(self):
        self.repo.write(".handoff/HANDOFF.md", handoff(GOOD_CLAIMS))
        code, _ = self.repo.run("--strict")
        self.assertEqual(code, 1)

    def test_missing_handoff_returns_2(self):
        with redirect_stdout(io.StringIO()):
            import contextlib
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(vh.main(["--root", str(self.repo.root)]), 2)


class ParseTest(unittest.TestCase):
    def test_multiple_expect_contains_and_continuation(self):
        md = "```claim\nid: X\nclaim: a\ncmd: echo a\nexpect_contains: a\nexpect_contains: b\n  c\n```\n"
        claims, problems = vh.parse_claims(md)
        self.assertEqual(problems, [])
        self.assertEqual(claims[0].expect_contains, ["a", "b", "c"])

    def test_colon_in_command_is_kept(self):
        md = '```claim\nid: X\ncmd: python -c "print(\'a: b\')"\n```\n'
        claims, _ = vh.parse_claims(md)
        self.assertEqual(claims[0].cmd, 'python -c "print(\'a: b\')"')

    def test_heading_inside_fence_is_not_section(self):
        secs = vh.split_sections("## A\n```\n## not\n```\n## B\nx\n")
        self.assertEqual(set(secs) - {""}, {"A", "B"})

    def test_risk_parse_english_priority_and_backticks(self):
        items, bad = vh.parse_risks("- [high] `src/a.py:10` — auth\n- [低] b.md\n")
        self.assertEqual(bad, [])
        self.assertEqual((items[0].path, items[0].line_no), ("src/a.py", 10))
        self.assertEqual(items[1].path, "b.md")

    def test_risk_parse_hyphenated_path(self):
        items, bad = vh.parse_risks("- [高] review-handoff/x-y.py:12 — 理由 - 補足\n")
        self.assertEqual(bad, [])
        self.assertEqual((items[0].path, items[0].line_no, items[0].reason),
                         ("review-handoff/x-y.py", 12, "理由 - 補足"))


if __name__ == "__main__":
    unittest.main()
