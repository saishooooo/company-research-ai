"""Business descriptions that do not rely on a specific brand or hostname."""
import pytest

from analysis_core import validate_report_citations

UNKNOWN = "## 会社の事業\n- 確認したページからは分かりません。\n## 主なサービス\n- 不明"


def business(text, path="", report=UNKNOWN):
    url = f"https://demo.invalid/{path}"
    page = f"【出典番号: 出典1 / URL: {url}】\n{text}"
    result = validate_report_citations(report, page, url, company_name="テスト株式会社")
    return result.partition("## 会社の事業")[2].partition("\n## ")[0]


@pytest.mark.parametrize("body", [
    "私たちは注文したい人と農家をつなぐ「産直便」を展開しています。",
    "「青空工程表」は、工場の生産計画を一元管理できるクラウド型の業務管理サービスです。",
    "売上管理サービス「晴天」、原価計算サービス「星空」などを展開。",
])
def test_named_offering_recovered_as_a_literal_quote(body):
    assert f"「{body}」[出典1]" in business(body)


def test_short_profile_needs_an_activity_and_does_not_invent_a_product_category():
    assert "「青空帳の企画・開発・販売」[出典1]" in business("事業内容：青空帳の企画・開発・販売")
    assert "[出典" not in business("事業内容　青空帳")


@pytest.mark.parametrize("body,path", [
    ("「青空工程表」は工場で使われる業務管理サービスです。", "cases/12"),
    ("他社の製品「青空工程表」は工場で使われる業務管理サービスです。", ""),
    ("私たちは他社の製品「星空」を展開しています。", ""),
    ("「青空工程表」はすでに提供を終了した経費精算サービスです。", ""),
    ("「青空工程表」は来年から販売予定の経費精算サービスです。", ""),
    ("私たちは資料を読む人向けの「産直便」を展開しています。", "news/123"),
    ("事業内容：他社製品の企画・開発を停止", ""),
])
def test_comparison_examples_and_inactive_services_do_not_become_company_business(body, path):
    assert "[出典" not in business(body, path)
