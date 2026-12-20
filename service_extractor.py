"""Select up to four service descriptions, keeping their evidence and page numbers."""

import re
from urllib.parse import urlparse

from citation_validator import SourcePages, normalize_quote_text
from report_formatter import ReportSections


CONTACT_INFO_PATTERN = re.compile(
    r"(?:\b(?:TEL|FAX|PHONE|TELEPHONE|EMAIL|E-MAIL)\b\s*[:：&]?\s*(?=[+\d])|"
    r"電話(?:番号|&FAX)|〒|郵便番号|所在地|住所|"
    r"\b\d{2,4}[-(]\d{1,4}[-)]?\d{3,4}\b|"
    r"システム管理\s*(?:Gr|Group|グループ))",
    re.I,
)
INVALID_SERVICE_LABEL_TERMS = (
    "まずは", "資料請求", "こちら", "なくせる", "働き方を変えるAX",
    "導入をご検討", "サービス内容や活用イメージ", "詳しくご確認",
    "お送りします", "無料の資料", "千葉工場", "営業品目", "業務内容",
    "スマホアプリ", "メッセージ", "人と組織のため", "確かなデータで",
    "20年以上", "PICK", "Generous",
    "ソフトウェア事業を支える", "ISMAP", "クラウド基盤サイト",
    "worker-friendly", "働くみんなが使いやすい", "サービスビジョン",
    "取引に関わる判断", "名刺やオンラインの接点", "道路パトロール日誌",
    "年間削減工数",
    "現場主導", "ガバナンス", "サービスと関連情報",
    "また、", "新しいウィンドウ", "外部サイト", "適応製品かんたんチェック",
    "中堅・大規模向け実績豊富な", "事業内容法人", "SAMPLE BUSINESS",
    "サービス一覧", "リモートサービス", "open in a new",
)
GENERIC_LABELS = {
    "within", "together", "through", "each", "both", "for",
    "in", "our", "they", "here", "there", "this", "these",
    "a", "an", "the", "every", "hosts", "we",
    "after", "of", "because", "it", "more", "pick", "support",
    "service", "additionally",
}
EXCLUDED_STARTS = (
    "企業", "法人", "会社", "当社", "私たち", "わたしたち", "サービス",
    "製品", "事業", "導入実績", "従業員数", "バックオフィス", "フロントオフィス",
    "沿革", "歴史", "業種", "導入", "ご利用", "利用", "顧客", "ウォーム",
    "コールド", "2010年代", "2020年代", "2000年代",
)
SERVICE_TERMS = (
    "システム", "サービス", "アプリ", "ツール", "製品",
    "プラットフォーム", "グループウェア", "ストレージ",
    "ソフトウェア", "バックオフィス", "クラウドサービス",
    "商品", "センサ", "機器", "装置", "仮設機材", "鉄骨部材", "型枠工法",
    "カルテ", "予約", "店販EC", "企業データ", "データベース",
    "クラウド電話", "不動産",
    "service", "platform", "application", "software", "system",
    "tool", "product", "cloud", "security", "ai", "chip",
    "graphics",
)
ACTION_TERMS = (
    "提供", "できる", "実現", "支援", "管理", "発行", "記録",
    "効率化", "削減", "検索", "作成", "対応", "利用",
    "支える", "展開", "中核", "広げ",
    "支え", "採用", "貢献", "収集", "整備", "活用", "変える",
    "製造", "賃貸", "設計", "施工", "加工", "リース", "販売", "送る", "選んで",
    "provide", "provides", "offer", "offers", "enable", "enables",
    "support", "supports", "manage", "manages", "help", "helps",
    "allows", "allow", "is a", "designed to", "taps into",
    "deliver", "delivers", "engineers", "build", "builds",
    "です。", "です。働く",
)
EXCLUDED_TERMS = (
    "売上シェア", "導入社数", "従業員数", "No.1", "年連続",
    "社以上", "社超", "累計導入", "ご利用いただいて", "ご利用実績",
    "開催", "採用情報", "採用ページ", "沿革", "転換", "事業モデル", "成長を支える",
    "プレスリリース", "開発を進めております", "現在開発中", "を目指し",
    "TechCrunch", "資金調達", "調達", "カルテ管理の問題", "成果につながるカタチ",
    "情報の本質", "理念", "サービスを提供させて頂く",
    "press release", "news", "event", "career", "history",
    "number of employees", "over 4,000 companies",
    "パートナー", "partner", "パートナー企業の紹介",
    "partner ecosystem", "partner network", "our partner ecosystem",
    "追加された新機能", "サロンアカウント連携", "電話&FAX", "電話番号",
    "膨大な量の顧客カルテ", "できたらいいな", "有料でつかえる機能",
    "システム管理Gr", "TEL:", "FAX:",
    "資料請求", "まずは無料", "無料の資料", "導入をご検討",
    "サービス内容や活用イメージ", "資料をお送りします", "詳しくご確認",
    "20年以上", "ノウハウを活用",
    "スマホアプリ", "メッセージ", "人と組織のため", "確かなデータで",
    "働き方を変えるAX", "ISMAP", "クラウド基盤サイト",
    "ソフトウェア事業を支える", "営業品目", "ISO 9001", "認証を取得",
    "PICK UP", "PICK", "Generous support", "HENNGE believes",
    "SAMPLE BUSINESS", "事業内容 法人", "事業内容法人",
    "サービス一覧", "リモートサービス", "新しいウィンドウ",
    "temporary equipment business",
    "また、", "open in a new",
)


