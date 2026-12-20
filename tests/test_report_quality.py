import pytest

from report_quality import classify_report, report_counts

URL = "https://company.example/"
CITATION = f"「根拠となる本文」[出典1]({URL})"
BUSINESS = f"## 会社の事業\n- {CITATION}\n"
SERVICE = f"## 主なサービス\n- {CITATION}\n"


@pytest.mark.parametrize("report, expected", [
    (BUSINESS + SERVICE, "主要2項目取得"),
    (BUSINESS + BUSINESS, "部分取得"),
    (SERVICE, "部分取得"),
    ("## 代表者\n- 代表者: " + CITATION, "部分取得"),
    ("## 会社の事業\n- 記載なし", "情報不足"),
    (f"## 会社の事業\n- 公式ページ記載の会社名: {CITATION}", "情報不足"),
    ("## 任意の補足\n- " + CITATION, "情報不足"),
    (BUSINESS.replace("出典1", "出典2"), "情報不足"),
    (BUSINESS.replace(URL, "https://other.example/"), "情報不足"),
    (f"## 会社の事業\n- [出典1]({URL})", "情報不足"),
    (BUSINESS.replace("根拠となる本文", ""), "情報不足"),
    (BUSINESS.replace("根拠となる本文", "業務製品「例」を提供"), "部分取得"),
])
def test_classification_after_citation_validation(report, expected):
    assert classify_report(report, URL) == expected


def test_only_new_reports_count_towards_coverage():
    rows = [{"結果": s} for s in ("成功", "ページ取得エラー", "主要2項目取得", "情報不足")]
    assert report_counts(rows) == {"主要2項目取得": 1, "部分取得": 0, "情報不足": 1}
    assert sum(report_counts([{"結果": "成功"}]).values()) == 0


@pytest.mark.parametrize("connector", ["", "と記載されています"])
def test_validate_then_classify_with_real_report_format(connector):
    from analysis_core import validate_report_citations

    business = "工場向けの生産管理システムを開発しています。"
    service = "製造工程を可視化する生産管理サービス「サンプル工程表」を提供しています。"
    evidence = f"【出典番号: 出典1 / URL: {URL}】\n{business}\n{service}"
    report = (
        f"## 会社の事業\n- 「{business}」[出典1]\n"
        f"## 主なサービス\n- サンプル工程表：製造工程を可視化（根拠：「{service}」[出典1]）"
    )
    report = report.replace("」[出典1]", f"」{connector}[出典1]")
    valid = validate_report_citations(report, evidence, URL)
    assert classify_report(valid, URL) == "主要2項目取得"
    no_evidence = f"【出典番号: 出典1 / URL: {URL}】\nお問い合わせください。"
    rejected = validate_report_citations(report, no_evidence, URL)
    assert classify_report(rejected, URL) == "情報不足"
