# Handoff

## 要約
評価用の eval/fault_injection.py(14シナリオ)と eval/REPORT.md、改善案 docs/roadmap.md、実タスクの HANDOFF 例 eval/real-task-handoff.md、自動生成の結果表 eval/results.md を追加。評価で見つけたバグ2件を review-handoff/scripts/verify_handoff.py で修正し、tests/test_verify_handoff.py に回帰テストを1件追加。

## 判断ログ
- 判断: 検出の判定は「基準状態(S00)でも出る指摘を差し引いた残り」で数える
  - 理由: 最初は基準状態の `__pycache__` の WARN を全シナリオが拾い、見かけ上 13/14 検出になっていた
- 判断: ディレクトリ言及は、`tests/` のように単独で書かれたものだけを数える
  - 理由: `shop/cart.py` の一部の `shop/` まで数えると、同じディレクトリの未説明ファイルが全部すり抜ける(S03)
- 判断: 差分の取得を claim 実行の前に移した
  - 理由: `--run` が作るキャッシュファイルを説明漏れとして誤検出していた
- 判断: 「触らない範囲」との照合などの新チェックは入れず、改善案に回した
  - 理由: 依頼は評価と提案で、新機能はまだ入れない

## 主張と証拠

```claim
id: C1
criteria: AC1
claim: 検出テストが動き、基準状態に誤検出がなく、14件中8件を検出する
cmd: python3 eval/fault_injection.py
expect_contains: S00 ◎ 誤検出なし
expect_contains: 検出 8/14
```

```claim
id: C2
criteria: AC2, AC3
claim: 単体テスト24件(ディレクトリ言及の回帰テストを含む)がすべて通る
cmd: python3 -m unittest discover -s tests
expect_contains: Ran 24 tests
expect_contains: OK
expect_not_contains: FAILED
```

```claim
id: C3
criteria: AC2
claim: S03(触らない範囲の無言変更)を WARN で捕まえる(修正前は見逃していた。修正前の再現は未保存)
cmd: python3 eval/fault_injection.py
expect_contains: S03 ○ 警告
```

```claim
id: C4
criteria: AC4
claim: REPORT.md を読み、検出結果の表・修正したバグ・実タスクの所見・未実施の項目が揃っていることを確認した
manual: eval/REPORT.md を通読
```

## リスク地図
- [中] review-handoff/scripts/verify_handoff.py:224 — ディレクトリ言及の正規表現。`./tests/` や日本語の直後に書かれたパスで期待どおりか
- [低] review-handoff/scripts/verify_handoff.py:282 — 差分取得を前に移した。--run なしの挙動は変わらないはず

## 未検証
- 検出テストのシナリオは筆者が作ったもので、実際のエージェントがつく嘘の分布を代表しているとは限らない
- 実タスクは1件のみ、書き手も評価者も同じ(このセッション)
- Windows 実機、Python 3.9
