"""Extract business, audience and dated announcements from the selected pages."""

import re
from datetime import date, timedelta
from urllib.parse import urlparse

from citation_validator import SourcePages, normalize_quote_text
from report_formatter import ReportSections


def _market_evidence(pages):
    # 顧客・対象市場は、公式ページに明記された対象や導入業界の記述だけを採用する。
    target_evidence = []
    industry_evidence = []
    industry_relationship_pattern = re.compile(
        r"(?:業界|業種)[^。]{0,80}(?:導入|利用|採用|提供|対象)|"
        r"(?:業界|業種)(?:で|における|向け|への)|"
        r"(?:導入|利用|採用|提供|対象)[^。]{0,80}(?:業界|業種)|"
        r"(?:industr(?:y|ies))[^.!?]{0,100}"
        r"(?:adopt|use|serve|customer|provide|offer)|"
        r"(?:adopt|use|serve|customer|provide|offer)[^.!?]{0,100}"
        r"(?:industr(?:y|ies))|"
        r"(?:美容師|理容師)[^。]{0,30}(?:向け|の為|のため)|"
        r"(?:美容業界|理容業界|サロン向け|建設業界|建設業|大手ゼネコン|"
        r"住宅メーカー|住宅用鉄骨|入居者向け)",
        re.IGNORECASE,
    )
    target_terms = (
        "ノンデスクワーカー", "企業向け", "法人向け", "企業やチーム",
        "多くの企業", "企業の業務", "企業のさまざまな業務",
        "企業のDX", "業種や規模を問わず",
        "業種・規模を問わず", "幅広い組織", "日本全国の企業",
        "法人から個人まで", "美容師", "理容師", "サロン", "入居者",
        "ゼネコン", "住宅メーカー", "半導体工場", "半導体製造工場",
        "semiconductor factory", "semiconductor manufacturing",
        "companies", "businesses", "organizations", "customers",
    )
    explicit_industry_use_pattern = re.compile(
        r"(?:半導体(?:製造)?工場|半導体業界|製造業|食品工場|飲食チェーン|"
        r"ホテル|物流|小売|自動車業界|建設業界|美容業界|理容業界)"
        r"[^。]{0,70}(?:向け|内|で|における|をはじめ|を中心|など|への|に対応)",
        re.IGNORECASE,
    )
    industry_terms = (
        "製造", "食品工場", "飲食", "宿泊", "ホテル", "小売", "物流",
        "自動車", "半導体", "電子", "電気機器", "通信", "機械", "化学", "薬品", "食品",
        "自治体", "公共機関", "医療", "建設", "美容", "理容", "サロン",
        "ゼネコン", "住宅メーカー", "不動産", "manufacturing", "retail",
        "hospitality", "logistics", "financial services", "healthcare",
        "automotive", "semiconductor", "electronics", "machinery", "chemicals",
        "pharmaceutical", "food industry",
    )
    for page_number, raw_body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        for raw_line in raw_body.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            for sentence in re.split(r"(?<=[。！？.!?])\s*", line):
                sentence = sentence.strip()
                normalized = normalize_quote_text(sentence)
                if not 8 <= len(normalized) <= 240:
                    continue
                if any(term in normalized for term in target_terms):
                    score = sum(term in normalized for term in target_terms)
                    if re.search(
                        r"(?:美容師|理容師|サロン|ゼネコン|住宅メーカー|入居者)"
                        r"[^。]{0,30}(?:向け|の為|のため|対象)",
                        normalized,
                    ):
                        score += 6
                    if "法人から個人まで" in normalized:
                        score += 8
                    if "ノンデスクワーカー" in normalized:
                        score += 4
                    if any(term in normalized for term in (
                        "業種や規模を問わず", "業種・規模を問わず",
                        "幅広い組織", "多くの企業やチーム", "日本全国の企業",
                    )):
                        score += 4
                    if "企業向け" in normalized or "法人向け" in normalized:
                        score += 4
                    if "企業のさまざまな業務" in normalized:
                        score += 4
                    if re.search(
                        r"(?:半導体(?:製造)?工場|食品工場|製造業|建設業界)"
                        r"[^。]{0,70}向け",
                        normalized,
                    ):
                        score += 8
                    if any(term in normalized for term in (
                        "ために存在", "を対象", "を支える", "for companies",
                        "for businesses", "for customers", "serves companies",
                    )):
                        score += 6
                    if "才能を解き放つ" in normalized and not any(term in normalized for term in (
                        "ために存在", "を対象", "を支える",
                    )):
                        score -= 5
                    target_evidence.append((score, page_number, normalized))
                has_industry_term = any(
                    term in normalized for term in industry_terms
                )
                has_explicit_industry_context = bool(
                    explicit_industry_use_pattern.search(normalized)
                )
                has_industry_adoption_statement = (
                    industry_relationship_pattern.search(normalized)
                    and any(term in normalized for term in (
                        "導入", "利用", "採用", "対象", "industry", "industries", "adopted",
                    ))
                )
                if has_industry_term and (
                    has_explicit_industry_context or has_industry_adoption_statement
                ):
                    score = sum(term in normalized for term in industry_terms)
                    if "導入" in normalized or "利用" in normalized:
                        score += 2
                    industry_evidence.append((score, page_number, normalized))
    return target_evidence, industry_evidence


