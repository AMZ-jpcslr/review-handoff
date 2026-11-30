# Handoff

## 要約
taste_lib.py に force_utf8_stdio() を追加し、check_profile.py と extract_tokens.py の main 冒頭で呼ぶ。make_probe.py は taste_lib を import していないため同じ処理を main に直接書いた。計4ファイル +20行。

## 判断ログ
- 判断: 環境変数(PYTHONUTF8)の案内ではなく、スクリプト側で stdout を UTF-8 に切り替える
  - 理由: ユーザーが毎回設定しなくて済む。Python 3.7+ の reconfigure で足りる
  - 捨てた案: README に PYTHONUTF8=1 を書く(忘れると同じ問題が再発)
- 判断: make_probe.py には taste_lib の import を足さず、同じ4行を複製した
  - 理由: make_probe.py は単体で動く作りになっており、依存を増やしたくなかった
  - 捨てた案: taste_lib を import する(sys.path 操作も増える)
- 判断: 切り替えは import 時ではなく main() の中で行う
  - 理由: ライブラリとして import されたときに呼び出し側の stdout を書き換えないため

## 主張と証拠

```claim
id: C1
criteria: AC1
claim: 3スクリプトの --help が cp932 環境でも UTF-8 の日本語を出す
cmd: for s in check_profile extract_tokens make_probe; do PYTHONIOENCODING=cp932 python3 design-taste/scripts/$s.py --help | python3 -c "import sys; t=sys.stdin.buffer.read().decode('utf-8'); print(sys.argv[1], 'utf8-ok', any(ord(c)>0x3000 for c in t))" $s; done
expect_contains: check_profile utf8-ok True
expect_contains: extract_tokens utf8-ok True
expect_contains: make_probe utf8-ok True
```

```claim
id: C2
criteria: AC2
claim: check_profile.py の通常出力が変更前と完全に一致する
cmd: python3 design-taste/scripts/check_profile.py --profile design-taste/examples/profile-example.md /mnt/project-files/design-taste-eval/gen/p1_A.html 2>&1 | diff - /tmp/claude-0/-home-claude/f8eddf1a-dd2c-5004-a02e-28023da70ce3/scratchpad/before.txt && echo identical
expect_contains: identical
```

```claim
id: C3
criteria: AC3
claim: 新しい import は標準ライブラリの sys のみ
cmd: git diff -U0 -- design-taste/scripts | grep -E '^\+\s*(import|from) ' 
expect_contains: import sys
expect_not_contains: from taste_lib import (
```

## リスク地図
- [中] design-taste/scripts/make_probe.py:208 — 同じ処理を複製した。taste_lib 側を直したときに片方だけ直る恐れ
- [低] design-taste/scripts/taste_lib.py:13 — reconfigure が使えない stdout(テストランナーの差し替え等)は黙って無視している

## 未検証
- Windows 実機のコンソール(PowerShell / cmd)での表示。PYTHONIOENCODING=cp932 で模擬しただけ
- 出力をファイルにリダイレクトした場合、以前は cp932 で保存されていたものが UTF-8 になる。これに依存する使い方があるかは未確認
