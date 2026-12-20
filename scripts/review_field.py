"""初見企業の調査時間と正確さを記録する。通信・API呼び出しは行わない。

prepare で割り当てた順に、社名の提示から事業・主力サービスを根拠付きで
説明できるまでを計時する。制限時間も両方式で揃え、失敗時も時間を残す。
調査後に field_cases.json と公式ページを見て採点する。未判定は空欄。
--reports は別の試験。既知のURLから生成した回答を人が検証する。
"""

import argparse
import csv
import json
import math
from pathlib import Path
import random
from statistics import median

CASES = Path(__file__).with_name("field_cases.json")
METHODS = ("手作業", "アプリ")
FIXED = "URL指定"
QUESTIONS = ("公式サイト正解", "事業正解", "主力サービス正解", "誤情報あり")
FIELDS = ("企業名", "方式", "状態", "所要秒", "選んだURL", "回答", *QUESTIONS)
AUDIT = ("引用一致件数", "引用総数")


def trial_rows(companies, seed=42, swap=False):
    # No URL, answer key or reference hints in the timed trial.
    order = list(companies)
    rng = random.Random(seed)
    rng.shuffle(order)
    start = rng.randrange(2) + int(swap)
    return [{"企業名": name, "方式": METHODS[(i + start) % 2]}
            for i, name in enumerate(order)]


def review_rows(cases, reports):
    indexed = {(r["company"], r["url"]): r for r in reports}
    if len(indexed) != len(reports):
        raise ValueError("同じ会社・URLの出力が重複しています")
    rows = []
    for case in cases:
        row = {"企業名": case["company"], "方式": FIXED}
        rows.append(row)
        item = indexed.get((case["company"], case["url"]))
        if not item:
            continue
        if item.get("retrieval") in ("error", "no_useful_text") or item.get("analysis_error_type"):
            row["状態"] = "失敗"
            continue
        # A fetch-only run has no model output. It must not count as an answer.
        if item.get("retrieval") != "success" or "raw_report" not in item:
            continue
        answer = (item.get("report") or "").strip()
        if not item["raw_report"] or not answer:
            row["状態"] = "失敗"
            continue
        row["状態"] = "完了"
        # Never interpret external report text as a spreadsheet formula.
        row["回答"] = "'" + answer if answer[0] in "=+-@" else answer
        quotes = item.get("audit", {}).get("citations")
        if quotes is not None:
            row["引用総数"] = len(quotes)
            row["引用一致件数"] = sum(q["url_matches_number"] and q["quote_exists_on_linked_page"]
                                  for q in quotes)
    return rows


def fraction(n, total):
    return f"{n}/{total}（{n / total:.1%}）" if total else "未測定"


def summarize(rows, companies):
    """Rates only cover explicitly reviewed entries. Show failures alongside them."""
    if {r["企業名"] for r in rows} != set(companies) or len(rows) != len(companies):
        raise ValueError("企業名の重複・不足・相違があります。未実施でも行を残してください")
    methods = {r["方式"] for r in rows}
    if methods != {FIXED} and not methods <= set(METHODS):
        raise ValueError("方式を確認してください。URL指定と時間比較は別々に集計します")
    output = {}
    for method in sorted(methods):
        group = [r for r in rows if r["方式"] == method]
        times = []
        matched = total = 0
        for row in group:
            status = row["状態"]
            if status not in ("", "完了", "失敗"):
                raise ValueError("状態は完了、失敗、未実施なら空欄です")
            for key in QUESTIONS:
                if row[key] not in ("", "0", "1"):
                    raise ValueError(f"{key} は1か0、未判定なら空欄です")
                if row[key] and (not status or (status == "失敗" and key != "公式サイト正解")):
                    raise ValueError("回答の採点は完了行にのみ入力してください")
            if method != FIXED and row["所要秒"]:
                seconds = float(row["所要秒"])
                if not status or not math.isfinite(seconds) or seconds <= 0:
                    raise ValueError("所要秒は実施した行に正の秒数を入力してください")
                times.append(seconds)
            if method == FIXED and status == "完了" and any(row[k] for k in AUDIT):
                hits, count = (int(row[k]) for k in AUDIT)
                if not 0 <= hits <= count:
                    raise ValueError("引用件数が不正です")
                matched += hits
                total += count

        def count_status(status):
            return sum(r["状態"] == status for r in group)

        result = {"対象": len(group), "完了": count_status("完了"),
                  "失敗": count_status("失敗"), "未実施": count_status("")}
        if method == FIXED:
            result["引用一致（機械判定）"] = fraction(matched, total)
        else:
            result["計時件数（失敗含む）"] = len(times)
            result["所要秒の中央値（失敗含む）"] = median(times) if times else "未測定"
        for key in (QUESTIONS[1:] if method == FIXED else QUESTIONS):
            votes = [r[key] for r in group if r[key]]
            result[key + "（判定済みのみ）"] = fraction(votes.count("1"), len(votes))
        output[method] = result
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES, help="企業と採点用の参照情報")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="記録用CSVを新規作成")
    prepare.add_argument("--out", type=Path, required=True, help="未使用のCSVファイル名")
    prepare.add_argument("--seed", type=int, default=42, help="割当用の乱数シード")
    prepare.add_argument("--swap", action="store_true", help="別の人向けに手作業とアプリを入れ替える")
    prepare.add_argument("--reports", type=Path, help="verify_live_sites.py --analyze の結果JSON")
    commands.add_parser("summary", help="判定済みの件数を分母に集計").add_argument("csv", type=Path)
    args = parser.parse_args()
    try:
        cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
        names = [case["company"] for case in cases]
        if not names or len(set(names)) != len(names):
            raise ValueError("企業リストが空か、企業名が重複しています")
        if args.command == "summary":
            with args.csv.open(encoding="utf-8-sig", newline="") as stream:
                results = summarize(list(csv.DictReader(stream)), names)
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return
        if args.reports:
            rows = review_rows(cases, json.loads(args.reports.read_text(encoding="utf-8-sig")))
        else:
            rows = trial_rows(names, args.seed, args.swap)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS + AUDIT if args.reports else FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{args.out} に {len(rows)} 社を出力。採点は 1＝はい、0＝いいえ、空欄＝未判定です。")
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
