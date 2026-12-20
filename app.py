import streamlit as st
import requests
import re
from collections import Counter
from urllib.parse import urlparse
from google import genai
from google.genai import types
import sqlite3
import pymysql
import time
from site_fetcher import fetch_company_pages
from analysis_core import (
    make_prompt,
    validate_report_citations,
)
from company_search import find_official_site_candidates
from report_quality import (
    BOTH, PARTIAL, INSUFFICIENT, LINK, REVIEW, REPORT_STATUSES, classify_report, report_counts,
)
from usage_history import get_usage_history, init_usage_db, save_usage_history


def discard_result():
    st.session_state.pop("last_analysis", None)


def clear_lookup():
    discard_result()
    for key in (
        "lookup_started_at", "company_search_candidates", "selected_company_site_candidate",
        "company_search_name", "company_search_address",
    ):
        st.session_state.pop(key, None)


def start_lookup():
    # Streamlit invokes the callback before rerunning the script.
    clear_lookup()
    st.session_state["lookup_started_at"] = time.perf_counter()


def finish_review():
    result = st.session_state.get("last_analysis")
    if result and "finished_at" not in result:
        result["finished_at"] = time.perf_counter()


# Googleログインしていない場合は、ログイン画面を表示する
if not st.user.is_logged_in:
    clear_lookup()
    st.title("企業分析AI")
    if st.button("Googleでログイン"):
        st.login()
    st.stop()

# 許可されたメールアドレスか確認する
allowed_emails = {
    str(email).strip().lower()
    for email in st.secrets["access"]["allowed_emails"]
}
user_email = str(st.user.email).strip().lower()

if user_email not in allowed_emails:
    clear_lookup()
    st.error("このGoogleアカウントは利用を許可されていません。")
    if st.button("ログアウトして別のアカウントに切り替える"):
        st.logout()
    st.stop()

# 利用履歴を見られる管理者アカウント
admin_emails = {
    str(email).strip().lower()
    for email in st.secrets["access"].get("admin_emails", [])
}

database_config = st.secrets.get("database", {})
init_usage_db(database_config)
selected_page = "企業分析"

with st.sidebar:
    st.caption(f"ログイン中: {user_email}")
    if st.button("ログアウト", on_click=clear_lookup):
        st.logout()

    if user_email in admin_emails:
        selected_page = st.radio(
            "画面",
            ["企業分析", "利用履歴"],
        )

if selected_page == "利用履歴":
    clear_lookup()
    st.title("利用履歴")
    history = get_usage_history(database_config)
    if history:
        counts = report_counts(history)
        rated = sum(counts.values())
        coverage = f"{counts[BOTH] / rated * 100:.1f}%" if rated else "—"
        legacy = sum(row["結果"] == "成功" for row in history)
        average_seconds = sum(
            float(row["処理時間（秒）"] or 0) for row in history
        ) / len(history)
        average_fetch_seconds = sum(
            float(row["ページ取得（秒）"] or 0) for row in history
        ) / len(history)
        average_ai_seconds = sum(
            float(row["AI分析（秒）"] or 0) for row in history
        ) / len(history)

        metric_columns = st.columns(5)
        metric_columns[0].metric("直近500件の分析数", len(history))
        metric_columns[1].metric(
            "主要2項目の取得率",
            coverage,
        )
        metric_columns[2].metric("平均分析処理", f"{average_seconds:.2f}秒")
        metric_columns[3].metric("平均ページ取得", f"{average_fetch_seconds:.2f}秒")
        metric_columns[4].metric("平均AI分析", f"{average_ai_seconds:.2f}秒")
        st.caption(
            "分析処理の時間には、企業名検索や候補の選択、結果の確認時間は含みません。"
            "平均値だけで原因は断定できないため、失敗内訳や個別ケースも確認してください。"
        )

        st.caption(
            f"新基準で判定したレポート{rated}件のうち、事業・主なサービスの両方に"
            f"企業の引用があった割合です。両方 {counts[BOTH]}件、部分取得 {counts[PARTIAL]}件、"
            f"情報不足 {counts[INSUFFICIENT]}件。旧「成功」{legacy}件や処理エラーは分母から除外。"
            "「要確認」の行は取得扱いにしません。内容の正確さを示す指標ではありません。"
        )
        failures = [
            row for row in history
            if row["結果"] not in REPORT_STATUSES and row["結果"] != "成功"
        ]
        if failures:
            st.subheader("エラー・未完了の内訳")
            failure_counts = Counter(
                (
                    row["結果"],
                    row["処理段階"] or "記録なし",
                    row["エラー種別"] or "記録なし",
                )
                for row in failures
            )
            st.dataframe(
                [
                    {
                        "結果": result,
                        "処理段階": stage,
                        "エラー種別": error_type,
                        "件数": count,
                    }
                    for (result, stage, error_type), count
                    in failure_counts.most_common()
                ],
                hide_index=True,
                width="stretch",
            )

        st.dataframe(history, hide_index=True, width="stretch")
    else:
        st.info("まだ利用履歴はありません。")
    st.stop()

