from scripts.verify_live_sites import _audit_report


def test_live_audit_finds_evidence_quote_after_nested_product_or_motto_quotes():
    url = "https://example.test/company/"
    quotes = (
        "SmartHRの企画・開発・運営・販売",
        "We support SaaS adoption and our ‘Liberation of Technology’ philosophy.",
    )
    evidence = f"【出典番号: 出典1 / URL: {url}】\n" + " ".join(quotes)
    report = (
        "## 会社の事業\n"
        "- SmartHRという製品を提供する（根拠:「SmartHRの企画・開発・運営・販売」"
        f"[出典1]({url})）\n"
        "- HENNGEは“Liberation of Technology”を掲げる"
        "（根拠:「We support SaaS adoption and our ‘Liberation of Technology’ philosophy.」"
        f"[出典1]({url})）"
    )

    audit = _audit_report(report, evidence, url)

    assert audit["all_quotes_exist_on_linked_page"]
    assert [item["quote"] for item in audit["citations"]] == list(quotes)


def test_live_audit_normalizes_accessibility_link_text_like_the_app():
    url = "https://smarthr.co.jp/company/"
    evidence = (
        f"【出典番号: 出典1 / URL: {url}】\n"
        "事業内容SmartHR外部サイトを新しいウィンドウ、またはタブで開きます。"
        "の企画・開発・運営・販売"
    )
    quote = "SmartHRの企画・開発・運営・販売"
    report = (
        "## 会社の事業\n"
        f"- 会社の事業内容（根拠:「{quote}」[出典1]({url})）"
    )

    audit = _audit_report(report, evidence, url)

    assert audit["all_quotes_exist_on_linked_page"]


def test_live_audit_accepts_verified_quotes_and_field_level_unknowns():
    url = "https://example.test/company/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\nクラウドサービスを提供しています。"
    report = (
        "## 会社の事業\n"
        f"- 「クラウドサービスを提供しています。」[出典1]({url})\n"
        "## 代表者\n"
        "- 代表者: 確認したページからは分かりません。\n"
        "## 主なサービス\n"
        "- 確認したページからは、商品名と提供内容の組み合わせを確認できませんでした。\n"
        "## 顧客・対象市場\n"
        "- 公式ページに記載された対象: 確認したページからは分かりません。\n"
        "- 業界・利用現場: 確認したページからは分かりません。\n"
        "## 新規事業・最近の動き\n"
        "- 確認したページからは分かりません。\n"
        "## 企業規模・導入実績・事業特性\n"
        "- 企業規模: 確認したページからは分かりません。\n"
        "- 導入実績の数値: 確認したページからは分かりません。\n"
        "- 公開導入事例: 確認したページからは分かりません。\n"
        "- 事業特性: 確認したページからは分かりません。\n"
    )

    audit = _audit_report(report, evidence, url)

    assert audit["all_citations_link_to_numbered_page"]
    assert audit["all_quotes_exist_on_linked_page"]
    assert audit["all_claim_lines_cited_or_explicitly_unknown"]
    assert not audit["missing_required_sections"]
    assert audit["all_key_fields_supported_or_unknown"]
    assert set(audit["field_checks"].values()) == {"quoted", "explicit_unknown"}


def test_live_audit_accepts_deterministic_unknown_fallback_lines():
    url = "https://example.test/company/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n本文です。"
    report = (
        "## 顧客・対象市場\n"
        "- 公式ページに記載された対象: 確認したページからは分かりません。"
    )

    audit = _audit_report(report, evidence, url)

    assert audit["all_claim_lines_cited_or_explicitly_unknown"]


def test_live_audit_does_not_accept_a_claim_just_because_it_ends_with_unknown():
    url = "https://example.test/company/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n会社情報です。"
    report = (
        "## 会社の事業\n"
        "- 同社は市場トップで売上100億円ですが、公開情報からは分かりません。"
    )

    audit = _audit_report(report, evidence, url)

    assert not audit["all_claim_lines_cited_or_explicitly_unknown"]
    assert audit["uncited_claim_lines"]
    assert not audit["all_key_fields_supported_or_unknown"]
    assert audit["field_checks"]["company_business"] == "missing_or_unsupported"


