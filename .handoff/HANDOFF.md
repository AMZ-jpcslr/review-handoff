# Handoff

## 要約
スキル本体 `review-handoff/`(SKILL.md、templates/、references/、scripts/verify_handoff.py)と、tests/、README.md、docs/concept.md、.gitignore を新規作成。初回コミットなので全ファイルが新規。

## 判断ログ
- 判断: 主張は表ではなく ```claim フェンスの key: value 形式にした
  - 理由: コマンドに `|` が入ると Markdown 表が壊れる。標準ライブラリだけで確実に解析できる
  - 捨てた案: Markdown 表、YAML front matter(PyYAML が要る)
- 判断: verify は既定ではコマンドを実行せず、`--run` で初めて実行する
  - 理由: 他人のブランチの HANDOFF をそのまま実行すると任意コード実行になる
- 判断: 差分の説明漏れは「パスが本文のどこかに出てくるか」で判定し、`tests/` のようなディレクトリ言及も可とした
  - 理由: 厳密な対応表を書かせると HANDOFF が目録になり、読まれなくなる
  - 捨てた案: 変更ファイルごとの説明表を必須にする
- 判断: テストは pytest ではなく unittest
  - 理由: 北岡さんの PC に pytest がない可能性があり、依存ゼロを保つため

## 主張と証拠

```claim
id: C1
criteria: AC2, AC3
claim: verify_handoff.py の単体テスト23件がすべて通る(再実行・AC対応・説明漏れ・未検証節・終了コードの各ケース)
cmd: python3 -m unittest discover -s tests
expect_exit: 0
expect_contains: OK
expect_not_contains: FAILED
```

```claim
id: C2
criteria: AC3
claim: verify_handoff.py は標準ライブラリ以外を import していない
cmd: python3 -c "import ast,sys; t=ast.parse(open('review-handoff/scripts/verify_handoff.py',encoding='utf-8').read()); m={(n.module if isinstance(n,ast.ImportFrom) else a.name).split('.')[0] for n in ast.walk(t) if isinstance(n,(ast.Import,ast.ImportFrom)) for a in (n.names if isinstance(n,ast.Import) else [n])}; bad=sorted(x for x in m if x not in sys.stdlib_module_names); print('nonstd:', bad); sys.exit(1 if bad else 0)"
expect_contains: nonstd: []
```

```claim
id: C3
criteria: AC3
claim: 標準出力が cp932 でも日本語の出力で落ちない
cmd: PYTHONIOENCODING=cp932 python3 review-handoff/scripts/verify_handoff.py --handoff .handoff/HANDOFF.md --intent .handoff/intent.md > /dev/null; test $? -ne 2 && echo encoding-ok
expect_contains: encoding-ok
expect_not_contains: UnicodeEncodeError
```

```claim
id: C4
criteria: AC1
claim: SKILL.md に frontmatter(name, description)があり、参照しているファイルがすべて存在する
cmd: python3 -c "import re,os,sys; s=open('review-handoff/SKILL.md',encoding='utf-8').read(); assert s.startswith('---\nname: review-handoff\ndescription: '); refs=set(re.findall(r'\x60((?:templates|references|scripts)/[\w./-]+)\x60', s)); miss=[r for r in refs if not os.path.exists('review-handoff/'+r)]; print(len(refs),'refs, missing:',miss); sys.exit(1 if miss else 0)"
expect_contains: missing: []
```

```claim
id: C5
criteria: AC1
claim: SKILL.md を読み、着手時→作業中→完了時→検証の順で手順が並び、各段階で使うテンプレートとスクリプトが名指しされていることを確認した
manual: SKILL.md の 2〜5 節を通読
```

```claim
id: C6
criteria: AC4
claim: このリポジトリの HANDOFF 自体が verify を FAIL なしで通る(このコマンド自体は --run なしで構造のみ確認)
cmd: python3 review-handoff/scripts/verify_handoff.py
expect_exit: 0
expect_not_contains: ✗ FAIL
```

## リスク地図
- [高] review-handoff/scripts/verify_handoff.py:206 — 差分の取得。`--base` 指定時の三点diff、初回コミット前(HEAD なし)、untracked の扱いを読んでほしい。ここが漏れると説明漏れ検出が黙って効かなくなる
- [中] review-handoff/scripts/verify_handoff.py:126 — claim ブロックの解析。インデント継続行とコロンを含むコマンドの扱い
- [中] review-handoff/SKILL.md:1 — description がトリガー条件として広すぎ / 狭すぎないか

## 未検証
- 実際の開発タスクで Claude Code / Codex にこのスキルを使わせた試験はまだ(効果測定は docs/concept.md の次の段階)
- Windows 実機での実行。cp932 は PYTHONIOENCODING で模擬しただけ
- Python 3.9 での実行(確認したのは 3.13。3.9 で使えない構文は避けたつもりだが未確認)
- C2 は `sys.stdlib_module_names`(3.10+)を使うので、3.9 では証拠コマンド自体が動かない
