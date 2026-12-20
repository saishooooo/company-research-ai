"""Exercise the report stages independently, without network access or API calls."""

import pytest

from citation_validator import SourcePages, verified_sections, verify_generated_lines
from company_profile import extract_official_company_name, extract_representative_fact, profile_lines
from report_formatter import ReportSections, format_report


def source_pages(*entries):
    urls, sections = [], []
    for number, (path, body) in enumerate(entries, start=1):
        url = f"https://example.invalid/{path}"
        urls.append(url)
        sections.append(f"【出典番号: 出典{number} / URL: {url}】\n{body}")
    return SourcePages.parse("\n".join(sections), "\n".join(urls))


def test_case_company_and_employee_count_are_not_profile_facts():
    pages = source_pages(
        ("cases/1", "社名：株式会社取引先\n代表者：鈴木一郎\n従業員数：500名"),
        ("", "社名：株式会社旧社名\n代表者：伊藤太郎"),
        ("company", "社名：株式会社蒼空\n代表者：山田花子\n従業員数：35名"),
    )
    assert extract_official_company_name(pages) == (3, "株式会社蒼空")
    assert extract_representative_fact(pages) == (3, "山田花子", "代表者：山田花子")
    assert profile_lines(pages)[0] == "- 企業規模:「従業員数：35名」[出典3]"


@pytest.mark.parametrize("body", [
    "社名：株式会社導入先\n代表者：鈴木一郎\n従業員数：500名",
    "導入先企業の従業員数は500名です。",
    "導入先企業の社員数：350人",
    "導入先の従業員500名",
    "導入先には350人の社員が在籍しています。",
    "導入先企業の紹介\nイベント参加者：350人",
])
def test_unrelated_headcounts_are_not_adoption_counts(body):
    lines = profile_lines(source_pages(("cases/1", body)))
    assert "- 導入実績の数値: 確認したページからは分かりません。" in lines


def test_adoption_count_with_a_separate_staff_count_keeps_only_its_own_evidence():
    body = "従業員数：500名\n全国120社が利用しています。"
    lines = profile_lines(source_pages(("company", body)))
    assert "- 企業規模:「従業員数：500名」[出典1]" in lines
    assert "- 導入実績の数値:「全国120社が利用しています。」[出典1]" in lines


def test_labeled_adoption_count_can_still_span_two_lines():
    body = "従業員数：500名\nサービス導入社数\n120社"
    lines = profile_lines(source_pages(("company", body)))
    assert "- 導入実績の数値:「サービス導入社数120社」[出典1]" in lines


def test_model_and_generated_quotes_are_both_checked_before_linking():
    pages = source_pages(("", "会社案内"), ("business", "センサーの 製造を行います。"))
    report = (
        "## 会社の事業\n"
        "- 「センサーの製造を行います。」[出典1]\n"
        "- 「機械の販売を行います。」[出典1]"
    )
    verified = verified_sections(report, pages.normalized)
    assert verified == "## 会社の事業\n- 「センサーの製造を行います。」[出典2]"
    enriched = verified + "\n- 「根拠のない補足」[出典2]"
    checked = "\n".join(verify_generated_lines(enriched, pages.normalized))
    assert format_report(checked, pages.urls) == (
        "## 会社の事業\n- 「センサーの製造を行います。」[出典2](https://example.invalid/business)"
    )


def test_section_edits_preserve_other_content_and_hide_empty_headings():
    report = ReportSections("## 会社の事業\n## 主なサービス\n- 説明")
    report.set("代表者", ["- 変更前"], insert_before="主なサービス")
    report.set("代表者", ["- 変更後"])
    assert report.get("主なサービス") == ["- 説明"]
    assert format_report(report.text, []) == "## 代表者\n- 変更後\n## 主なサービス\n- 説明"
