"""社名検索の候補を固定の公式ホストと照合する。候補URLにはアクセスしない。"""

import argparse
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter
from urllib.parse import urlsplit

from google import genai
from google.genai import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from company_search import find_official_site_candidates
from scripts.verify_live_sites import _get_api_key


def host(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Invalid website URL")
    return parsed.hostname.removeprefix("www.")


def check(cases, client=None):
    # Validate the entire panel before spending API calls. Pass only names into search.
    panel = [(case["company"].strip(), host(case["url"])) for case in cases]
    if not panel or any(not name for name, _ in panel):
        raise ValueError("企業名のないデータは使えません")
    rows = []
    for i, (name, expected) in enumerate(panel, 1):
        row = {"case_number": i, "status": "unmeasured"}
        rows.append(row)
        if client is None:
            continue
        start = perf_counter()
        try:
            candidates = find_official_site_candidates(client, name)
            hosts = [host(candidate["url"]) for candidate in candidates[:5]]
        except Exception:
            # Messages from external APIs can contain URLs and sensitive parameters.
            row["status"] = "error"
        else:
            row.update(status="measured", count=len(hosts),
                       rank=hosts.index(expected) + 1 if expected in hosts else None)
        row["seconds"] = round(perf_counter() - start, 3)

    measured = [r for r in rows if r["status"] == "measured"]
    first = sum(r["rank"] == 1 for r in measured)
    any_hit = sum(r["rank"] is not None for r in measured)
    n = len(measured)
    return {
        "summary": {
            "total": len(rows),
            "unmeasured": sum(r["status"] == "unmeasured" for r in rows),
            "errors": sum(r["status"] == "error" for r in rows),
            "measured": n,
            "no_candidates": sum(r["count"] == 0 for r in measured),
            "top1_hits": first,
            "top5_hits": any_hit,
            "top1_rate": first / n if n else None,
            "top5_rate": any_hit / n if n else None,
            "median_search_seconds": median(r["seconds"] for r in measured) if n else None,
        },
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("field_cases.json"))
    parser.add_argument("--results", type=Path, help="番号・順位・件数・所要時間と集計を保存する新規JSON")
    parser.add_argument("--search", action="store_true",
                        help="企業名をGeminiに送信して実際に検索する（API料金発生の可能性あり）")
    args = parser.parse_args()
    if args.results and args.results.exists():
        parser.error("保存先が既に存在します。別のファイル名を指定してください")
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        parser.error("検証対象のJSONを読み込めませんでした")
    client = None
    if args.search:
        try:
            client = genai.Client(
                api_key=_get_api_key(),
                http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=3)),
            )
        except Exception:
            parser.error("Geminiの初期化に失敗しました。.streamlit/secrets.toml の設定を確認してください")
    try:
        result = check(cases, client)
    except (ValueError, TypeError, KeyError, AttributeError):
        parser.error("検証対象の企業名・公式URLを確認してください")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    if args.results:
        try:
            args.results.parent.mkdir(parents=True, exist_ok=True)
            with args.results.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        except OSError:
            parser.error("検証結果を保存できませんでした")


if __name__ == "__main__":
    main()