MODEL_NAME = "gemini-3.5-flash-lite"


def show_sources(source_urls, page_text):
    """Keep the numbering used by make_prompt and display source text literally."""
    urls = [url.strip() for url in source_urls.splitlines() if url.strip()]
    with st.expander(f"出典と取得本文を確認（企業サイト {len(urls)}ページ）"):
        for number, url in enumerate(urls, 1):
            st.link_button(f"出典{number}　{url}", url, key=f"source_{number}")
        st.markdown("**企業サイトから取得した本文**")
        st.code(page_text, language=None, wrap_lines=True, height=260)


def show_report(report):
    """Label the visible lines after validation, without changing stored status."""
    for block in re.split(r"(?m)^## ", report):
        if not block.strip():
            continue
        heading, _, content = block.partition("\n")
        st.markdown(f"#### {heading}", anchors=False)
        for line in content.splitlines():
            text = re.sub(r"^\s*(?:[-*]|\d+[.)、])\s*", "", line).strip()
            if not text:
                continue
            cited = LINK.search(text)
            if text.startswith(REVIEW):
                label = ":orange-badge[要確認]"
                text = text.removeprefix(REVIEW)
            elif not cited:
                label = ":gray-badge[不明]"
            elif "推測" in text:
                label = ":orange-badge[推測]"
                text = re.sub(r"^推測[:：]\s*", "", text)
            else:
                label = ":blue-badge[引用あり]"
            if cited and re.search(r"分かりません|確認できません|判断できません|不明です", text):
                label += " :gray-badge[一部不明]"
            st.markdown(f"{label}　{text}")


def show_analysis(
    *, title, source_urls, page_text, report, status, fetch_seconds, gemini_seconds,
    submitted_at, ready_at, finished_at=None,
):
    """Redisplay the latest result without repeating the API call or history write."""
    show_sources(source_urls, page_text)
    st.subheader(title)
    if status == INSUFFICIENT:
        st.warning(
            "情報不足です。企業情報の根拠として使える引用が見つかりませんでした。"
            f"会社概要や事業紹介のURLを直接入力してください。{RETRY_LINK}"
        )
    elif status == PARTIAL:
        st.info(
            "部分取得です。事業と主なサービスの根拠として使える引用が揃いませんでした。"
            f"事業紹介や製品一覧のURLを直接入力してください。{RETRY_LINK}"
        )
    else:
        st.success("主要2項目取得　事業と主なサービスの引用を原文と照合しました。")
    if any(line.startswith(f"- {REVIEW}") for line in report.splitlines()):
        st.warning("「要確認」の行は要約を非表示にし、取得状況の判定から除外しました。")
    if LINK.search(report):
        st.caption(
            "「引用あり」は取得した本文に引用文が見つかったことを示します。"
            "要約の正しさは未確認です。「出典」を開き、内容を照らし合わせてください。"
        )
    show_report(report)
    st.caption(
        f"送信から結果の準備まで {ready_at - submitted_at:.2f}秒"
        f"（うちページ取得 {fetch_seconds:.2f}秒、AI分析 {gemini_seconds:.2f}秒）"
    )
    if finished_at is None:
        st.button("確認を終える", key="finish_review", on_click=finish_review)
        st.caption("ボタンを押すと、フォーム送信から確認終了までの時間を表示します。")
    else:
        st.caption(
            f"送信から確認終了まで {finished_at - submitted_at:.2f}秒"
            f"（うち結果の確認 {finished_at - ready_at:.2f}秒）"
        )
    st.caption("フォーム送信後の候補選択や離席中の時間も含みます。確認時間は利用履歴に保存しません。")


