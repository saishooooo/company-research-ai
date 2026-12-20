"""Regression examples. No external services, login or production database needed."""
from pathlib import Path
from unittest.mock import Mock

import pytest
from google import genai
from streamlit.testing.v1 import AppTest

import site_fetcher
import usage_history

URL = "https://example.invalid/"
BODY = ("センサーの製造、検査と保守を行う会社です。" * 20)[:300]


def set_page(monkeypatch, content):
    html = f'<html><head><meta charset="utf-8"></head><body>{content}</body></html>'
    monkeypatch.setattr(
        site_fetcher, "_fetch_bounded_response",
        lambda url, timeout: (html.encode(), url, {"content-type": "text/html"}),
    )


@pytest.mark.parametrize("tag, heading", [
    ("p", True), ("div", True), ("section", True), ("div", False), ("section", False),
])
def test_same_text_survives_different_markup(monkeypatch, tag, heading):
    title = "<h1>会社概要</h1>" if heading else ""
    set_page(monkeypatch, f"<main>{title}<{tag}>{BODY}</{tag}></main>")
    text, _ = site_fetcher.fetch_company_pages(URL)
    assert text.count(BODY) == 1


BUSINESS = "工場向けの生産管理システムを開発しています。"
SERVICE = "製造工程を可視化する生産管理サービス「サンプル工程表」を提供しています。"
SAMPLE = (
    "## 会社の事業\n- 「" + BUSINESS + "」[出典1]\n"
    "## 主なサービス\n- サンプル工程表：製造工程を可視化（根拠：「" + SERVICE + "」[出典1]）"
)
UNKNOWN = "## 会社の事業\n- 確認したページからは分かりません。"
FILLER = "ご不明な点はお問い合わせください。" * 20


@pytest.mark.parametrize("path, source, report, result, kind, notice, rate", [
    ("full", BUSINESS + SERVICE, SAMPLE, "主要2項目取得", "success", "主要2項目取得", "100.0%"),
    ("partial", BUSINESS, SAMPLE, "部分取得", "info", "製品一覧", "0.0%"),
    ("unknown", "", UNKNOWN, "情報不足", "warning", "会社概要", "0.0%"),
    ("empty", "", "", "AI結果なし", "warning", "AIから", "—"),
    ("short", "", None, "本文取得なし", "warning", "会社概要", "—"),
])
def test_report_status_and_history(
    monkeypatch, tmp_path, path, source, report, result, kind, notice, rate
):
    # Exercise form -> retrieval -> report checks -> SQLite -> dashboard.
    monkeypatch.setattr(usage_history, "uses_mysql", lambda config=None: False)
    monkeypatch.setattr(usage_history, "DEFAULT_SQLITE_PATH", tmp_path / "history.db")
    text = source + FILLER if report is not None else "会社案内"
    set_page(monkeypatch, f"<main><section><h2>会社概要</h2>{text}</section></main>")
    calls = Mock(wraps=site_fetcher._fetch_bounded_response)
    monkeypatch.setattr(site_fetcher, "_fetch_bounded_response", calls)
    client = Mock()
    client.models.generate_content.return_value.text = report
    monkeypatch.setattr(genai, "Client", Mock(return_value=client))
    app = AppTest.from_file(
        str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20
    )
    email = "demo@example.invalid"
    app.secrets["access"] = {"allowed_emails": [email], "admin_emails": [email]}
    # Use a distinct cache key for each simulated response.
    app.secrets["GEMINI_API_KEY"] = "test-only-" + path
    app.user = {"is_logged_in": True, "email": email}
    app.run()
    assert not app.exception
    app.text_input(key="company_url_input").set_value(URL + path)
    next(b for b in app.button if "入力URL" in b.label).click().run()
    assert not app.exception
    assert calls.called and all(call.args[0].startswith(URL) for call in calls.call_args_list)
    assert client.models.generate_content.call_count == int(report is not None)
    assert usage_history.get_usage_history()[0]["結果"] == result
    assert any(notice in message.value for message in getattr(app, kind))
    app.radio[0].set_value("利用履歴").run()
    assert not app.exception
    assert {m.label: m.value for m in app.metric}["主要2項目の取得率"] == rate


def test_fallback_skips_wrappers_navigation_news_and_repeated_text(monkeypatch):
    set_page(monkeypatch, f"""<body>
        <nav>不要な案内</nav>
        <main><h1>会社概要</h1><p>会社の特徴</p>
          <div><section>{BODY}</section></div>
          <div>{BODY}</div>
          <div>JavaScriptを有効にしてください。</div>
          <div><a href="#top">先頭に戻る</a></div>
          <h2>お知らせ</h2><div>無関係なお知らせの本文</div>
        </main><footer>会社への連絡</footer>
    </body>""")
    text, _, _, _ = site_fetcher._read_page(URL)
    assert text.splitlines() == ["会社概要", "会社の特徴", BODY]


def test_existing_long_paragraph_is_left_alone(monkeypatch):
    set_page(monkeypatch, f"<main><p>{BODY}</p><div>装飾の文字列</div></main>")
    text, _, _, _ = site_fetcher._read_page(URL)
    assert text == BODY


@pytest.mark.parametrize("length, usable", [(249, False), (250, True)])
def test_plain_text_minimum_stays_in_place(monkeypatch, length, usable):
    set_page(monkeypatch, f"<main><p>{BODY[:length]}</p></main>")
    text, _ = site_fetcher.fetch_company_pages(URL)
    assert bool(text) is usable


@pytest.mark.parametrize("container", ["div", "section"])
def test_inline_body_after_heading_in_same_container(monkeypatch, container):
    set_page(monkeypatch, (
        f"<main><{container}><h2>会社概要</h2><span>{BODY}</span>"
        f"<h3>お知らせ</h3>古い告知</{container}></main>"
    ))
    text, _, _ = site_fetcher.fetch_public_page(URL)
    assert text.splitlines() == ["会社概要", BODY]


def test_mixed_content_preserves_order_and_filters_link_only_tiles(monkeypatch):
    set_page(monkeypatch, (
        f"<main><div>事業分野<h2>サービス</h2>{BODY}"
        '<div><a href="/menu">メニュー</a></div>会社案内</div></main>'
    ))
    text, _, _ = site_fetcher.fetch_public_page(URL)
    assert text.splitlines() == ["事業分野", "サービス", BODY, "会社案内"]
