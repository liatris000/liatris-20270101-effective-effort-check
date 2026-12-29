"""手元のセッションログを集計する。読み取りだけで、API は呼ばない。

python3 audit.py --days 7
python3 audit.py --days 7 --expect high   # high 以外で走ったセッションがあれば終了コード 1
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from effort_log import Request, read_tree


def default_root() -> Path:
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(config) if config else Path.home() / ".claude") / "projects"


def since(requests: list[Request], cutoff: datetime) -> list[Request]:
    def when(r: Request) -> datetime:
        return datetime.fromisoformat(r.timestamp.replace("Z", "+00:00"))

    return [r for r in requests if r.timestamp and when(r) >= cutoff]


def summarize(requests: list[Request]) -> list[tuple[str, str, str, int]]:
    counts = Counter((r.model, "subagent" if r.is_subagent else "本体", r.effort) for r in requests)
    return [(*key, n) for key, n in sorted(counts.items())]


def mismatches(requests: list[Request], expect: str) -> list[tuple[str, str, str, int]]:
    """本体のリクエストのうち、expect 以外で走ったものをセッション単位で返す。"""
    counts = Counter(
        (r.session_id, r.model, r.effort) for r in requests if not r.is_subagent and r.effort != expect
    )
    return [(*key, n) for key, n in sorted(counts.items())]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=default_root(), help="ログのディレクトリ")
    parser.add_argument("--days", type=float, default=7)
    parser.add_argument("--expect", choices=["low", "medium", "high", "xhigh", "max"])
    args = parser.parse_args(argv)

    requests = since(read_tree(args.root), datetime.now(timezone.utc) - timedelta(days=args.days))
    if not requests:
        print(f"対象のリクエストがありません: {args.root}", file=sys.stderr)
        return 2

    print("| モデル | 場所 | effort | リクエスト数 |\n|---|---|---|---|")
    for model, place, effort, n in summarize(requests):
        print(f"| {model} | {place} | {effort} | {n} |")

    if not args.expect:
        return 0
    bad = mismatches(requests, args.expect)
    print(f"\n{args.expect} 以外で走った本体のセッション: {len({b[0] for b in bad})}")
    for session, model, effort, n in bad:
        print(f"- {session} {model} {effort} ({n} 件)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
