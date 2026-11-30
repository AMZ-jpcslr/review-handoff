---
name: review-handoff
description: Make agent-written code cheap to review. Before coding, record the goal and acceptance criteria; after coding, write a HANDOFF.md with a decision log, claims backed by re-runnable evidence, a risk map that tells the reviewer where to look, and an honest list of what was not verified; then check it with verify_handoff.py. Use when finishing any non-trivial code change, before opening a PR, when the user asks for a handoff, summary for review, or "how do I know this works", or when reviewing a branch that has a .handoff/ folder.
---

# review-handoff

AIが書いたコードのレビューを楽にするスキル。
レビューツールのように「書かれた後に読む側」を賢くするのではなく、**書いた側に、検証できる材料を出させる**。

レビュアーが本当に知りたいのは次の4つだけ:

1. 何をしようとしたのか(意図と受け入れ条件)
2. なぜこう作ったのか(判断と、捨てた代替案)
3. 動くと言える根拠は何か(**再実行できる**証拠)
4. どこを自分の目で読むべきか(リスク地図)と、何がまだ確かめられていないか

このスキルはこれを `.handoff/intent.md` と `.handoff/HANDOFF.md` の2枚にまとめ、`scripts/verify_handoff.py` で機械的に裏を取る。

## 1. いつ使うか

| 状況 | やること |
|---|---|
| 数行の修正・タイポ | 使わない。コミットメッセージで十分 |
| 機能追加・バグ修正・リファクタなど、レビューが要る変更 | **着手時**に intent、**完了時**に HANDOFF |
| 着手時に intent を書き忘れた | 完了時に intent を後から書く。ただし HANDOFF の「未検証」に「受け入れ条件は事後に書いた」と明記する |
| `.handoff/` があるブランチのレビューを頼まれた | `references/review.md` に従ってレビュアー側の手順を実行 |

## 2. 着手時: intent.md を書く(1〜3分)

`templates/intent.md` をコピーして `.handoff/intent.md` に置く。書くのは3つだけ:

- **目的**: 1〜2文。ユーザーの言葉を残す
- **受け入れ条件**: `AC1` `AC2` … と番号をつけ、3つ前後。**確かめ方が想像できる形**で書く(「速くする」ではなく「一覧APIが1000件で200ms以内」)
- **触らない範囲**: 今回変えないもの。差分がここに入ったら HANDOFF で説明が要る

受け入れ条件がユーザーの依頼から決められないときは、推測で書いて作業を進め、HANDOFF の「未検証」に「AC は推測」と書く。作業は止めない。

## 3. 作業中: 判断をメモする

迷った箇所・捨てた案・前提にした仮定は、その場で1行メモしておく(後から思い出すと美化される)。
コマンドで確かめたことは、**実行したコマンドをそのまま**控えておく。後で証拠になる。

## 4. 完了時: HANDOFF.md を書く

`templates/HANDOFF.md` をコピーして `.handoff/HANDOFF.md` に置き、`references/writing-guide.md` を読んでから埋める。要点:

- **主張と証拠**は ```` ```claim ```` ブロックで書く。1ブロック1主張。`cmd` があればスクリプトが再実行して確かめる
  ```claim
  id: C1
  criteria: AC1
  claim: 既存のテストと追加したテストがすべて通る
  cmd: python -m pytest -q
  expect_exit: 0
  expect_contains: passed
  ```
- 再実行できない確認(画面を目で見た等)は `cmd` の代わりに `manual:` に何をどう見たかを書く。これは「未検証寄り」として扱われる
- **リスク地図**は `- [高] path/to/file.py:120 — 理由` の形。人が読むべき順に並べる。差分全体の1〜3割に絞る
- **未検証**は空にしない。本当にないなら「なし」と書き、その根拠を1行添える
- 主張はすべて**自分で実行して確かめたこと**だけ。実行していないものは主張に書かず、未検証に書く

## 5. 検証: verify_handoff.py を通す

```bash
python <skill-dir>/scripts/verify_handoff.py --run           # 証拠コマンドを再実行して全チェック
python <skill-dir>/scripts/verify_handoff.py                 # コマンドは実行せず、一覧と構造チェックだけ
python <skill-dir>/scripts/verify_handoff.py --base main --run   # main からの差分を対象にする
```

チェック内容:

- 各 claim の `cmd` を実行し、終了コード・出力が `expect_*` と一致するか
- 受け入れ条件(AC)のうち、どの claim にも結びついていないものがないか
- 差分に含まれるのに HANDOFF のどこにも出てこないファイルがないか(説明漏れ)
- リスク地図が差分に存在しないファイルを指していないか
- 「未検証」節があるか

FAIL が出たら、**HANDOFF を直すのではなくコードか主張を直す**。主張が言い過ぎなら弱めて未検証に回す。
WARN は理由があれば残してよいが、HANDOFF に理由を書く。

全部通ったら、HANDOFF.md の内容を PR 本文に貼る(または「`.handoff/HANDOFF.md` を参照」と書く)。
ユーザーへの完了報告では、verify の結果1行(例: `PASS 5 / MANUAL 1 / WARN 0`)と、リスク地図の [高] だけを伝える。

## 6. やってはいけないこと

- 実行していないコマンドを証拠として書く。`expect_contains` を出力に合わせて後から緩める
- テストを消す・skip する・期待値を書き換えて PASS にする(やったなら判断ログに書き、リスク地図で [高] にする)
- リスク地図に全ファイルを並べる(それは地図ではなく目録)
- 「念のため」「問題ないはず」など、根拠のない安心表現

## ファイル

- `templates/intent.md`, `templates/HANDOFF.md` … 雛形
- `references/writing-guide.md` … 主張・証拠・リスク地図の書き方とリスクの分類
- `references/review.md` … レビュアー(人・エージェント)側の読み方
- `scripts/verify_handoff.py` … 検証スクリプト(Python 3.9+、外部ライブラリ不要)