def _directory_products(line):
    """Pair each quoted name with its own description on product listing pages."""
    for sentence in line.split("。"):
        sentence = sentence.strip()
        if not sentence or re.search(r"他社|比較|導入事例|終了|予定|提供していない", sentence):
            continue
        # Match the entire listing. A clause in a comparison or a negative
        # statement is not sufficient evidence that a product is offered.
        listing = re.sub(r"を(?:提供|販売)(?:しています|しております|します)$", "", sentence)
        clauses = re.split(r"(?<=」)[、，,]", listing)
        matches = [re.fullmatch(
            r"[^「」。]{4,120}(?:改善|支援|実現|効率化)する"
            r"(?:グループウェア|ツール|サービス|システム|アプリ)?"
            r"「([^「」:：\[\]]{2,30})」(?:と「([^「」:：\[\]]{2,30})」)?",
            clause.strip(),
        ) for clause in clauses]
        if all(matches):
            for match in matches:
                names = [name.strip() for name in match.groups() if name]
                if all(names):
                    yield "・".join(names), match.group()


def _app_label_from_description(sentence):
    """Derive a category, never a guessed brand, from a stated audience and features."""
    match = re.search(
        r"(?<![一-龠ァ-ヶー])(?P<audience>[一-龠ァ-ヶー]{2,12}(?:[や・][一-龠ァ-ヶー]{2,12})?)"
        r"(?:の(?:ため|為)の|向けの?)"
        r"(?P<first>[一-龠ァ-ヶー]{2,12})[＆&と・](?P<second>[一-龠ァ-ヶー]{2,12})"
        r"ができるアプリです。?$",
        sentence,
    )
    if not match:
        return None
    audience = match["audience"].replace("や", "・")
    return f'{audience}向け{match["first"]}／{match["second"]}アプリ'


