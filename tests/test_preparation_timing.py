"""Check the time a user waits and reads, without a real clock, network or credentials."""
from pathlib import Path
import time
from unittest.mock import Mock

from google import genai
import pytest
from streamlit.testing.v1 import AppTest

import analysis_core
import company_search
import site_fetcher
import usage_history


@pytest.fixture
def session(monkeypatch, tmp_path, request):
    now = [100.0]

    def advance(seconds):
        now[0] += seconds

    monkeypatch.setattr(time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(usage_history, "uses_mysql", lambda config=None: False)
    monkeypatch.setattr(usage_history, "DEFAULT_SQLITE_PATH", tmp_path / "timing.db")
    root = f"https://timing.invalid/{request.node.name}"
    urls = [root + "/first", root + "/second"]

    def candidates(client, name, address):
        advance(2)
        return [{"url": url, "title": f"候補{i}"} for i, url in enumerate(urls)]

    def fetch(url):
        advance(3)
        return f"【出典番号: 出典1 / URL: {url}】\n工場向けの生産管理システム", url

    def generate(**kwargs):
        advance(4)
        return Mock(text="模擬応答")

    def validate(text, evidence, sources, company_name):
        if sources == urls[1]:
            return "## 会社の事業\n- 確認したページからは分かりません。"
        citation = f"「工場向けの生産管理システム」[出典1]({sources})"
        # A matching quote cannot prove the summary is accurate.
        return f"## 会社の事業\n- 病院向けの予約システム {citation}\n## 主なサービス\n- {citation}"

    monkeypatch.setattr(company_search, "find_official_site_candidates", candidates)
    monkeypatch.setattr(site_fetcher, "fetch_company_pages", fetch)
    monkeypatch.setattr(analysis_core, "validate_report_citations", validate)
    client = Mock()
    client.models.generate_content.side_effect = generate
    monkeypatch.setattr(genai, "Client", Mock(return_value=client))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    email = "timing@example.invalid"
    app.secrets["access"] = {"allowed_emails": [email]}
    app.secrets["GEMINI_API_KEY"] = "timing-test-" + request.node.name
    app.user = {"is_logged_in": True, "email": email}
    app.run()
    assert not app.exception
    return app, urls, advance, client.models.generate_content


def submit(app):
    next(b for b in app.button if "入力URL" in b.label).click().run()
    assert not app.exception


def captions(app):
    return "\n".join(msg.value for msg in app.caption)


def test_search_selection_and_review_included_once(session):
    app, urls, advance, generate = session
    app.text_input(key="company_name_input").set_value("テスト工業")
    submit(app)
    advance(5)  # Manual selection of a candidate.
    app.button(key="analyze_selected_candidate").click().run()
    assert not app.exception
    assert "送信から結果の準備まで 14.00秒" in captions(app)
    assert "正しさ" in captions(app)
    assert "主要2項目取得" in app.success[0].value
    advance(6)
    app.button(key="finish_review").click().run()
    assert not app.exception
    assert "送信から確認終了まで 20.00秒" in captions(app)
    assert "結果の確認 6.00秒" in captions(app)
    advance(9)
    app.run()
    assert "送信から確認終了まで 20.00秒" in captions(app)
    assert not any(b.key == "finish_review" for b in app.button)
    assert any(urls[0] in msg.value for msg in app.markdown)
    assert generate.call_count == 1
    rows = usage_history.get_usage_history()
    assert len(rows) == 1
    assert rows[0]["処理時間（秒）"] == 7


def test_url_and_unknown_report_reset_on_submission(session):
    app, urls, advance, generate = session
    app.text_input(key="company_url_input").set_value(urls[0])
    submit(app)
    assert "送信から結果の準備まで 7.00秒" in captions(app)
    advance(10)
    app.text_input(key="company_url_input").set_value(urls[1])
    submit(app)
    assert "送信から結果の準備まで 7.00秒" in captions(app)
    advance(2)
    app.button(key="finish_review").click().run()
    assert not app.exception
    assert "送信から確認終了まで 9.00秒" in captions(app)
    assert "情報不足" in app.warning[0].value
    assert not app.success
    assert generate.call_count == 2
    app.text_input(key="company_url_input").set_value("")
    submit(app)
    assert "確認終了まで" not in captions(app)
    assert not app.code
    assert not any(b.key == "finish_review" for b in app.button)


def test_candidate_change_discards_stale_report(session):
    app, urls, advance, generate = session
    app.text_input(key="company_name_input").set_value("テスト工業")
    submit(app)
    app.button(key="analyze_selected_candidate").click().run()
    assert app.code and "送信から結果" in captions(app)
    app.selectbox[0].select_index(1).run()
    assert not app.exception
    assert not app.code
    assert not any(b.key == "finish_review" for b in app.button)
    assert "送信から結果" not in captions(app)
    assert generate.call_count == 1
    app.button(key="analyze_selected_candidate").click().run()
    assert "情報不足" in app.warning[0].value
    assert urls[1] in app.code[0].value


def test_candidate_gets_reset_on_new_search(session):
    app, urls, advance, generate = session
    app.text_input(key="company_name_input").set_value("テスト工業")
    submit(app)
    app.selectbox[0].select_index(1).run()
    app.button(key="analyze_selected_candidate").click().run()
    assert "情報不足" in app.warning[0].value
    advance(20)
    app.text_input(key="company_name_input").set_value("別のテスト工業")
    submit(app)
    assert not app.code
    assert app.selectbox[0].value["url"] == urls[0]
    app.button(key="analyze_selected_candidate").click().run()
    assert "送信から結果の準備まで 9.00秒" in captions(app)
    assert generate.call_count == 2


def test_model_error_exposes_sources_without_stale_timing(session):
    app, urls, advance, generate = session
    app.text_input(key="company_url_input").set_value(urls[0])
    submit(app)
    generate.side_effect = RuntimeError("test")
    app.text_input(key="company_url_input").set_value(urls[1])
    submit(app)
    assert app.error and urls[1] in app.code[0].value
    assert "送信から結果" not in captions(app)
    assert not any(b.key == "finish_review" for b in app.button)