def test_official_company_name_alone_does_not_count_as_business_description():
    url = "https://example.test/company/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\nExample Corporation"
    report = (
        "## 会社の事業\n"
        f"- 公式ページ記載の会社名:「Example Corporation」[出典1]({url})"
    )

    audit = _audit_report(report, evidence, url)

    assert audit["field_checks"]["company_business"] == "missing_or_unsupported"
    assert not audit["all_key_fields_supported_or_unknown"]


def test_live_audit_flags_navigation_copy_in_service_list():
    url = "https://example.test/business/products/"
    quote = "適応製品かんたんチェック（新しいウィンドウ）もご利用ください。"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n{quote}"
    report = (
        "## 主なサービス\n"
        f"- また、:「{quote}」[出典1]({url})"
    )

    audit = _audit_report(report, evidence, url)

    assert not audit["all_service_lines_pass_basic_quality_checks"]
    assert {item["type"] for item in audit["service_quality_issues"]} == {
        "navigation_or_accessibility_text",
        "generic_service_label",
    }


def test_live_audit_flags_unknown_service_with_evidence_and_english_clause_label():
    url = "https://example.test/service/"
    quote = "NVIDIA RTX taps into AI and ray tracing to deliver realism in graphics."
    evidence = f"【出典番号: 出典1 / URL: {url}】\n{quote}"
    report = (
        "## 主なサービス\n"
        f"- NVIDIA RTX: 確認したページからは分からない（根拠:「{quote}」[出典1]({url})）\n"
        f"- Within:「{quote}」[出典1]({url})"
    )

    audit = _audit_report(report, evidence, url)

    assert not audit["all_service_lines_pass_basic_quality_checks"]
    assert {item["type"] for item in audit["service_quality_issues"]} == {
        "unknown_with_service_quote",
        "generic_service_label",
    }


def test_live_audit_flags_more_than_four_services():
    url = "https://example.test/service/"
    quote = "A product description for a business service."
    evidence = f"【出典番号: 出典1 / URL: {url}】\n{quote}"
    report = (
        "## 主なサービス\n"
        + "\n".join(
            f"- Product {index}:「{quote}」[出典1]({url})"
            for index in range(1, 6)
        )
    )

    audit = _audit_report(report, evidence, url)

    assert audit["service_item_count"] == 5
    assert not audit["at_most_four_services"]
    assert {item["type"] for item in audit["service_quality_issues"]} == {
        "too_many_service_items"
    }


def test_unknown_report_has_no_verified_citations():
    url = "https://example.test/company/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n本文です。"
    result = _audit_report("## 会社の事業\n- 確認したページからは分かりません。", evidence, url)

    assert result["citation_count"] == 0
    assert not result["all_citations_link_to_numbered_page"]
    assert not result["all_quotes_exist_on_linked_page"]
    assert result["all_claim_lines_cited_or_explicitly_unknown"]


def test_revalidate_existing_report_uses_company_urls_only(tmp_path, monkeypatch):
    import json
    import sys
    from scripts import verify_live_sites as verification

    case = {"company": "サンプル工業", "case": "サービス紹介", "url": "https://example.test/"}
    cases = tmp_path / "cases.json"
    results = tmp_path / "results.json"
    business = "工場向けの生産管理システムを開発しています。"
    service = "製造工程を可視化する生産管理サービス「サンプル工程表」を提供しています。"
    raw = (
        f"## 会社の事業\n- 「{business}」[出典1]\n"
        f"## 主なサービス\n- サンプル工程表：製造工程を可視化（根拠：「{service}」[出典2]）"
    )
    cases.write_text(json.dumps([case]), encoding="utf-8")
    results.write_text(json.dumps([{**case, "raw_report": raw}]), encoding="utf-8")
    monkeypatch.setattr(
        verification, "fetch_company_pages",
        lambda url: (f"【出典番号: 出典1 / URL: {url}】\n{business}", url),
    )
    monkeypatch.setattr(sys, "argv", [
        "verify_live_sites.py", "--cases", str(cases), "--results", str(results),
        "--revalidate-existing",
    ])
    verification.main()
    audit = json.loads(results.read_text(encoding="utf-8"))[0]["audit"]
    assert audit["report_status"] == "部分取得"