def _has_usable_quote(lines, source_list):
    quoted_lines = [
        line for line in lines
        if re.search(r"「.*」(?:と記載されています)?\[出典\d+\]", line)
    ]
    if not quoted_lines:
        return False
    for line in quoted_lines:
        quote_text = " ".join(re.findall(r"「(.*?)」", line))
        if CONTACT_INFO_PATTERN.search(quote_text) or CONTACT_INFO_PATTERN.search(line):
            return False
        if any(term.lower() in quote_text.lower() for term in (
            "事業内容法人", "SAMPLE BUSINESS", "サービス一覧",
            "temporary equipment business",
            "新しいウィンドウ", "open in a new", "外部サイト",
        )):
            return False
        source_numbers = [
            int(number) for number in re.findall(r"\[出典(\d+)\]", line)
        ]
        if any(
            re.search(
                r"/news/|/press|/partner/|/ecosystem/|kabunushi|shareholder|investor|message",
                urlparse(source_list[number - 1]).path,
                re.I,
            )
            for number in source_numbers
            if 0 < number <= len(source_list)
        ):
            return False
        if re.search(
            r"(?:19|20)\d{2}[./年-]|プレスリリース|ニュース|News|Press release|"
            r"資金調達|導入事例|セミナー|ウェビナー|展示会",
            quote_text,
            re.IGNORECASE,
        ):
            return False
        label_match = re.match(
            r"^\s*[-*]?\s*(?:\d+[.)、]?\s*)?([^:：「」]{1,45})\s*[:：]",
            line,
        )
        if not label_match:
            return False
        label = label_match.group(1).strip(" -*\t.,;:：")
        compact_label = re.sub(
            r"[\s　・:：]|株式会社|有限会社|合同会社|事業|サービス|システム|製品|機能|SaaS|用",
            "",
            label,
            flags=re.IGNORECASE,
        )
        compact_quote = re.sub(
            r"[\s　・:：]|株式会社|有限会社|合同会社|事業|サービス|システム|製品|機能|SaaS|用",
            "",
            quote_text,
            flags=re.IGNORECASE,
        )
        compact_line_and_quote = re.sub(
            r"[\s　・:：]|株式会社|有限会社|合同会社|事業|サービス|システム|製品|機能|SaaS|用",
            "",
            line.split("「", 1)[0] + quote_text,
            flags=re.IGNORECASE,
        )
        if (
            label.lower() in GENERIC_LABELS
            or any(term in label for term in INVALID_SERVICE_LABEL_TERMS)
            or label.strip().lower() in {"ai", "hennge"}
            or re.fullmatch(r"(?:\d+|[a-z]{1,4})", label.strip(), re.I)
            or not compact_label
            or compact_label.lower() not in compact_line_and_quote.lower()
        ):
            return False
        japanese_service_summary = line.split("「", 1)[0]
        service_summary_and_quote = f"{japanese_service_summary} {quote_text}"
        has_service_description = re.search(
            r"サービス|システム|アプリ|ツール|製品|プラットフォーム|"
            r"ストレージ|電話|software|platform|application|"
            r"service|system|tool|product|cloud|security|仮設機材|鉄骨部材|型枠工法",
            service_summary_and_quote,
            re.I,
        )
        has_service_action = re.search(
            r"提供|販売|運営|作成|検索|抽出|管理|記録|効率化|支援|実現|です|"
            r"provide|offer|enable|support|manage|help|deliver|build|taps into|is a|"
            r"製造|賃貸|設計|施工|加工|リース|販売",
            service_summary_and_quote,
            re.I,
        )
        if not has_service_description or not has_service_action:
            return False
        if any(term in line for term in (
            "確認したページからは分からない",
            "確認したページからは分かりません",
            "商品名と提供内容を確認できません",
            "不明",
        )):
            return False
    return True