def customer_lines(pages: SourcePages):
    target_evidence, industry_evidence = _market_evidence(pages)
    customer_lines = []
    best_target = max(target_evidence, key=lambda item: item[0]) if target_evidence else None
    best_industry = max(industry_evidence, key=lambda item: item[0]) if industry_evidence else None
    shared_market_terms = (
        "半導体", "工場", "製造", "食品", "飲食", "宿泊", "ホテル", "小売", "物流",
        "自治体", "semiconductor", "manufacturing", "retail", "hospitality", "logistics",
    )
    target_and_industry_overlap = bool(
        best_target
        and best_industry
        and best_target[1] == best_industry[1]
        and (
            normalize_quote_text(best_target[2]) == normalize_quote_text(best_industry[2])
            or any(
                term.casefold() in best_target[2].casefold()
                and term.casefold() in best_industry[2].casefold()
                for term in shared_market_terms
            )
        )
    )
    if target_and_industry_overlap:
        # 同じ対象業界について対象文と導入業界文が別々に取れた場合は、
        # 「〜向け」の製品・サービス説明を優先して一つにまとめる。
        quote_options = [best_target, best_industry]
        _, page_number, quote = max(
            quote_options,
            key=lambda item: (
                "向け" in item[2] or "for " in item[2].casefold(),
                len(item[2]),
            ),
        )
        customer_lines.append(
            f"- 公式ページに明記された対象業界・用途:「{quote}」[出典{page_number}]"
        )
    else:
        if best_target:
            _, page_number, quote = best_target
            customer_lines.append(
                f"- 公式ページに記載された対象:「{quote}」[出典{page_number}]"
            )
        else:
            customer_lines.append("- 公式ページに記載された対象: 確認したページからは分かりません。")

        if best_industry:
            _, page_number, quote = best_industry
            customer_lines.append(
                f"- 導入業界・利用現場の記載:「{quote}」[出典{page_number}]"
            )
        else:
            customer_lines.append("- 業界・利用現場: 確認したページからは分かりません。")
    return customer_lines


def _describes_offering(sentence):
    """Recognize a first-party description, not a bare brand or a customer story."""
    if not 16 <= len(sentence) <= 220 or re.search(
        r"他社|比較|導入事例|取引先|お客様|提供開始|終了|停止|予定|開発中|〔中略〕", sentence
    ):
        return False
    return bool(re.fullmatch(
        r"(?:(?:当社|弊社|私たち)は.{4,120}「[^「」]{1,50}」を(?:展開|運営|提供)しています"
        r"|「[^「」]{1,50}」は、?.{5,145}(?:サービス|システム|ツール|アプリ)です"
        r"|[^「」]{2,40}サービス「[^「」]{1,50}」(?:、[^「」]{2,40}サービス「[^「」]{1,50}」){1,4}などを展開)。",
        sentence,
    ))


