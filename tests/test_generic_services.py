"""Company-independent extraction of service descriptions from numbered sources."""
import pytest

from analysis_core import validate_report_citations


def _services(source, url="https://sample.invalid/", company_name="サンプル株式会社"):
    report = validate_report_citations(
        "## 主なサービス\n- 確認したページからは分かりません。",
        f"【出典番号: 出典1 / URL: {url}】\n{source}",
        url,
        company_name=company_name,
    )
    return report.split("## 主なサービス", 1)[1].split("\n## ", 1)[0].strip()


@pytest.mark.parametrize("url", ["https://limehair.jp/", "https://sample.invalid/apps/"])
def test_app_description_does_not_depend_on_domain(url):
    quote = "現場のリアルな体験から生まれた美容師や理容師の為のカルテ＆予約管理ができるアプリです。"
    assert _services(quote, url) == (
        f"- 美容師・理容師向けカルテ／予約管理アプリ:「{quote}」[出典1]({url})"
    )


def test_app_label_comes_only_from_the_stated_audience_and_features():
    quote = "現場での要望から生まれた看護師や介護士のための訪問記録と予定管理ができるアプリです。"
    assert _services(quote) == (
        f"- 看護師・介護士向け訪問記録／予定管理アプリ:「{quote}」[出典1](https://sample.invalid/)"
    )


@pytest.mark.parametrize("description", [
    "他社が提供する看護師や介護士のための訪問記録と予定管理ができるアプリです。",
    "看護師や介護士のための訪問記録と予定管理ができるアプリではありません。",
    "現場のリアルな体験から生まれた美容師や理容師の為のカルテ＆予約管理ができるアプリです。提供は終了しました。",
])
def test_no_inferred_app_on_comparisons_or_discontinued_offers(description):
    assert "[出典" not in _services(description, "https://limehair.jp/")


def test_company_input_does_not_invent_a_brand_for_an_unnamed_app():
    source = "現場での利用を想定して、カルテと予約の状況をまとめて管理できるアプリです。"
    assert "LiME" not in _services(source, company_name="株式会社LiME")


def test_legacy_url_does_not_establish_an_online_store_feature():
    source = "商品を選んで顧客にURLを送るための管理ツールを提供しています。"
    assert "店販EC" not in _services(source, "https://sample.invalid/salonform-ec/")


def test_validation_corrects_number_and_keeps_only_backed_quotes():
    urls = ["https://sample.invalid/", "https://sample.invalid/services/"]
    evidence = (
        f"【出典番号: 出典1 / URL: {urls[0]}】\nお問い合わせはこちら。\n"
        f"【出典番号: 出典2 / URL: {urls[1]}】\n"
        "製造業向けの生産管理ツール「工程記録」を提供しています。"
    )
    result = validate_report_citations(
        "商品・サービス：工程記録：製造業の支援（根拠：「製造業向けの生産 管理ツール「工程記録」を提供しています。」と記載されています[出典1]）\n"
        "- 架空のサービス：「提供していない機能を開発しています。」[出典1]",
        evidence, "\n".join(urls),
    )
    assert "## 主なサービス" in result
    assert f"「製造業向けの生産管理ツール「工程記録」を提供しています。」[出典2]({urls[1]})" in result
    assert "架空のサービス" not in result


@pytest.mark.parametrize("heading", ["導入事例", "導入実績", "Case Studies", "Case study"])
def test_case_heading_quotes_the_original_wording(heading):
    url = "https://sample.invalid/customers/"
    report = validate_report_citations(
        "## 会社の事業\n- 不明",
        f"【出典番号: 出典1 / URL: {url}】\n{heading}\nお問い合わせ",
        url,
    )
    assert f"「{heading}」[出典1]({url})" in report
    if heading != "導入実績":
        assert "「導入実績」" not in report


def test_check_supplementary_text_before_creating_links():
    from analysis_core import _verify_generated_lines
    lines = [
        "## 会社の事業",
        "- 「実在の製品」[出典1]",
        "- 「未確認の製品」[出典1]",
        "- 「実在の製品」[出典1]と「未確認の製品」[出典2]",
    ]
    assert list(_verify_generated_lines("\n".join(lines), {1: "実在の製品"})) == lines[:2]


@pytest.mark.parametrize("count", [1, 2, 10])
def test_prompt_and_evidence_use_only_requested_pages(count):
    import re
    from analysis_core import make_prompt
    urls = [f"https://example.invalid/page{i}/" for i in range(count)]
    text = "製造と保守を行います。"
    prompt, evidence, sources = make_prompt("試験会社", text, "\n".join(urls))
    assert re.findall(r"https?://\S+", prompt) == urls
    assert sources.splitlines() == urls
    assert evidence == text