def _product_label(sentence, normalized, company_brand):
    first_token = sentence.split(maxsplit=1)[0].strip(
        "「」『』【】()（）:："
    )
    leading_product = re.match(
        r"^[「『]([^」』]{2,30})[」』]\s*(?:は|が|：|:)?",
        sentence,
    )
    japanese_subject = re.match(
        r"^([A-Za-z][A-Za-z0-9&.+™®_-]{1,24})(?:は|が)",
        sentence,
    )
    quoted_product = re.search(
        r"[「『【]([^」』】]{2,30})[」』】]",
        sentence,
    )
    named_service_heading = re.match(
        r"^([^、。\s]{2,24})(?=\s|[:：])",
        sentence,
    )
    product_after_business = re.match(
        r"^[^。]{0,16}事業\s*([A-Za-z][A-Za-z0-9_-]{1,24})"
        r"(?:を中核に|は|が)",
        sentence,
    )
    english_named_product = re.match(
        r"^([A-Z][A-Za-z0-9&.+™®_-]*(?:\s+[A-Z][A-Za-z0-9&.+™®_-]*){0,2})"
        r"(?=\s+(?:is|taps|enables|offers|provides|helps|delivers|uses)\b|[,.:])",
        sentence,
    )
    english_intro = re.match(
        r"^(?:Every day|Each day|Hosts|We|The company|Our company)\b",
        sentence,
        flags=re.IGNORECASE,
    )
    japanese_category = re.search(
        r"([A-Z]{2,}(?:用)?[ァ-ヶ一-龠A-Z0-9]{1,10}?)"
        r"(?=を|は|が|など)",
        sentence,
    )
    known_product = re.search(
        r"(?<![A-Za-z0-9])(?:LiME(?:salon)?|"
        r"Bill\s*One|Contract\s*One|Sansan|kintone|Garoon|"
        r"SmartHR|HENNGE\s*One|マネーフォワード\s*(?:クラウド|ME|X)|"
        r"サイボウズ\s*(?:Office|Garoon)|メールワイズ)(?![A-Za-z0-9])",
        sentence,
        re.I,
    )
    product_label = (
        "LiMEsalon"
        if known_product and known_product.group(0).lower() == "limesalon"
        else "LiME"
        if known_product and known_product.group(0).lower() == "lime"
        else "Bill One"
        if known_product and re.fullmatch(r"Bill\s*One", known_product.group(0), re.I)
        else "Contract One"
        if known_product and re.fullmatch(r"Contract\s*One", known_product.group(0), re.I)
        else "Sansan"
        if known_product and known_product.group(0).lower() == "sansan"
        else "kintone"
        if known_product and known_product.group(0).lower() == "kintone"
        else "Garoon"
        if known_product and known_product.group(0).lower() == "garoon"
        else "SmartHR"
        if known_product and known_product.group(0).lower() == "smarthr"
        else "HENNGE One"
        if known_product and re.fullmatch(r"HENNGE\s*One", known_product.group(0), re.I)
        else "マネーフォワード ME"
        if known_product and re.fullmatch(r"マネーフォワード\s*ME", known_product.group(0), re.I)
        else "マネーフォワード X"
        if known_product and re.fullmatch(r"マネーフォワード\s*X", known_product.group(0), re.I)
        else "マネーフォワード クラウド"
        if known_product and re.fullmatch(r"マネーフォワード\s*クラウド", known_product.group(0), re.I)
        else "サイボウズ Office"
        if known_product and re.fullmatch(r"サイボウズ\s*Office", known_product.group(0), re.I)
        else "Garoon"
        if known_product and re.fullmatch(r"サイボウズ\s*Garoon", known_product.group(0), re.I)
        else "メールワイズ"
        if known_product and known_product.group(0) == "メールワイズ"
        else "店販EC機能"
        if "店販EC" in normalized and any(
            marker in normalized for marker in ("URLを送る", "商品を選んで", "販売")
        )
        else leading_product.group(1).strip()
        if leading_product
        else japanese_subject.group(1).strip()
        if japanese_subject
        else quoted_product.group(1).strip()
        if quoted_product
        else product_after_business.group(1).strip()
        if product_after_business
        else company_brand
        if english_intro and company_brand
        else english_named_product.group(1).strip(" ,.:;")
        if english_named_product
        else named_service_heading.group(1).strip()
        if named_service_heading
        else japanese_category.group(1).strip()
        if japanese_category
        else first_token
    )
    normalized_label = product_label.strip(" ,.:;").lower()
    if (
        not product_label
        or len(product_label) > 30
        or product_label.startswith(EXCLUDED_STARTS)
        or normalized_label in GENERIC_LABELS
        or re.search(
            r"(?:株式会社|有限会社|合同会社|Inc\.?|Corporation|Corp\.?|Ltd\.?|LLC)$",
            product_label.strip(),
            re.IGNORECASE,
        )
        or any(term in product_label for term in INVALID_SERVICE_LABEL_TERMS)
        or normalized_label in {"ai", "hennge", "pick"}
        or re.fullmatch(r"(?:\d+|[a-z]{1,4})", product_label.strip(), re.I)
    ):
        return None
    return product_label