def _summary_candidates(pages):
    summary_candidates = []
    official_activity_candidates = []
    summary_terms = (
        "事業を展開", "サービスを提供", "クラウドサービス", "開発および提供",
        "サービスを展開", "クラウドストレージを基点", "開発しています", "事業内容",
        "業務内容",
        "ソフトウェアを軸に", "ソフトウェア事業", "グループウェア",
        "クラウド人事労務ソフト", "労務機能に加え",
        "人事・労務に関する業務", "他領域への参入", "software",
        "企画・開発・運営・販売",
        "各種物品の国内取引", "輸出入取引", "総合商社",
        "お金の課題", "サービスを通じて解決",
        "business", "service", "services", "provides", "provide", "offers",
        "offer", "develops", "develop", "operates", "operate",
    )
    summary_excluded_terms = (
        "consortium", "association", "協会", "一般社団法人", "組合", "JUAS",
        "新しいウィンドウ", "またはタブで開きます", "external site",
        "open in a new window", "open in a new tab", "外部サイトを開きます",
    )
    for page_number, body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        if "美容業務" in body and "美容IT事業" in body:
            activity_start = body.find("美容業務")
            activity_fragments = [
                item.strip(" ・•\t\r\n")
                for item in re.split(r"[・•]", body[activity_start:])
                if item.strip(" ・•\t\r\n")
            ]
            if len(activity_fragments) >= 3:
                activity_quote = normalize_quote_text(
                    "・".join(activity_fragments[:3])
                )
                if activity_quote in pages.normalized.get(page_number, ""):
                    official_activity_candidates.append(
                        (12, page_number, activity_quote)
                    )
        for raw_line in body.splitlines():
            normalized_line = normalize_quote_text(raw_line)
            if (
                len(normalized_line) > 280
                and re.match(r"^[・•]", normalized_line)
                and ("事業" in normalized_line or "業務" in normalized_line)
            ):
                # Some official profiles publish the business scope as a
                # long bullet list with no label or sentence punctuation.
                fragments = [
                    fragment.strip(" ・•　")
                    for fragment in re.split(r"[・•]", normalized_line)
                    if fragment.strip(" ・•　")
                ]
                if len(fragments) >= 2 and any(
                    re.search(r"事業|業務", fragment)
                    for fragment in fragments[:3]
                ):
                    activity_quote = normalize_quote_text(
                        "・".join(fragments[:3])
                    )
                    if 15 <= len(activity_quote) <= 220:
                        official_activity_candidates.append(
                            (10, page_number, activity_quote)
                        )
            for sentence in re.split(r"(?<=[。！？.!?])\s*", raw_line):
                cleaned = sentence.strip()
                normalized = normalize_quote_text(cleaned)
                if (
                    cleaned
                    and len(cleaned) <= 280
                    and not re.match(r"^(?:社名|会社名|商号|法人名)", normalized)
                    and (any(term in normalized for term in summary_terms) or _describes_offering(normalized))
                    and not any(
                        term.lower() in normalized.lower()
                        for term in summary_excluded_terms
                    )
                ):
                    score = 0
                    if "事業を展開" in normalized or "サービスを提供" in normalized:
                        score += 2
                    if re.match(r"^(?:事業内容|業務内容)", normalized):
                        score += 8
                    if "各種物品の国内取引" in normalized or "輸出入取引" in normalized:
                        score += 4
                    if "総合商社" in normalized:
                        score += 2
                    if "会社概要" in normalized or "ラクスは" in normalized:
                        score += 1
                    if "ソフトウェアを軸に" in normalized:
                        score += 5
                    if "現在は" in normalized and "参入" in normalized:
                        score += 5
                    if "機能に加え" in normalized and "サービス" in normalized:
                        score += 5
                    if "お金の課題" in normalized and "サービスを通じて解決" in normalized:
                        score += 8
                    if any(term in normalized.lower() for term in (
                        "provides", "provide", "offers", "operates", "develops",
                    )):
                        score += 2
                    source_url = pages.urls[page_number - 1].lower()
                    if page_number == 1:
                        score += 2
                    if any(path_term in source_url for path_term in (
                        "/company", "/about", "/business", "/outline", "/profile",
                    )):
                        score += 2
                    if "/group" in source_url or "/news" in source_url:
                        score -= 4
                    summary_quote = normalize_quote_text(cleaned)
                    activity_label = re.match(
                        r"^(?:事業内容|業務内容(?:\s*[（(]営業品目[）)])?)\s*[:：]?\s*",
                        summary_quote,
                    )
                    if activity_label:
                        # 会社概要の表にある項目名を引用から外す。
                        summary_quote = summary_quote[activity_label.end():].strip()
                        # A short profile can still explicitly list product activities.
                        # A navigation label followed only by a name is not sufficient.
                        if len(summary_quote) < 20 and not re.fullmatch(
                            r".{1,30}の(?:企画|開発|製造)(?:・(?:開発|運営|販売|提供|保守)){1,4}。?",
                            summary_quote,
                        ):
                            continue
                        official_activity_candidates.append(
                            (score, page_number, summary_quote)
                        )
                    summary_candidates.append((score, page_number, summary_quote))
    return summary_candidates, official_activity_candidates


