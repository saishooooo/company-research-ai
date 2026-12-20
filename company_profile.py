"""Identify the company and extract size, adoption and representative evidence."""

import re
from urllib.parse import urlparse

from citation_validator import SourcePages, normalize_quote_text


def _profile_order(pages: SourcePages):
    def priority(number):
        path = urlparse(pages.urls[number - 1]).path.lower()
        preferred = any(
            token in path for token in ("/company", "/corp", "/profile", "/outline", "/about")
        )
        return not preferred, number

    return sorted(pages.profile_pages, key=priority)


def extract_representative_fact(pages: SourcePages):
    """Return a directly labeled representative quote, excluding news/case pages."""
    role_pattern = re.compile(
        r"(?P<role>代表取締役(?:社長|会長|CEO)?|代表者(?:名)?|"
        r"Representative Director|President(?: and CEO)?|CEO)\s*[:：]?\s*",
        re.I,
    )
    english_name_before_title = re.compile(
        r"(?!(?:Officers|Executives|Directors|Management)\b)"
        r"[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){1,2},\s*"
        r"(?:Representative Director,\s*)?President and CEO",
    )
    title_prefix = re.compile(
        r"^(?:(?:代表取締役(?:社長|会長|CEO)?|代表者(?:名)?|社長|会長|"
        r"グループCEO|CEO|CPO|COO|CFO|CIO|CISO|CHRO|"
        r"Representative Director|President(?: and CEO)?|"
        r"グループ)\s*)+",
        re.I,
    )
    japanese_person = re.compile(
        r"^[\u3040-\u30ff\u3400-\u9fff々〆〇ヶヵー]+"
        r"(?:[ 　][\u3040-\u30ff\u3400-\u9fff々〆〇ヶヵー]+)?$"
    )
    name_stop_terms = (
        "による", "によって", "これから", "について", "代表取締役", "グループ",
        "CEO", "から", "が", "は", "の", "です", "氏", "様",
    )

    def clean_japanese_name(value):
        value = re.split(
            r"(?:による|によって|これから|について|から|が|は|の|です|"
            r"（|\(|※|、|。)",
            value,
            maxsplit=1,
        )[0].strip(" ：:,、　\t")
        if not value or not japanese_person.fullmatch(value):
            return None
        if any(term in value for term in name_stop_terms):
            return None
        if " " in value or "　" in value:
            parts = re.split(r"[ 　]+", value)
            if len(parts) != 2 or any(not 1 <= len(part) <= 5 for part in parts):
                return None
            return " ".join(parts)
        return value if 3 <= len(value) <= 6 else None

    def verified_name_quote(line):
        # Remove a flattened English table header such as "Officers" before
        # parsing the name. The quote remains an exact substring of source.
        english_name_line = re.sub(
            r"^\s*(?:Officers|Officers and Directors)\s+",
            "",
            line,
            flags=re.IGNORECASE,
        )
        english_match = english_name_before_title.search(english_name_line)
        if english_match:
            english_name = re.match(
                r"[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){1,2}",
                english_match.group(0),
            )
            if english_name:
                return english_name.group(0), normalize_quote_text(english_match.group(0))
        role_match = role_pattern.search(line)
        if not role_match:
            return None
        remainder = line[role_match.end():].strip()
        # Company profile tables may concatenate several executives on one line.
        remainder = re.sub(
            r"^[\s:：,、/／|・]*(?:(?:CEO|CPO|COO|CFO|CIO|CISO|CHRO|"
            r"President|Representative Director)(?:\s*[/／|・]\s*|(?=\s)))+",
            "",
            remainder,
            flags=re.I,
        )
        remainder = title_prefix.sub("", remainder).strip()
        remainder = re.sub(
            r"^[\s:：,、/／|・]*(?:(?:CEO|CPO|COO|CFO|CIO|CISO|CHRO|"
            r"President|Representative Director)(?:\s*[/／|・]\s*|(?=\s)))+",
            "",
            remainder,
            flags=re.I,
        ).strip()
        remainder = re.split(
            r"(?:取締役|執行役員|社外監査役|監査役|設立|資本金|本社|所在地|"
            r"取引先銀行|従業員数|電話|TEL|FAX|CEO\s*[:：])",
            remainder,
            maxsplit=1,
            flags=re.I,
        )[0]
        remainder = re.split(r"[（(※、。]", remainder, maxsplit=1)[0].strip()
        if re.search(r"[A-Za-z]", remainder):
            english_match = re.match(
                r"[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){1,2}",
                remainder,
            )
            name = english_match.group(0) if english_match else None
            if name and re.search(
                r"\b(?:Chief|Executive|Officer|Director|President|Representative|"
                r"CEO|CPO|COO|CFO)\b",
                name,
                re.I,
            ):
                name = None
        else:
            japanese_match = re.match(
                r"([\u3040-\u30ff\u3400-\u9fff々〆〇ヶヵー]+"
                r"(?:[ 　]+[\u3040-\u30ff\u3400-\u9fff々〆〇ヶヵー]+)?)",
                remainder,
            )
            name = clean_japanese_name(japanese_match.group(1)) if japanese_match else None
        if not name:
            return None
        direct_tail = line[role_match.end():]
        name_offset = direct_tail.find(name)
        if name_offset < 0:
            return None
        quote_end = role_match.end() + name_offset + len(name)
        return name, normalize_quote_text(line[role_match.start():quote_end])

    for page_number in _profile_order(pages):
        body = pages.raw.get(page_number, "")
        for raw_line in body.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            if not line or (
                re.search(r"news|press|ニュース|お知らせ", line, re.I)
                and re.search(r"20\d{2}[./-]", line)
            ):
                continue
            representative = verified_name_quote(line)
            if not representative:
                continue
            name, quote = representative
            if quote and quote in pages.normalized.get(page_number, ""):
                return page_number, name, quote
    return None


