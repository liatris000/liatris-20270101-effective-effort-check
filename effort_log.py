"""Claude Code のセッションログ(jsonl)から、リクエストごとの effort を読む。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Request:
    session_id: str
    model: str
    effort: str  # 記録が無いときは "(なし)"
    is_subagent: bool
    timestamp: str
    version: str


def read_requests(path: Path) -> Iterator[Request]:
    """1 リクエストを 1 件として返す。

    1 回の応答は複数行に分かれて記録されるので、message.id で重複を除く。
    """
    seen: set[str] = set()
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # 書き込み途中の行
            if not isinstance(row, dict) or row.get("type") != "assistant":
                continue
            message = row.get("message") or {}
            model = message.get("model", "")
            if not model or model == "<synthetic>":
                continue  # API を呼ばずに作られた行(エラー表示など)
            key = message.get("id") or row.get("uuid", "")
            if key in seen:
                continue
            seen.add(key)
            yield Request(
                session_id=row.get("sessionId", ""),
                model=model,
                effort=row.get("effort") or "(なし)",
                is_subagent=bool(row.get("isSidechain")),
                timestamp=row.get("timestamp", ""),
                version=row.get("version", ""),
            )


def read_tree(root: Path) -> list[Request]:
    """root 以下の jsonl を全部読む。subagent のログは別ファイルなので再帰で探す。"""
    return [r for path in sorted(root.rglob("*.jsonl")) for r in read_requests(path)]