st.title("企業分析AI", anchor="company-form")
st.write("公式サイトから事業内容と主なサービスを調べ、根拠となる文章と出典を表示します。")

with st.form("company_lookup_form"):
    st.caption("URLが分かれば、そのまま分析できます。企業名だけでも公式サイトの候補を探せます。")
    company_name = st.text_input("企業名（URLがない場合は入力）", key="company_name_input")
    company_url = st.text_input(
        "企業URL（分かる場合）",
        key="company_url_input",
        placeholder="https://example.co.jp/",
        help="入力があれば公式サイト検索を省略して直接分析します。",
    )
    company_address = st.text_input(
        "企業所在地（任意・同名企業の識別用）",
        key="company_address_input",
        placeholder="例：東京都千代田区",
        help="企業名から公式サイト候補を探すときに照合に使います。住所を事実として出力する場合は公式ページの根拠を確認します。",
    )
    lookup_submitted = st.form_submit_button(
        "公式サイトを探す／入力URLで分析",
        on_click=start_lookup,
        type="primary",
        width="stretch",
    )


RETRY_LINK = "[企業URLを入力し直す](#company-form)"
FETCHER_CACHE_VERSION = 12


@st.cache_data(ttl="1h", max_entries=100)
def get_page_text(url, fetcher_cache_version):
    return fetch_company_pages(url)


@st.cache_resource
def get_genai_client(api_key):
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=3)
        ),
    )


analysis_url = ""
analysis_requested = False
if lookup_submitted:
    if company_url.strip():
        analysis_url = company_url.strip()
        analysis_requested = True
    elif not company_name.strip():
        st.warning("企業名または企業URLを入力してください。")
    else:
        api_key = st.secrets.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            st.error("APIキーが設定されていません。")
        else:
            try:
                with st.spinner("企業名と所在地から公式サイト候補を検索しています..."):
                    search_candidates = find_official_site_candidates(
                        get_genai_client(api_key),
                        company_name,
                        company_address,
                    )
                st.session_state["company_search_candidates"] = search_candidates
                st.session_state["company_search_name"] = company_name.strip()
                st.session_state["company_search_address"] = company_address.strip()
                if search_candidates:
                    st.success("公式サイト候補が見つかりました。会社名・ドメインを確認してください。")
                else:
                    st.info("引用元を確認できる公式サイト候補が見つかりませんでした。URLを直接入力してください。")
            except Exception as error:
                st.error("公式サイトを検索できませんでした。企業URLを直接入力してお試しください。")
                st.caption(f"エラーの種類：{type(error).__name__}")

search_candidates = st.session_state.get("company_search_candidates", [])
if search_candidates:
    selected_candidate = st.selectbox(
        "分析する公式サイト候補を選択",
        search_candidates,
        format_func=lambda item: f"{item['title']} — {item['url']}",
        key="selected_company_site_candidate",
        on_change=discard_result,
    )
    st.caption("検索結果から取得した候補です。入力した企業名・所在地と一致することを確認してください。")
    st.markdown(f"候補ページ: [{selected_candidate['url']}]({selected_candidate['url']})")
    if st.button("選択した候補を分析", key="analyze_selected_candidate", type="primary"):
        analysis_url = selected_candidate["url"]
        company_name = st.session_state.get("company_search_name", company_name).strip()
        company_address = st.session_state.get("company_search_address", company_address).strip()
        analysis_requested = True