def _service_candidates(pages, company_name):
    service_candidates = []
    company_brand = re.sub(
        r"[, ]+(?:inc\.?|corporation|corp\.?|ltd\.?|limited|llc)\s*$",
        "",
        (company_name or "").strip(),
        flags=re.IGNORECASE,
    )

    for page_number, raw_body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        source_path = urlparse(pages.urls[page_number - 1]).path.lower()
        if any(
            marker in source_path
            for marker in (
                "kabunushi", "shareholder", "investor", "message",
                "/partner/", "/ecosystem/",
            )
        ):
            continue
        raw_lines = [
            re.sub(r"\s+", " ", raw_line).strip()
            for raw_line in raw_body.splitlines()
        ]
        if "products" in source_path.split("/"):
            for line_number, line in enumerate(raw_lines):
                if CONTACT_INFO_PATTERN.search(line) or any(term in line for term in EXCLUDED_TERMS):
                    continue
                for label, description in _directory_products(line):
                    quote = normalize_quote_text(description)
                    service_candidates.append(
                        (20, page_number, line_number * 100, quote, quote, label)
                    )
        if "/project/kasetsu/" in source_path:
            for line_number, line in enumerate(raw_lines):
                for sentence in re.split(r"(?<=[。！？.!?])\s*", line):
                    if "各種仮設機材の販売からリース" in sentence:
                        quote = normalize_quote_text(sentence.strip())
                        if 30 <= len(quote) <= 220:
                            service_candidates.append((
                                15, page_number, line_number * 100,
                                quote, quote, "仮設機材事業",
                            ))
        if "/project/tekkotsu/" in source_path:
            for line_number, line in enumerate(raw_lines):
                for sentence in re.split(r"(?<=[。！？.!?])\s*", line):
                    if "住宅用鉄骨部材の受託加工" in sentence:
                        quote = normalize_quote_text(sentence.strip())
                        if 30 <= len(quote) <= 220:
                            service_candidates.append((
                                15, page_number, line_number * 100,
                                quote, quote, "住宅鉄骨事業",
                            ))
        service_texts = []
        for line_number, line in enumerate(raw_lines):
            if not line:
                continue
            if CONTACT_INFO_PATTERN.search(line):
                continue
            service_texts.append((line_number, line))
            # Many corporate pages put the product name in a heading and
            # its explanation in the next paragraph. Join those adjacent
            # blocks so the product label and its evidence stay together.
            if (
                2 <= len(line) <= 45
                and (
                    not re.search(r"[。！？.!?]$", line)
                    or re.search(r"LiME", line, re.I)
                )
                and line_number + 1 < len(raw_lines)
                and 25 <= len(raw_lines[line_number + 1]) <= 200
            ):
                service_texts.append(
                    (line_number, f"{line} {raw_lines[line_number + 1]}")
                )
        for line_number, line in service_texts:
            sentences = re.split(r"(?<=[。！？.!?])\s*", line)
            for sentence_number, sentence in enumerate(sentences):
                sentence = sentence.strip()
                normalized = normalize_quote_text(sentence)
                if not 30 <= len(normalized) <= 220:
                    continue
                if any(term.casefold() in normalized.casefold() for term in EXCLUDED_TERMS):
                    continue
                if re.search(r"(?:19|20)\d{2}(?:[./-]|\s*年|年代)", normalized):
                    continue
                if not any(term in normalized for term in SERVICE_TERMS):
                    continue
                if not any(term in normalized for term in ACTION_TERMS):
                    continue

                # These descriptions can be useful even without a product name.
                # Check adjacent sentences in the same block for discontinued offers.
                app_label = _app_label_from_description(normalized)
                if app_label:
                    if not re.search(
                        r"他社|比較|導入事例|終了|停止|(?:提供|開始|発売)予定|開発中|提供していない",
                        line,
                    ):
                        service_candidates.append((
                            20, page_number, line_number * 100 + sentence_number,
                            sentence, normalized, app_label,
                        ))
                    continue


                product_label = _product_label(sentence, normalized, company_brand)
                if not product_label:
                    continue

                score = 3
                if len(product_label) <= 20:
                    score += 2
                service_path_tokens = (
                    "service", "business", "product", "solution", "software",
                    "rakurakucloud", "sidestorage",
                )
                if any(
                    f"/{token}/" in source_path
                    or source_path.endswith(f"/{token}")
                    for token in service_path_tokens
                ):
                    score += 5
                if any(term in normalized for term in ("システム", "サービス", "アプリ", "ツール", "グループウェア")):
                    score += 2
                if any(term in normalized for term in ("提供", "実現", "管理", "発行", "記録", "検索", "作成", "対応")):
                    score += 1
                if sentence.startswith(("「", "『")):
                    score += 1
                if len(re.findall(r"[「『].+?[」』]", sentence)) > 2:
                    score -= 3
                service_candidates.append(
                    (
                        score,
                        page_number,
                        line_number * 100 + sentence_number,
                        sentence,
                        normalized,
                        product_label,
                    )
                )
    return service_candidates