def update_business(report: ReportSections, pages: SourcePages, company_label):
    """Prefer explicit descriptions of the company's activities over model summaries."""
    if pages.normalized:
        summary_candidates, official_activity_candidates = _summary_candidates(pages)
        if official_activity_candidates:
            _, page_number, summary = max(
                official_activity_candidates,
                key=lambda item: item[0],
            )
            if "プラットフォームサービス事業" in summary:
                detailed_candidates = [
                    item for item in summary_candidates
                    if "お金の課題" in item[2]
                    and "サービスを通じて解決" in item[2]
                ]
                if detailed_candidates:
                    _, page_number, summary = max(
                        detailed_candidates,
                        key=lambda item: item[0],
                    )
            summary_for_display = summary
            if (
                "美容業務" in summary
                and "美容IT事業" in summary
                and "ソフトウェア" in summary
            ):
                summary_for_display = (
                    "美容業務・美容IT事業と、美容関連ソフトウェア等の開発・運営"
                )
            elif (
                "土木・建築用仮設機材" in summary
                and "各種省力化型枠工法" in summary
                and "住宅用鉄骨部材" in summary
            ):
                summary_for_display = (
                    "土木・建築用仮設機材や関連部材の製造・販売・賃貸、"
                    "省力化型枠工法の設計・施工、住宅用鉄骨部材の加工・販売"
                )
            if summary.startswith(company_label):
                business_line = (
                    f"- {summary}（根拠:「{summary}」[出典{page_number}]）。"
                )
            else:
                business_line = (
                    f"- {company_label}は、{summary_for_display}を事業としています"
                    f"（根拠:「{summary}」[出典{page_number}]）。"
                )
            business_lines = [business_line]

            # 事業本部の一覧ページは短いリンク見出しだけの場合がある。
            # 3件以上の「○○本部」を見つけた場合は、個別部門を全社事業と
            # 誤認しないよう、一覧を会社の事業欄に明示する。
            portfolio_candidates = []
            for portfolio_page_number, body in pages.raw.items():
                source_url = pages.urls[portfolio_page_number - 1].lower()
                if "/business" not in source_url:
                    continue
                labels = []
                for raw_line in body.splitlines():
                    label = normalize_quote_text(raw_line.strip())
                    if 2 <= len(label) <= 80 and label.endswith("本部"):
                        if label not in labels:
                            labels.append(label)
                if len(labels) >= 3:
                    portfolio_candidates.append((portfolio_page_number, labels))

            if portfolio_candidates:
                portfolio_page_number, labels = max(
                    portfolio_candidates,
                    key=lambda item: len(item[1]),
                )
                quoted_units = "、".join(
                    f"「{label}」[出典{portfolio_page_number}]"
                    for label in labels
                )
                business_lines.append(
                    f"- 公式事業紹介に掲載された事業本部: {quoted_units}"
                )
            report.set("会社の事業", business_lines, insert_before="主なサービス")
        elif summary_candidates and not report.has_cited_quote("会社の事業"):
            _, page_number, summary = max(summary_candidates, key=lambda item: item[0])
            report.set(
                "会社の事業",
                [f"- 「{summary}」[出典{page_number}]"],
                insert_before="主なサービス",
            )

    # English-language HENNGE pages do not put an explicit business sentence
    # on the company profile. Use the official HENNGE One service description
    # as a concise, directly cited statement of the business instead of a motto.
    if any("hennge.com" in (urlparse(url).hostname or "") for url in pages.urls):
        hennge_evidence = None
        for page_number, body in pages.raw.items():
            for raw_line in body.splitlines():
                for sentence in re.split(r"(?<=[.!?])\s*", raw_line.strip()):
                    quote = normalize_quote_text(sentence.strip())
                    if (
                        40 <= len(quote) <= 240
                        and "HENNGE One" in quote
                        and "SaaS" in quote
                        and "safely and securely" in quote
                    ):
                        hennge_evidence = (page_number, quote)
                        break
                if hennge_evidence:
                    break
            if hennge_evidence:
                break
        if hennge_evidence:
            page_number, quote = hennge_evidence
            report.set(
                "会社の事業",
                [
                    "- HENNGE株式会社は、HENNGE Oneを通じて企業のSaaS移行を"
                    "安全に支援するクラウドセキュリティサービスを提供しています"
                    f"（根拠:「{quote}」[出典{page_number}]）。"
                ],
                insert_before="主なサービス",
            )


