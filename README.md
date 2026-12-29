# Claude Code の effort、設定と実際の値を照合する

effort を書ける場所ごとに `claude -p` を 1 回走らせ、セッションのログに残った effort と照合するスクリプト。
手元のログを集計するだけの読み取り専用モードもある。

- `audit.py`: 手元のログを集計する。API は呼ばない
- `probe.py`: 使い捨ての設定で 27 ケースを走らせて照合する。API を呼ぶ
- `effort_log.py`: ログの読み取り(上の 2 つが使う)

## 前提

- Python 3.11 以上(標準ライブラリだけで動く。`requirements.txt` はテスト用)
- Claude Code 2.1.358 で確認した
- `probe.py` は設定ディレクトリを一時的なものに差し替えるので、`~/.claude` に保存されたログイン情報を使えない場合がある。その場合は `ANTHROPIC_API_KEY` などの環境変数で認証する

## 動かし方

```bash
git clone https://github.com/liatris000/liatris-20270101-effective-effort-check.git
cd liatris-20270101-effective-effort-check

# 手元のログを集計する(読み取りだけ)
python3 audit.py --days 7

# high のつもりなら、high 以外で走ったセッションを出す(あれば終了コード 1)
python3 audit.py --days 7 --expect high

# ケースの一覧だけ見る(API を呼ばない)
python3 probe.py --dry-run

# 照合する(API を呼ぶ。1 ケースにつき短い応答が 1〜3 回)
python3 probe.py

# テスト
python3 -m pip install -r requirements.txt
python3 -m pytest -q
```

## 期待される出力

`python3 probe.py`(2026-12-29 に実行)。予想の列は、公式ドキュメントの記述から実行前に決めた値。

```text
2.1.358 (Claude Code)

| ケース | モデル | 書いた値 | 予想 | ログの値 | 一致 |
|---|---|---|---|---|---|
| none | claude-opus-5-6 | なし | medium | medium | ○ |
| user-top | claude-opus-5-6 | ユーザー設定 effortLevel: high | medium | medium | ○ |
| user-old-model | claude-opus-5-6 | ユーザー設定 modelSettings.claude-opus-5-5: high | medium | medium | ○ |
| user-model | claude-opus-5-6 | ユーザー設定 modelSettings.claude-opus-5-6: high | high | high | ○ |
| project-top | claude-opus-5-6 | プロジェクト設定 effortLevel: high | high | high | ○ |
| flag | claude-opus-5-6 | --effort high | high | high | ○ |
| none | claude-sonnet-5-6 | なし | medium | medium | ○ |
| user-top | claude-sonnet-5-6 | ユーザー設定 effortLevel: high | medium | medium | ○ |
| user-old-model | claude-sonnet-5-6 | ユーザー設定 modelSettings.claude-sonnet-5-5: high | medium | medium | ○ |
| user-model | claude-sonnet-5-6 | ユーザー設定 modelSettings.claude-sonnet-5-6: high | high | high | ○ |
| project-top | claude-sonnet-5-6 | プロジェクト設定 effortLevel: high | high | high | ○ |
| flag | claude-sonnet-5-6 | --effort high | high | high | ○ |
| user-top-old | claude-opus-4-8 | ユーザー設定 effortLevel: low | low | low | ○ |
| env-auto | claude-opus-5-6 | CLAUDE_CODE_EFFORT_LEVEL=auto | (なし) | (なし) | ○ |
| local-top | claude-opus-5-6 | settings.local.json effortLevel: high | high | high | ○ |
| settings-flag | claude-opus-5-6 | --settings effortLevel: high | high | high | ○ |
| project-max | claude-opus-5-6 | プロジェクト設定 effortLevel: max | medium | medium | ○ |
| project-vs-user-model | claude-opus-5-6 | プロジェクト設定 effortLevel: high + ユーザー設定 modelSettings.claude-opus-5-6: low | high | high | ○ |
| flag-vs-project | claude-opus-5-6 | --effort low + プロジェクト設定 effortLevel: high | low | low | ○ |
| env-vs-flag | claude-opus-5-6 | CLAUDE_CODE_EFFORT_LEVEL=high + --effort low | high | high | ○ |
| cap-vs-flag | claude-opus-5-6 | ユーザー設定 maxEffortLevel: medium + --effort high | medium | medium | ○ |
| skill-vs-flag | claude-opus-5-6 | skill の effort: low + --effort high | low | low | ○ |
| env-vs-skill | claude-opus-5-6 | CLAUDE_CODE_EFFORT_LEVEL=high + skill の effort: low | high | high | ○ |
| agent-vs-flag | claude-opus-5-6 | subagent の effort: low + --effort high | high / sub: low | high / sub: low | ○ |
| env-vs-agent | claude-opus-5-6 | CLAUDE_CODE_EFFORT_LEVEL=high + subagent の effort: low | high / sub: high | high / sub: high | ○ |
| agent-inherit | claude-opus-5-6 | --effort high(subagent は指定なし) | high / sub: high | high / sub: high | ○ |
| agent-other-model | claude-opus-5-6 | --effort high(subagent は model: sonnet だけ) | high / sub: medium | high / sub: medium | ○ |
```

`sub:` は subagent のログの値。`(なし)` はログに `effort` が無いことを示す。

`python3 -m pytest -q`:

```text
9 passed
```

## 確かめていない範囲

- 対話セッションの `/effort` や `/model` で保存した場合(`-p` では保存されないため)
- 管理設定(managed settings)と、組織の effort の上限
- Bedrock など、Anthropic API 以外の提供元
- `~/.claude` に保存したログイン情報での `probe.py` の実行(環境側で認証されたコンテナで動かした)
- ログの `effort` が、API に送られた値と同じかどうか(通信の中身は見ていない)
- 各ケースは 1〜3 回の実行。応答の品質や費用は比べていない

## 記事

https://zenn.dev/liatris/articles/20270101-effective-effort-check

## License

MIT