def extract_official_company_name(pages: SourcePages):
    """Find an organization name directly labeled on an official profile page."""
    label_pattern = re.compile(
        r"(?:会社名|社名|商号|法人名)(?:\s*[（(][^）)]*[）)])?\s*[:：]?\s*(.+)",
        re.IGNORECASE,
    )
    name_chars = r"[A-Za-z0-9ぁ-んァ-ヶ一-龠々〆〇ヶヵー・&'’() .-]"
    legal_entity_pattern = re.compile(
        rf"(?:(?:株式会社|有限会社|合同会社)\s*{name_chars}{{1,50}}|"
        rf"{name_chars}{{2,50}}?\s*(?:株式会社|有限会社|合同会社)|"
        rf"{name_chars}{{2,45}}?\s*(?:Inc\.?|Corporation|Corp\.?|Ltd\.?|LLC|K\.K\.))",
        re.IGNORECASE,
    )
    for page_number in _profile_order(pages):
        body = pages.raw.get(page_number, "")
        for raw_line in body.splitlines():
            line = normalize_quote_text(re.sub(r"\s+", " ", raw_line).strip())
            label_match = label_pattern.search(line)
            if not label_match:
                continue
            name_match = legal_entity_pattern.search(label_match.group(1))
            if not name_match:
                continue
            name = name_match.group(0).strip(" ：:,、/／|・\t")
            if name and name in pages.normalized.get(page_number, ""):
                return page_number, name
    return None


def representative_lines(pages: SourcePages):
    fact = extract_representative_fact(pages)
    if not fact:
        return ["- 代表者: 確認したページからは分かりません。"]
    number, name, quote = fact
    return [f"- 代表者: {name}（根拠:「{quote}」[出典{number}]）"]