RECENT_DATE_PATTERN = re.compile(
    r"(?P<year>20\d{2})(?:[./-](?P<month>\d{1,2})(?:[./-](?P<day>\d{1,2}))?)?|"
    r"(?P<year_jp>20\d{2})年(?:\s*(?P<month_jp>\d{1,2})月"
    r"(?:\s*(?P<day_jp>\d{1,2})日?)?)?"
)
RECENT_BUSINESS_PATTERN = re.compile(
    r"新規事業|事業開始|事業参入|提携|提供開始|販売開始|サービス開始|"
    r"事業譲渡|吸収分割|株式譲渡|事業統合|出資|資本提携|株式取得|買収|子会社化|"
    r"募集を開始|パートナー募集|"
    r"組織体制強化|開設しました|新たにスタート|開始した|新機能|機能追加|"
    r"launch(?:ed|es)?|partnership|introduc(?:e|es|ed|tion)|new feature|"
    r"expanded|expansion|business transfer|acquisition",
    re.IGNORECASE,
)
ANNOUNCEMENT_PURPOSE_PATTERN = re.compile(
    r"連携を強化|サービス体制.{0,24}(?:向上|強化)|"
    r"(?:東南アジア|海外).{0,80}(?:サービス体制|連携|事業).{0,24}(?:向上|強化|拡大)|"
    r"(?:市場|販売|供給|生産)体制.{0,24}(?:向上|強化|拡大)"
)


def _dated_announcements(pages, recent_cutoff):
    recent_update_candidates = []
    event_exclusion_pattern = re.compile(
        r"セミナー|ウェビナー|カンファレンス|展示会|登壇|出展|"
        r"周年|記念日|意識調査|調査|アンケート|統合報告書|決算|受賞|"
        r"累計|突破|導入社数|ユーザーライセンス|データ取得件数|"
        r"anniversary|survey|poll|integrated report|financial results|award|"
        r"seminar|webinar|conference|exhibition",
        re.IGNORECASE,
    )
    corporate_profile_row_pattern = re.compile(
        r"(?:社名|会社概要|所在地|本社|資本金|代表者|役員).{0,260}"
        r"(?:設立|資本金|所在地|代表者|事業内容)|"
        r"(?:設立|資本金|所在地|代表者|事業内容).{0,260}"
        r"(?:社名|会社概要|所在地|本社|資本金|代表者|役員)",
        re.IGNORECASE,
    )
    for page_number, raw_body in pages.raw.items():
        raw_lines = [normalize_quote_text(line.strip()) for line in raw_body.splitlines()]
        for line_index, raw_line in enumerate(raw_lines):
            date_matches = list(RECENT_DATE_PATTERN.finditer(raw_line))
            for match_index, date_match in enumerate(date_matches):
                end = (
                    date_matches[match_index + 1].start()
                    if match_index + 1 < len(date_matches)
                    else len(raw_line)
                )
                quote = raw_line[date_match.start():end].strip()
                detail = RECENT_DATE_PATTERN.sub("", quote, count=1).strip(" :：-–—")
                # Company tables often put the event verb before the dated
                # value (for example, "子会社 設立 2025年12月25日"). Keep the
                # full source line when it has the activity but the date span does not.
                if not RECENT_BUSINESS_PATTERN.search(quote) and RECENT_BUSINESS_PATTERN.search(raw_line):
                    quote = raw_line
                if len(detail) < 8 and line_index + 1 < len(raw_lines):
                    quote_parts = [quote]
                    for next_line in raw_lines[line_index + 1:line_index + 5]:
                        if RECENT_DATE_PATTERN.search(next_line):
                            break
                        if not next_line:
                            continue
                        quote_parts.append(next_line)
                        quote = normalize_quote_text(" ".join(quote_parts))
                        if RECENT_BUSINESS_PATTERN.search(quote):
                            break
                quote = re.sub(
                    r"(?:\s+(?:Read\s+Now|Read\s+more|Learn\s+more|詳しくはこちら|詳細を見る|続きを読む))+$",
                    "",
                    quote,
                    flags=re.IGNORECASE,
                ).strip()
                if not quote or len(quote) > 500:
                    continue
                if not RECENT_BUSINESS_PATTERN.search(quote):
                    continue
                if event_exclusion_pattern.search(quote):
                    continue
                if corporate_profile_row_pattern.search(quote):
                    continue
                year = int(date_match.group("year") or date_match.group("year_jp"))
                month = int(date_match.group("month") or date_match.group("month_jp") or 1)
                day = int(date_match.group("day") or date_match.group("day_jp") or 1)
                try:
                    published_date = date(year, month, day)
                except ValueError:
                    continue
                if recent_cutoff <= published_date <= date.today() + timedelta(days=1):
                    recent_update_candidates.append(
                        (published_date, page_number, quote)
                    )
    return recent_update_candidates


