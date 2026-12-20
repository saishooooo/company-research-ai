"""An exact quote is necessary but cannot certify a model's summary."""
from pathlib import Path
from unittest.mock import Mock

import pytest
from google import genai
from streamlit.testing.v1 import AppTest

import site_fetcher
import usage_history
from analysis_core import validate_report_citations
from citation_validator import verified_sections, verify_generated_lines
from report_quality import INSUFFICIENT, PARTIAL, classify_report

URL = "https://target-check.invalid/company"
BUSINESS = "工場向けの生産管理システムを開発しています。"
SERVICE = "製造工程を可視化する生産管理サービス「サンプル工程表」を提供しています。"
PAGES = f"【出典番号: 出典1 / URL: {URL}】\n{BUSINESS}\n{SERVICE}"
REPORT = (
    f"## 会社の事業\n- サンプル工業は病院向けの予約システムを開発しています。（根拠:「{BUSINESS}」[出典1]）\n"
    f"## 主なサービス\n- サンプル工程表：製造工程を可視化（根拠:「{SERVICE}」[出典1]）"
)


@pytest.mark.parametrize("subject", ["サンプル工業は", "サンプル工業は、", ""])
def test_hide_mismatched_summary_but_keep_the_quote_and_link(subject):
    report = validate_report_citations(REPORT.replace("サンプル工業は", subject), PAGES, URL)
    assert "病院" not in report
    line = next(line for line in report.splitlines() if line.startswith("- 【要確認】"))
    assert f"「{BUSINESS}」[出典1]({URL})" in line
    assert classify_report(report, URL) == PARTIAL
    assert classify_report(report.split("## 主なサービス")[0], URL) == INSUFFICIENT


@pytest.mark.parametrize("claim, source", [
    ("工場向け", "工場向け"),
    ("工場向け", "半導体工場向け"),
    ("病院の予約システム", "工場向け"),  # An unrelated error this rule cannot detect.
    ("病院向け", "製造業で利用"),
    ("工場向け", "工場・病院向け"),
    ("工場向け", "工場向けと病院向け"),
])
def test_skip_matching_or_ambiguous_targets(claim, source):
    line = f"- {claim}の製品（根拠:「{source}の製品」[出典1]）"
    assert list(verify_generated_lines(line, {1: f"{source}の製品"})) == [line]


def test_separate_quotes_are_not_compared_as_one_target():
    line = "- 病院向け「工場向け」[出典1]「病院向け」[出典2]"
    assert list(verify_generated_lines(line, {1: "工場向け", 2: "病院向け"})) == [line]


def test_excerpts_cannot_be_cited_across_an_omission():
    pages = {1: "原文の前半〔中略〕後半の説明"}
    report = (
        "## 会社の事業\n- 「原文の前半〔中略〕後半の説明」[出典1]\n"
        "- 「原文の前半後半の説明」[出典1]\n- 「後半の説明」[出典1]"
    )
    expected = "## 会社の事業\n- 「後半の説明」[出典1]"
    assert verified_sections(report, pages) == expected
    assert "\n".join(verify_generated_lines(report, pages)) == expected


def test_review_badge_and_history_use_the_real_validator(monkeypatch, tmp_path):
    monkeypatch.setattr(usage_history, "uses_mysql", lambda config=None: False)
    monkeypatch.setattr(usage_history, "DEFAULT_SQLITE_PATH", tmp_path / "target.db")
    monkeypatch.setattr(site_fetcher, "fetch_company_pages", lambda _: (PAGES, URL))
    client = Mock()
    client.models.generate_content.return_value.text = REPORT
    monkeypatch.setattr(genai, "Client", Mock(return_value=client))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    email = "target@example.invalid"
    app.secrets["access"] = {"allowed_emails": [email]}
    app.secrets["GEMINI_API_KEY"] = "target-check-test"
    app.user = {"is_logged_in": True, "email": email}
    app.run()
    app.text_input(key="company_url_input").set_value(URL)
    next(b for b in app.button if "入力URL" in b.label).click().run()
    assert not app.exception
    assert not app.success and "部分取得" in app.info[0].value
    assert "要確認" in app.warning[0].value
    line = next(item.value for item in app.markdown if BUSINESS in item.value)
    assert "[要確認]" in line and "[引用あり]" not in line and "病院" not in line
    assert usage_history.get_usage_history()[0]["結果"] == PARTIAL