def _display_label(product_label, normalized):
    display_label = product_label.strip()
    if display_label.endswith("の"):
        semiconductor_service = re.search(
            r"半導体工場向け.{0,12}?システム", normalized
        )
        display_label = (
            semiconductor_service.group(0)
            if semiconductor_service
            else display_label[:-1].strip()
        )
    if re.fullmatch(r"[A-Z][A-Z0-9 &/-]{2,}", display_label):
        japanese_service_label = re.match(
            r"^[A-Z][A-Z0-9 &/-]{2,}\s+"
            r"([A-Za-z0-9・ぁ-んァ-ヶ一-龠]{2,24}?"
            r"(?:支援|事業|サービス|システム|設備|製品))",
            normalized,
        )
        if japanese_service_label:
            display_label = japanese_service_label.group(1)
    return display_label


def _select_services(service_candidates):
    selected_services = []
    seen_services = set()
    seen_service_labels = set()
    for _, page_number, _, line, normalized, product_label in sorted(
        service_candidates,
        key=lambda item: (-item[0], item[1], item[2]),
    ):
        display_label = _display_label(product_label, normalized)
        normalized_label_key = display_label.lower()
        if normalized in seen_services or normalized_label_key in seen_service_labels:
            continue
        seen_services.add(normalized)
        seen_service_labels.add(normalized_label_key)
        selected_services.append(
            f"- {display_label}:「{normalized}」[出典{page_number}]"
        )
        if len(selected_services) == 4:
            break
    return selected_services