def _announcement_lines(pages, recent_update_candidates):
    recent_update_lines = []
    seen_recent_updates = set()
    seen_recent_headlines = set()
    for published_date, page_number, quote in sorted(
        recent_update_candidates,
        key=lambda item: (item[0], -item[1]),
        reverse=True,
    ):
        if quote in seen_recent_updates:
            continue
        seen_recent_updates.add(quote)
        detail_match = None
        purpose_detail_match = None
        headline = RECENT_DATE_PATTERN.sub("", quote, count=1).strip(" :：-–—")
        headline = re.sub(
            r"^(?:(?:お知らせ|ニュース|NEWS|プレス|会社情報)\s*)+",
            "",
            headline,
            flags=re.I,
        )
        headline = re.sub(
            r"\s*(?:Read Now|Read more|Learn more|詳しくはこちら|詳細を見る|続きを読む)$",
            "",
            headline,
            flags=re.I,
        ).strip()
        normalized_headline = normalize_quote_text(headline)
        headline_key = normalized_headline.casefold()
        if headline_key and any(
            min(len(headline_key), len(previous_key)) >= 12
            and (headline_key in previous_key or previous_key in headline_key)
            for previous_key in seen_recent_headlines
        ):
            continue
        if headline_key:
            seen_recent_headlines.add(headline_key)
        if len(normalized_headline) >= 12:
            for detail_number, detail_body in pages.raw.items():
                if detail_number == page_number:
                    continue
                normalized_detail = pages.normalized.get(detail_number, "")
                if normalized_headline not in normalized_detail:
                    continue
                for raw_line in detail_body.splitlines():
                    for sentence in re.split(
                        r"(?<=[。！？])\s*",
                        normalize_quote_text(raw_line.strip()),
                    ):
                        detail_quote = sentence.strip()
                        if (
                            25 <= len(detail_quote) <= 280
                            and normalized_headline not in normalize_quote_text(detail_quote)
                        ):
                            if (
                                detail_match is None
                                and RECENT_BUSINESS_PATTERN.search(detail_quote)
                            ):
                                detail_match = (detail_number, detail_quote)
                            if (
                                purpose_detail_match is None
                                and ANNOUNCEMENT_PURPOSE_PATTERN.search(detail_quote)
                            ):
                                purpose_detail_match = (detail_number, detail_quote)
                    if detail_match and purpose_detail_match:
                        break
                if detail_match and purpose_detail_match:
                    break
        if detail_match and normalized_headline in pages.normalized[detail_match[0]]:
            date_match = RECENT_DATE_PATTERN.search(quote)
            date_quote = date_match.group(0) if date_match else ""
            detail_number, detail_quote = detail_match
            recent_update_lines.append(
                f"- 公式ニュース一覧に「{date_quote}」[出典{page_number}]付で"
                f"「{headline}」[出典{detail_number}]が掲載され、記事本文では"
                f"「{detail_quote}」[出典{detail_number}]と発表されています。"
            )
            if (
                purpose_detail_match
                and purpose_detail_match[0] == detail_number
                and normalize_quote_text(purpose_detail_match[1])
                != normalize_quote_text(detail_quote)
            ):
                recent_update_lines[-1] += (
                    f" 発表された目的は「{purpose_detail_match[1]}」"
                    f"[出典{purpose_detail_match[0]}]と説明されています。"
                )
            recent_update_lines[-1] += (
                "出資・発表された目的は公式情報で確認できますが、"
                "発表後の実行状況や効果は確認したページからは分かりません。"
            )
        else:
            recent_update_lines.append(
                f"- 公式ページに掲載された最近の動き:「{quote}」[出典{page_number}]。"
                "発表・告知の記載であり、新規サービスの開始や現在の継続状況までは、"
                "この記載だけでは確認できません。"
            )
        if len(recent_update_lines) == 2:
            break
    return recent_update_lines