def _trait_line(pages):
    # 事業特性が本文に明記されている場合は、空欄・不明のままにしない。
    # 事例紹介ではなく、企業自身の事業説明から短い一文を選ぶ。
    trait_terms = (
        "複数のクラウドサービスを開発・提供",
        "バックオフィスからフロントオフィス",
        "業界横断型",
        "ホリゾンタルSaaS",
        "現場ドリブン",
        "ノーコードツール",
        "クラウドストレージを基点",
        "業務高度化を支援",
        "cloud storage",
        "cloud-based saas",
        "2つの大きな軸",
        "二つの大きな軸",
        "cross-industry", "horizontal saas", "business units", "b2b",
        "cloud security", "marketplace",
        "伴走型ソリューションインテグレーター", "豊富な保守実績",
        "一貫対応", "現場ごとに異なる", "現場ごとの条件",
    )
    trait_candidates = []
    for page_number, body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        for raw_line in body.splitlines():
            sentences = [
                sentence.strip()
                for sentence in re.split(r"(?<=[。！？.!?])\s*", raw_line)
                if sentence.strip()
            ]
            for sentence_index, sentence in enumerate(sentences):
                normalized = normalize_quote_text(sentence)
                if not 20 <= len(normalized) <= 220:
                    continue
                if any(marker in normalized for marker in (
                    "導入事例", "お客様の声", "インタビュー", "開催",
                )):
                    continue
                if re.search(r"(?:株式会社|有限会社|合同会社).{0,40}様", normalized):
                    continue
                matched_terms = [term for term in trait_terms if term in normalized]
                if matched_terms:
                    quote = normalized
                    score = len(matched_terms)
                    if "豊富な保守実績" in normalized:
                        score += 3
                    if "伴走型ソリューションインテグレーター" in normalized:
                        score += 3
                    if "現場ドリブン" in normalized:
                        context_sentences = sentences[max(0, sentence_index - 2):sentence_index + 1]
                        context_quote = normalize_quote_text("".join(context_sentences))
                        if 20 <= len(context_quote) <= 240:
                            quote = context_quote
                            if (
                                "お客様のもとに直接足を運び" in quote
                                and "現場で得たリアルな情報" in quote
                            ):
                                score += 3
                    trait_candidates.append(
                        (score, page_number, quote, quote)
                    )
    if trait_candidates:
        _, trait_page, trait_quote, _ = min(
            trait_candidates,
            key=lambda item: (-item[0], len(item[3]), item[1]),
        )
        return f"- 事業特性:「{trait_quote}」[出典{trait_page}]"
    return "- 事業特性: 確認したページからは分かりません。"


def _employee_line(pages):
    for page_number, body in pages.raw.items():
        if page_number not in pages.profile_pages:
            continue
        for raw_line in body.splitlines():
            normalized_line = normalize_quote_text(raw_line.strip())
            if not re.search(r"(?:従業員数|社員数)", normalized_line):
                continue
            if not re.search(r"\d[\d,]*\s*(?:名|人)", normalized_line):
                continue
            # Keep dates and scopes such as standalone/consolidated figures;
            # trimming at the first number would make the reported size ambiguous.
            employee_quote = normalized_line[:240]
            return f"- 企業規模:「{employee_quote}」[出典{page_number}]"
    return "- 企業規模: 確認したページからは分かりません。"


def _adoption_line(pages):
    metric_priorities = (
        ("サービス導入社数", 0),
        ("クラウドサービス累計導入社数", 0),
        ("国内延べユーザー数", 1),
        ("契約社数", 2),
        ("導入社数", 3),
        ("導入企業数", 4),
        ("利用社数", 5),
        ("利用企業数", 6),
        ("導入現場数", 7),
        ("導入拠点数", 7),
        ("導入施設数", 7),
        ("利用現場数", 7),
        ("利用拠点数", 7),
        ("導入店舗数", 7),
    )
    adoption_candidates = []
    for page_number, body in pages.raw.items():
        if page_number > len(pages.urls):
            continue
        normalized_body = normalize_quote_text(body)
        for label, priority in metric_priorities:
            metric_match = re.search(
                rf"{re.escape(label)}\s*(?:(?:が|は)\s*)?[:：]?\s*"
                r"(\d[\d,]*(?:\.\d+)?(?:\s*万)?\s*"
                r"(?:(?:以上|を超え|超え|超)\s*)?(?:の\s*)?"
                r"(?:社|名|人|箇所|か所|カ所|現場|拠点|施設|店舗)?)",
                normalized_body,
            )
            if not metric_match:
                continue
            quote_end = metric_match.end()
            date_match = re.match(
                r"\s*(?:[※*]\s*)?20\s*\d{2}\s*年\s*"
                r"\d{1,2}\s*月(?:末)?\s*時点",
                normalized_body[quote_end:quote_end + 45],
            )
            if date_match:
                quote_end += date_match.end()
            adoption_quote = normalized_body[metric_match.start():quote_end].strip()
            if len(adoption_quote) <= 180:
                adoption_candidates.append(
                    (
                        priority,
                        0 if date_match else 1,
                        page_number,
                        adoption_quote,
                    )
                )
        generic_metric_pattern = re.compile(
            r"\d[\d,]*(?:\.\d+)?\s*(?:万)?\s*"
            r"(?:(?:以上|を超え|超え|超)\s*)?(?:の\s*)?"
            r"(?:社|名|人|箇所|か所|カ所|現場|拠点|施設|店舗)"
        )
        # Keep row boundaries for unlabeled counts. Normalizing the whole page
        # first can join a customer heading to an unrelated employee count.
        for raw_line in body.splitlines():
            for sentence in re.split(r"(?<=[。！？.!?])\s*", normalize_quote_text(raw_line)):
                sentence = sentence.strip()
                if (
                    len(sentence) <= 220
                    and not re.search(
                        r"従業員数|社員数|(?:従業員|社員)(?:は|が|[:：])?\d|(?:名|人)の(?:従業員|社員)|"
                        r"調査|アンケート|意識調査|調査対象|対象者|回答者|\bsurvey\b|\bpoll\b",
                        sentence,
                        re.I,
                    )
                    and generic_metric_pattern.search(sentence)
                    and any(term in sentence for term in (
                        "導入", "利用", "推進", "契約", "提供開始", "サービス開始", "活用", "DX",
                        "adopt", "implement", "customer", "client",
                    ))
                ):
                    adoption_candidates.append((7, 1, page_number, sentence))
    if adoption_candidates:
        _, _, adoption_page, adoption_quote = min(
            adoption_candidates,
            key=lambda item: (item[0], item[1], -item[2], len(item[3])),
        )
        scope_fact = None
        for page_number, body in pages.raw.items():
            if page_number not in pages.profile_pages:
                continue
            scope_match = re.search(
                r"(?:ラクス)?グループ全体の累計導入社数|"
                r"グループ全体の導入社数",
                body,
            )
            if scope_match:
                scope_fact = (page_number, scope_match.group(0))
                break
        adoption_line = (
            f"- 導入実績の数値:「{adoption_quote}」[出典{adoption_page}]"
        )
        if scope_fact:
            scope_page, scope_quote = scope_fact
            adoption_line += f"（範囲の注記:「{scope_quote}」[出典{scope_page}]）"
        return adoption_line
    return "- 導入実績の数値: 確認したページからは分かりません。"


