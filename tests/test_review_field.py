import csv
import json
import sys

import pytest

from scripts import review_field as review


def test_blind_assignment_is_balanced_and_reversible():
    names = [f"企業{i}" for i in range(20)]
    rows = review.trial_rows(names)
    swapped = review.trial_rows(names, swap=True)
    assert sorted(r["企業名"] for r in rows) == sorted(names)
    assert sum(r["方式"] == "アプリ" for r in rows) == 10
    for before, after in zip(rows, swapped):
        assert set(before) == {"企業名", "方式"}
        assert before["企業名"] == after["企業名"]
        assert before["方式"] != after["方式"]


def test_summary_includes_failures_and_distinguishes_unrated_from_zero():
    names = ["A", "B", "C", "D"]
    rows = [dict.fromkeys(review.FIELDS, "") | {"企業名": n, "方式": "手作業"} for n in names]
    rows[0].update(状態="完了", 所要秒="20", 回答="製品A", 事業正解="1", 誤情報あり="0")
    rows[1].update(状態="完了", 所要秒="15", 回答="製品B")
    rows[2].update(状態="失敗", 所要秒="90", 公式サイト正解="0")
    stats = review.summarize(rows, names)["手作業"]
    assert (stats["完了"], stats["失敗"], stats["未実施"]) == (2, 1, 1)
    assert stats["所要秒の中央値（失敗含む）"] == 20
    assert stats["事業正解（判定済みのみ）"] == "1/1（100.0%）"
    assert stats["主力サービス正解（判定済みのみ）"] == "未測定"
    assert stats["誤情報あり（判定済みのみ）"] == "0/1（0.0%）"
    assert stats["公式サイト正解（判定済みのみ）"] == "0/1（0.0%）"
    with pytest.raises(ValueError):
        review.summarize(rows[:-1], names)
    for bad in ("0", "-3", "nan", "inf"):
        with pytest.raises(ValueError):
            review.summarize([rows[0] | {"所要秒": bad}], names[:1])


def test_existing_reports_do_not_count_as_site_identification_or_human_reviews():
    cases = [{"company": n, "url": f"https://{n}.example/"} for n in "ABCDE"]
    quote = {"url_matches_number": True, "quote_exists_on_linked_page": True}
    report = dict(retrieval="success", raw_report="生成データ", report="=表計算式にしない",
                  audit={"citations": [quote, quote | {"url_matches_number": False}]})
    rows = review.review_rows(cases, [
        cases[0] | report,
        cases[1] | {"retrieval": "error"},
        cases[2] | {"retrieval": "success"},  # retrieval only
        cases[3] | report | {"raw_report": ""},
        cases[4] | report | {"url": "https://different.example/"}
    ])
    assert rows[0]["回答"].startswith("'=")
    normalized = [dict.fromkeys(review.FIELDS + review.AUDIT, "") | r for r in rows]
    result = review.summarize(normalized, list("ABCDE"))[review.FIXED]
    assert (result["完了"], result["失敗"], result["未実施"]) == (1, 2, 2)
    assert result["引用一致（機械判定）"] == "1/2（50.0%）"
    assert result["事業正解（判定済みのみ）"] == "未測定"
    assert not any("サイト" in key or "秒" in key for key in result)


def test_csv_round_trip_no_reference_leak_or_overwrite(tmp_path, monkeypatch, capsys):
    cases = tmp_path / "sample.json"
    cases.write_text('[{"company":"A","business":"秘密の回答"}]', encoding="utf-8")
    output = tmp_path / "trial.csv"
    argv = ["review_field.py", "--cases", str(cases)]
    monkeypatch.setattr(sys, "argv", argv + ["prepare", "--out", str(output)])
    review.main()
    with output.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["企業名"] == "A"
    assert not any(v for k, v in row.items() if k not in ("企業名", "方式"))
    with pytest.raises(SystemExit):
        review.main()
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", argv + ["summary", str(output)])
    review.main()
    assert json.loads(capsys.readouterr().out)[row["方式"]]["未実施"] == 1
