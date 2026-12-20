from pathlib import Path
from unittest.mock import Mock

import requests
import site_fetcher
from scripts.compare_retrieval import before_fetcher, compare, indicators


def test_only_body_words_count():
    text = "【出典番号: 出典1 / URL: https://abc.invalid/ / ページ名: Product】\n売上 管理"
    assert indicators(text, ["abc", "Product", "売上管理"]) == [False, False, True]


def test_replay_uses_one_request_and_no_persisted_text(monkeypatch):
    url = "https://example.invalid/"
    body = ("<p>" + "Example product information. " * 20 + "</p>").encode()
    fetch = Mock(return_value=(body, url, {}))
    monkeypatch.setattr(site_fetcher, "_fetch_bounded_response", fetch)
    case = {"company": "test", "url": url, "expected_terms": ["Example", "missing"]}
    old = before_fetcher(Path(site_fetcher.__file__).parent)
    result = compare(old, site_fetcher, case)
    fetch.assert_called_once()
    assert result["before"]["chars"] == result["after"]["chars"]
    assert result["after"]["terms"] == [True, False]
    assert "product information" not in str(result)


def test_failed_request_is_replayed(monkeypatch):
    fetch = Mock(side_effect=requests.Timeout())
    monkeypatch.setattr(site_fetcher, "_fetch_bounded_response", fetch)
    case = {"company": "test", "url": "https://example.invalid/", "expected_terms": []}
    result = compare(site_fetcher, site_fetcher, case)
    fetch.assert_called_once()
    assert result["before"]["error"] == result["after"]["error"] == "Timeout"


def test_fallback_measures_quotes_without_logging_page_text():
    from scripts.compare_retrieval import fallback_metrics
    url = "https://example.invalid/"
    quote = "法人向け経費システムを提供しています。"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n{quote}"
    case = {"company": "sample", "expected_terms": ["経費", "架空"]}
    validate = Mock(return_value=(
        f"## 会社の事業\n- 「{quote}」と記載されています[出典1]({url})\n"
        f"## 主なサービス\n- 「証拠のない製品」[出典1]({url})"
    ))
    result = fallback_metrics(validate, evidence, url, case)
    assert result["citations"] == 2 and result["matched"] == 1
    assert result["terms_in_quotes"] == [True, False]
    assert quote not in str(result)


def test_fallback_absent_quotes_have_zero_matches():
    from scripts.compare_retrieval import fallback_metrics
    result = fallback_metrics(Mock(return_value="## 主なサービス\n- 不明"), "本文", "https://x.invalid/",
                              {"company": "sample", "expected_terms": ["商品"]})
    assert result["status"] == "情報不足"
    assert result["citations"] == result["matched"] == 0
    assert result["terms_in_quotes"] == [False]


def test_orphaned_urls_and_empty_headers_do_not_count_as_body_pages():
    from scripts.compare_retrieval import coverage

    urls = ["https://a.invalid/", "https://b.invalid/", "https://c.invalid/"]
    text = f"【出典番号: 出典1 / URL: {urls[0]}】\n本文\n【出典番号: 出典2 / URL: {urls[1]}】\n"
    assert coverage(text, "\n".join(urls)) == {"pages": 3, "body_pages": 1, "orphan_urls": 2}
    assert coverage(text, "\n".join(reversed(urls)))["body_pages"] == 0


def test_matching_a_word_in_an_unrelated_quote_is_not_a_section_hit():
    from scripts.compare_retrieval import fallback_metrics
    url = "https://example.invalid/"
    evidence = f"【出典番号: 出典1 / URL: {url}】\n社名は青空。\n船を販売。"
    report = f"## 会社の事業\n- 公式ページ記載の会社名:「社名は青空。」[出典1]({url})\n"
    report += f"## 主なサービス\n- 「船を販売。」[出典1]({url})"
    row = fallback_metrics(Mock(return_value=report), evidence, url,
                           {"company": "青空", "expected_terms": ["青空", "船"]})
    assert row["terms_in_quotes"] == [True, True]
    assert row["terms_in_section_quotes"] == [False, True]
