# review-handoff

AIエージェントが書いたコードを、**全部読まずに安心してレビューできる**ようにするスキルです。
Claude Code / Codex などで使えます。

AIレビューツールは「書かれた後に読む側」を賢くしようとします。このスキルは逆に、**書いた側のエージェントに、検証できる材料を出させます**。

- 着手時: `.handoff/intent.md` … 目的・受け入れ条件(AC)・触らない範囲
- 完了時: `.handoff/HANDOFF.md` … 要約・判断ログ・**主張と再実行できる証拠**・リスク地図・未検証
- 検証: `scripts/verify_handoff.py` … 証拠コマンドを再実行し、ACとの対応漏れ・差分の説明漏れを検出

コンセプト: [docs/concept.md](docs/concept.md) / スキル本体: [review-handoff/SKILL.md](review-handoff/SKILL.md)

## インストール

`review-handoff/` フォルダをスキルの置き場所にコピー(またはリンク)します。

- Claude Code(個人): `~/.claude/skills/review-handoff/`
- Claude Code(プロジェクト): `<project>/.claude/skills/review-handoff/`
- Codex: `~/.agents/skills/review-handoff/`
- Claude.ai: `review-handoff/` を zip にしてアップロード

## HANDOFF の主張ブロック

````markdown
```claim
id: C1
criteria: AC1
claim: 既存のテストと追加したテストがすべて通る
cmd: python -m pytest -q
expect_exit: 0
expect_contains: passed
expect_not_contains: failed
```
````

使えるキー: `id` `criteria` `claim` `cmd` `cwd` `expect_exit` `expect_contains` `expect_not_contains` `manual` `timeout`

## verify_handoff.py(Python 3.9+、外部ライブラリ不要)

```bash
python review-handoff/scripts/verify_handoff.py                 # 構造チェックとコマンド一覧(実行しない)
python review-handoff/scripts/verify_handoff.py --run           # コマンドを再実行して確かめる
python review-handoff/scripts/verify_handoff.py --base main --run --json
```

| チェック | 結果 |
|---|---|
| claim の cmd の終了コード・出力が expect と違う | FAIL |
| どの claim にも結びついていない受け入れ条件がある | FAIL |
| 証拠(cmd / manual)のない claim、id 重複 | FAIL |
| 「未検証」「主張と証拠」節がない、未検証が空 | FAIL |
| 差分にあるのに HANDOFF に出てこないファイル | WARN |
| 目視の証拠しかない AC、`\|\| true` など失敗を隠すコマンド | WARN |
| リスク地図の形式違い・存在しないファイル・広すぎる地図 | WARN |

終了コードは FAIL があれば 1(`--strict` なら WARN でも 1)。

> `--run` は HANDOFF に書かれたコマンドをそのまま実行します。他人のブランチでは、先に `--run` なしで一覧を見てから実行してください。

## テスト

```bash
python -m unittest discover -s tests
```

このリポジトリ自身の変更にもスキルを使っています: [.handoff/](.handoff/)