if analysis_requested:
    discard_result()
    page_text = ""
    company_url = analysis_url
    started_at = time.perf_counter()
    status = "入力エラー"
    processing_stage = "入力確認"
    error_type = ""
    fetch_seconds = 0.0
    gemini_seconds = 0.0
    fetch_started_at = None
    gemini_started_at = None

    try:
        if not company_name and not company_url:
            st.warning("企業名か企業URLを入力してください。")

        else:
            parsed_url = urlparse(company_url.strip())

            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                status = "URL形式エラー"
                st.warning("URLは https:// または http:// から入力してください。")

            else:
                try:
                    processing_stage = "企業サイトの取得"
                    fetch_started_at = time.perf_counter()
                    page_text, source_urls = get_page_text(
                        company_url.strip(),
                        FETCHER_CACHE_VERSION,
                    )
                    fetch_seconds = time.perf_counter() - fetch_started_at

                    if not page_text:
                        status = "本文取得なし"
                        st.warning(
                            "分析に必要な本文を取得できませんでした。"
                            f"会社概要や事業紹介のURLを直接入力してください。{RETRY_LINK}"
                        )

                    else:
                        api_key = st.secrets.get("GEMINI_API_KEY", "").strip()

                        if not api_key:
                            status = "APIキー未設定"
                            st.error("APIキーが設定されていません。")
                        else:
                            processing_stage = "分析用データの準備"
                            prompt, evidence_text, report_source_urls = make_prompt(
                                company_name,
                                page_text,
                                source_urls,
                                company_address=company_address,
                            )

                            try:
                                processing_stage = "Gemini分析"
                                gemini_started_at = time.perf_counter()
                                with st.spinner("Geminiが企業情報を分析しています..."):
                                    client = get_genai_client(api_key)
                                    result = client.models.generate_content(
                                        model=MODEL_NAME,
                                        contents=prompt,
                                        config=types.GenerateContentConfig(max_output_tokens=1000),
                                    )
                                gemini_seconds = time.perf_counter() - gemini_started_at

                                if result.text:
                                    report_text = validate_report_citations(
                                        result.text,
                                        evidence_text,
                                        report_source_urls,
                                        company_name=company_name,
                                    )
                                    status = classify_report(report_text, source_urls)
                                    st.session_state["last_analysis"] = {
                                        "title": f"{company_name.strip() or '入力URLの企業'}の分析",
                                        "source_urls": source_urls,
                                        "page_text": page_text,
                                        "report": report_text,
                                        "status": status,
                                        "fetch_seconds": fetch_seconds,
                                        "gemini_seconds": gemini_seconds,
                                        "submitted_at": st.session_state["lookup_started_at"],
                                    }
                                else:
                                    status = "AI結果なし"
                                    st.warning("AIから文章を受け取れませんでした。")

                            except Exception as error:
                                status = "Gemini APIエラー"
                                error_type = type(error).__name__
                                if gemini_started_at is not None:
                                    gemini_seconds = (
                                        time.perf_counter() - gemini_started_at
                                    )
                                st.error(
                                    "Gemini APIを呼び出せませんでした。時間をおいて再試行してください。"
                                )
                                st.caption(f"エラーの種類：{type(error).__name__}")

                except requests.RequestException as error:
                    status = "ページ取得エラー"
                    error_type = type(error).__name__
                    if fetch_started_at is not None:
                        fetch_seconds = time.perf_counter() - fetch_started_at
                    st.warning(
                        "ページを取得できませんでした。"
                        f"URLやサイトのアクセス制限を確認してください。{RETRY_LINK}"
                    )

    except Exception as error:
        status = "予期しないエラー"
        error_type = type(error).__name__
        st.error("分析処理中にエラーが発生しました。")
        st.caption(
            f"処理段階：{processing_stage} / "
            f"エラーの種類：{type(error).__name__}"
        )

    finally:
        duration_seconds = time.perf_counter() - started_at
        try:
            save_usage_history(
                user_email,
                company_name,
                company_url,
                status,
                duration_seconds,
                processing_stage,
                error_type,
                fetch_seconds,
                gemini_seconds,
                database_config=database_config,
            )
        except (sqlite3.Error, pymysql.MySQLError):
            st.warning("利用履歴を保存できませんでした。")

if "last_analysis" in st.session_state:
    current = st.session_state["last_analysis"]
    if "ready_at" not in current:
        current["ready_at"] = time.perf_counter()
    show_analysis(**current)
elif analysis_requested and page_text:
    # A failed model call must not hide the pages that were successfully read.
    show_sources(source_urls, page_text)
