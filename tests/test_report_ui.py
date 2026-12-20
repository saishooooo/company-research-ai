"""Screen-level checks with fixed input at the validated-report boundary."""
from pathlib import Path
from unittest.mock import Mock

from google import genai
from streamlit.testing.v1 import AppTest

import analysis_core
import site_fetcher
import usage_history


def _render(monkeypatch, tmp_path, path, report):
    url = "https://sample.invalid/" + path
    source = f"【出典番号: 出典1 / URL: {url}】\n工場用センサーの開発"
    monkeypatch.setattr(usage_history, "uses_mysql", lambda config=None: False)
    monkeypatch.setattr(usage_history, "DEFAULT_SQLITE_PATH", tmp_path / "ui.db")
    monkeypatch.setattr(site_fetcher, "fetch_company_pages", lambda _: (source, url))
    monkeypatch.setattr(genai, "Client", Mock())
    monkeypatch.setattr(analysis_core, "validate_report_citations", Mock(return_value=report))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    email = "ui@example.invalid"
    app.secrets["access"] = {"allowed_emails": [email]}
    app.secrets["GEMINI_API_KEY"] = "ui-test-" + path
    app.user = {"is_logged_in": True, "email": email}
    app.run()
    app.text_input(key="company_url_input").set_value(url)
    next(button for button in app.button if "入力URL" in button.label).click().run()
    assert not app.exception
    return app


def test_source_text_and_badges_distinguish_mixed_report(monkeypatch, tmp_path):
    cited = "「工場用センサーの開発」[出典1](https://sample.invalid/mixed)"
    report = (
        f"## 会社の事業\n- {cited}\n"
        "## 代表者\n- 代表者は分かりません。\n"
        f"## 顧客・対象市場\n- 推測: {cited}に接点があります。実際の需要は分かりません。"
    )
    app = _render(monkeypatch, tmp_path, "mixed", report)
    lines = [m.value for m in app.markdown]
    assert any("[引用あり]" in line and cited in line for line in lines)
    assert any("[不明]" in line and "代表者" in line for line in lines)
    fit = next(line for line in lines if "実際の需要" in line)
    assert "[推測]" in fit and "[一部不明]" in fit and "[引用あり]" not in fit
    assert cited in fit
    assert "工場用センサーの開発" in app.code[0].value
    assert app.get("link_button")[0].proto.url == "https://sample.invalid/mixed"
    assert "#company-form" in app.info[0].value


def test_no_sources_for_market_is_unknown_not_a_prediction(monkeypatch, tmp_path):
    report = "## 顧客・対象市場\n- 対象市場は判断できませんでした。"
    app = _render(monkeypatch, tmp_path, "unknown", report)
    line = next(m.value for m in app.markdown if "判断できません" in m.value)
    assert "[不明]" in line and "[推測]" not in line
    assert "#company-form" in app.warning[0].value
