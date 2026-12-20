from analysis_core import validate_report_citations


def _services(text, path="/business/products/"):
    url = f"https://example.invalid{path}"
    result = validate_report_citations(
        "## 主なサービス\n- 架空製品:「根拠のない説明」[出典1]",
        f"【出典番号: 出典1 / URL: {url}】\n{text}",
        url,
    )
    return result.split("## 主なサービス", 1)[1].split("\n## ", 1)[0].strip()


def test_product_directory_uses_each_actual_description():
    first = "生産計画の自動作成を実現する「星座計画」"
    second = "製造現場での資材管理を支援する「在庫記録」"
    services = _services(f"{first}、{second}を提供しています。")
    source = "[出典1](https://example.invalid/business/products/)"
    assert services.splitlines() == [
        f"- 星座計画:「{first}」{source}",
        f"- 在庫記録:「{second}」{source}",
    ]


def test_products_with_a_shared_description_keep_one_quote():
    quote = "業務の進捗管理を支援するツール「星座計画」と「在庫記録」"
    services = _services(f"{quote}を提供しています。")
    assert services == f"- 星座計画・在庫記録:「{quote}」[出典1](https://example.invalid/business/products/)"


def test_known_directory_uses_only_names_present_in_the_text():
    services = _services(
        "AIとノーコードで全社のあらゆる業務を改善する「kintone」、"
        "チームでのメール対応を実現する「メールワイズ」を提供しています。"
    )
    assert "kintone:" in services
    assert "メールワイズ:" in services
    assert "Garoon" not in services


def test_directory_does_not_promote_a_comparison_to_a_product():
    services = _services(
        "生産計画の自動作成を実現する「星座計画」、"
        "製造現場での資材管理を支援する「在庫記録」を比較しました。"
    )
    assert "[出典" not in services