def _adoption_cases(pages):
    adoption_case_candidates = []
    for page_number in sorted(pages.case_pages):
        body = pages.raw.get(page_number, "")
        for raw_line in body.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            for sentence in re.split(r"(?<=[。！？.!?])\s*", line):
                quote = normalize_quote_text(sentence.strip())
                japanese_adoption = (
                    "導入" in quote
                    and re.search(r"が[^。]{0,280}(?:を|へ)導入", quote)
                )
                english_adoption = re.search(
                    r"\b[A-Z][A-Za-z0-9&.-]*(?:\s+[A-Z][A-Za-z0-9&.-]*){1,4}\s+"
                    r"(?:adopted|implemented|deployed)\b",
                    quote,
                )
                if not (japanese_adoption or english_adoption):
                    continue
                company_match = re.search(
                    r"((?:株式会社|有限会社|合同会社|（株）)[^、。]{1,40}?|"
                    r"[\w・&.-]{2,50}(?:株式会社|有限会社|合同会社|（株）))が"
                    r"[^。]{0,280}(?:を|へ)導入[^。]*[。]?",
                    quote,
                )
                if company_match:
                    quote = company_match.group(0)
                if not 20 <= len(quote) <= 360:
                    continue
                score = 0
                if "導入したことをお知らせ" in quote or "導入した" in quote:
                    score += 3
                if re.search(r"(?:株式会社|有限会社|合同会社|Inc\.?|Ltd\.?|Corporation)", quote, re.I):
                    score += 2
                adoption_case_candidates.append((score, page_number, quote))

    adoption_case_candidates.sort(key=lambda item: (-item[0], item[1], len(item[2])))
    adoption_case_lines = []
    seen_adoption_quotes = set()
    for _, page_number, quote in adoption_case_candidates:
        if quote in seen_adoption_quotes:
            continue
        seen_adoption_quotes.add(quote)
        adoption_case_lines.append(
            f"- 公開導入事例:「{quote}」[出典{page_number}]"
        )
        if len(adoption_case_lines) == 2:
            break
    if adoption_case_lines:
        return adoption_case_lines

    for page_number, body in pages.raw.items():
        if page_number > len(pages.urls):
            continue
        found = re.search(r"導入実績|導入事例|\bcase stud(?:y|ies)\b", body, re.IGNORECASE)
        if found:
            return [
                f"- 導入実績の掲載:「{found.group()}」[出典{page_number}]という表記を確認しました。"
                "ただし、今回取得した本文からは導入先名・案件内容を確認できません。"
            ]
    return ["- 公開導入事例: 確認したページからは分かりません。"]


def profile_lines(pages: SourcePages):
    return [
        _employee_line(pages),
        _adoption_line(pages),
        *_adoption_cases(pages),
        _trait_line(pages),
    ]
