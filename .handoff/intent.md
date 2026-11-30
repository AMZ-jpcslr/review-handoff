# Intent

## 目的
AIが書いたコードのレビューと検証を楽にするスキルのMVPを作る(北岡さんの依頼「証拠付きハンドオフ」案で進める)。

## 受け入れ条件
- AC1: SKILL.md が、着手時の intent、完了時の HANDOFF、verify の手順をエージェントが迷わず辿れる形で書かれている
- AC2: verify_handoff.py が、主張コマンドの再実行・ACとの対応漏れ・差分の説明漏れ・未検証節の欠落を検出する
- AC3: verify_handoff.py が Python 3.9+ の標準ライブラリだけで動き、Windows(cp932)でも日本語を出力できる
- AC4: このリポジトリ自身の HANDOFF が verify を FAIL なしで通る

## 触らない範囲
- my-design-skill リポジトリ(design-taste)は変更しない