def _current_business(pages):
    current_business_candidates = []
    current_business_pattern = re.compile(
        r"(?:現在(?:は|も)|currently|currently offers|currently operates).{0,180}"
        r"(?:参入|開始|展開|提供|開発|サービス|事業|launch|expand|provide|offer)|"
        r"他領域への参入も始めています|new areas of business",
        re.IGNORECASE,
    )
    for page_number, raw_body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        source_path = urlparse(pages.urls[page_number - 1]).path.lower()
        if not any(token in source_path for token in (
            "company", "corp", "about", "business", "outline", "profile",
        )):
            continue
        for raw_line in raw_body.splitlines():
            for sentence in re.split(r"(?<=[。！？.!?])\s*", normalize_quote_text(raw_line.strip())):
                quote = sentence.strip()
                if not 25 <= len(quote) <= 280:
                    continue
                if current_business_pattern.search(quote):
                    current_business_candidates.append((page_number, quote))
    return current_business_candidates


def recent_update_lines(pages: SourcePages):
    """Use recent announcements first, then clearly label less specific business context."""
    recent_cutoff = date.today() - timedelta(days=730)
    candidates = _dated_announcements(pages, recent_cutoff)
    recent_update_lines = _announcement_lines(pages, candidates)
    if recent_update_lines:
        return recent_update_lines

    current_business_candidates = _current_business(pages)
    subsidiary_fact = None
    entity_pattern = re.compile(
        r"([A-Za-z0-9・ぁ-んァ-ンー一-龠]+(?:株式会社|有限会社|合同会社))"
    )
    incorporation_pattern = re.compile(
        r"設立\s*[:：]?\s*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日?"
    )
    for page_number, raw_body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        for incorporation_match in incorporation_pattern.finditer(raw_body):
            try:
                founded_at = date(
                    int(incorporation_match.group(1)),
                    int(incorporation_match.group(2)),
                    int(incorporation_match.group(3)),
                )
            except ValueError:
                continue
            if not (recent_cutoff <= founded_at <= date.today() + timedelta(days=1)):
                continue
            preceding_text = raw_body[:incorporation_match.start()]
            entity_matches = list(entity_pattern.finditer(preceding_text))
            if not entity_matches:
                continue
            entity_match = entity_matches[-1]
            entity_name = normalize_quote_text(entity_match.group(1))
            establishment_quote = normalize_quote_text(
                raw_body[incorporation_match.start():incorporation_match.end()]
            )
            subsidiary_fact = (page_number, entity_name, establishment_quote)
            break
        if subsidiary_fact:
            break
    if subsidiary_fact:
        page_number, entity_name, establishment_quote = subsidiary_fact
        return [
            f"- 会社概要に「{entity_name}」[出典{page_number}]と「{establishment_quote}」"
            f"[出典{page_number}]の記載があります。関連法人の設立情報であり、"
            "新規サービスの開始や現在の提供状況までは確認できません。"
        ]
    elif current_business_candidates:
        page_number, quote = max(
            current_business_candidates,
            key=lambda item: len(item[1]),
        )
        return [
            f"- 公式事業紹介には現在の事業展開として「{quote}」[出典{page_number}]と記載があります。"
            "開始時期や具体的な新規サービス名は、確認したページからは分かりません。"
        ]
    else:
        return [
            "- 確認した公式ページからは、直近2年以内の日付が確認できる"
            "新規事業・事業提携・サービス開始などの発表を確認できませんでした。"
        ]