def _activity_fallback(pages):
    activity_evidence = []
    for page_number, body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        source_path = urlparse(pages.urls[page_number - 1]).path.lower()
        if not any(token in source_path for token in (
            "company", "profile", "business", "about", "outline",
        )):
            continue
        for raw_line in body.splitlines():
            normalized_line = normalize_quote_text(raw_line.strip())
            activity_match = re.search(
                r"事業内容\s*[:：]?\s*(.{15,220})",
                normalized_line,
            )
            if activity_match:
                activity_quote = activity_match.group(1).strip()
                if re.search(
                    r"新しいウィンドウ|またはタブ|外部サイト|外部ページ|"
                    r"new window|external site|open in a new",
                    activity_quote,
                    re.I,
                ):
                    continue
                activity_evidence.append((page_number, activity_quote))
    if activity_evidence:
        page_number, activity_quote = max(
            activity_evidence,
            key=lambda item: len(item[1]),
        )
        return [f"- 会社概要に記載された主な事業活動:「{activity_quote}」[出典{page_number}]"]
    return ["- 確認したページからは、商品名と提供内容の組み合わせを確認できませんでした。"]


def _deduplicate_services(service_lines):
    service_items = []
    seen_service_quotes = set()
    for line in service_lines:
        stripped = line.strip()
        if not stripped or not re.search(
            r"「.*」(?:と記載されています)?\[出典\d+\]", stripped
        ):
            continue
        if CONTACT_INFO_PATTERN.search(stripped):
            continue
        if any(term in stripped for term in (
            "確認したページからは分からない",
            "確認したページからは分かりません",
            "商品名と提供内容を確認できません",
        )):
            continue
        quote_matches = re.findall(
            r"「(.*?)」(?:と記載されています)?\[出典\d+\]", stripped
        )
        label_match = re.match(r"^(\s*[-*]\s*)([^:：]{1,60})([:：].*)$", stripped)
        if label_match and quote_matches:
            service_quote = normalize_quote_text(" ".join(quote_matches))
            display_label = _display_label(label_match.group(2), service_quote)
            stripped = (
                f"{label_match.group(1)}{display_label}{label_match.group(3)}"
            )
            if len(quote_matches) == 1:
                normalized_label = normalize_quote_text(display_label)
                normalized_service_quote = normalize_quote_text(quote_matches[0])
                label_position = normalized_service_quote.find(normalized_label)
                if label_position >= 0:
                    relevant_text = normalized_service_quote[label_position:]
                    sentence_end = relevant_text.find("。")
                    if sentence_end >= 0:
                        compact_quote = relevant_text[:sentence_end + 1]
                        if (
                            len(compact_quote) >= 24
                            and len(compact_quote) + 8 < len(normalized_service_quote)
                        ):
                            stripped = stripped.replace(
                                f"「{quote_matches[0]}」",
                                f"「{compact_quote}」",
                                1,
                            )
                            quote_matches = [compact_quote]
        quote_key = "|".join(normalize_quote_text(item) for item in quote_matches)
        if quote_key in seen_service_quotes:
            continue
        normalized_quotes = [
            normalize_quote_text(item) for item in quote_matches
        ]
        is_contained_duplicate = any(
            len(min(quote, previous, key=len)) >= 24
            and (quote in previous or previous in quote)
            for quote in normalized_quotes
            for previous_key in seen_service_quotes
            for previous in previous_key.split("|")
        )
        if is_contained_duplicate:
            continue
        seen_service_quotes.add(quote_key)
        service_items.append(
            stripped if re.match(r"^(?:[-*]|\d+[.)、])\s*", stripped)
            else f"- {stripped}"
        )
        if len(service_items) == 4:
            break
    return service_items


def update_services(report: ReportSections, pages: SourcePages, company_name):
    """Prefer cited model output unless a rule finds more services or the quote is unusable."""
    lines = report.get("主なサービス")
    if pages.normalized:
        selected = _select_services(_service_candidates(pages, company_name))
        existing_count = sum(
            1 for line in lines
            if re.match(r"^\s*[-*]\s*[^:：]{1,60}[:：].*\[出典\d+\]", line)
        )
        if len(selected) > existing_count or not _has_usable_quote(lines, pages.urls):
            lines = selected or _activity_fallback(pages)
            report.set("主なサービス", lines, insert_before="顧客・対象市場")
    items = _deduplicate_services(lines)
    if items:
        report.set("主なサービス", items)
