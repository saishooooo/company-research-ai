"""Numbered source text and literal quote checks for model and fallback lines."""

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from report_formatter import normalize_report_headings
from report_quality import REVIEW


def normalize_quote_text(value):
    # HTMLのタグ境界が原因で日本語の途中に入る空白を取り除く。
    normalized = re.sub(r"\s+", " ", value).strip()
    japanese = r"\u3040-\u30ff\u3400-\u9fff\u3000-\u303f"
    normalized = re.sub(rf"(?<=[{japanese}])\s+", "", normalized)
    normalized = re.sub(rf"\s+(?=[{japanese}])", "", normalized)
    # Accessibility text inserted into links is not company content.
    # Remove it consistently from both source and quote comparisons.
    normalized = re.sub(
        r"外部サイトを新しいウィンドウ[、,]?またはタブで開きます。?", "", normalized
    )
    normalized = re.sub(r"新しいウィンドウ[、,]?またはタブで開きます。?", "", normalized)
    return normalized


def _source_bodies(page_text):
    """Preserve raw lines for extraction and normalize copies for quote matching."""
    parts = re.split(r"【出典番号: 出典(\d+) / URL: [^】]+】", page_text)
    page_bodies = {}
    raw_page_bodies = {}
    for position in range(1, len(parts), 2):
        page_number = int(parts[position])
        if position + 1 < len(parts):
            raw_page_bodies[page_number] = parts[position + 1]
            page_bodies[page_number] = normalize_quote_text(parts[position + 1])
    return raw_page_bodies, page_bodies


def _case_pages(urls):
    """News and customer stories may describe another company's executives or staff."""
    case_path_tokens = {
        "news", "press", "press-release", "press-releases", "case", "cases",
        "case-study", "case-studies", "stories", "customer-story", "customer-stories",
        "customer", "customers", "client", "clients", "reference", "references",
        "japanet", "janpanet",
    }
    case_index_names = {"news", "press", "newsroom", "pressroom"}
    case_source_pages = set()
    for page_number, source_url in enumerate(urls, start=1):
        path_parts = [part.lower() for part in urlparse(source_url).path.split("/") if part]
        if (
            len(path_parts) > 1
            and any(part in case_path_tokens for part in path_parts)
            and path_parts[-1] not in case_index_names
        ):
            case_source_pages.add(page_number)
    return case_source_pages


@dataclass
class SourcePages:
    """Share 1-based source numbers across raw extraction, quote checks and links."""

    urls: list[str]
    raw: dict[int, str]
    normalized: dict[int, str]
    case_pages: set[int]
    profile_pages: set[int]

    @classmethod
    def parse(cls, page_text, source_urls):
        urls = source_urls.splitlines()
        raw, normalized = _source_bodies(page_text)
        case_pages = _case_pages(urls)
        profile_pages = set(range(1, len(urls) + 1)) - case_pages
        return cls(urls, raw, normalized, case_pages, profile_pages)


def _single_target(text):
    """Compare explicit ‘X向け’ wording only. Skip lists and ambiguous targets."""
    if text.count("向け") != 1:
        return None
    match = re.search(r"([一-龥々ァ-ヶーA-Za-z0-9]{2,20})\s*向け(?![たてる])", text)
    if not match:
        return None
    prefix = text[:match.start()].rstrip()
    if prefix.endswith(("・", "／", "/", "や", "と", "及び", "および", "など", ",")):
        return None
    if prefix.endswith("、") and not prefix.endswith("は、"):
        return None
    return match[1].casefold()


def _validate_quoted_evidence(text, page_bodies, *, review_line=False):
    """引用符内の文言を取得本文と照合し、正しい出典番号に直す。"""
    output = []
    cursor = 0

    while cursor < len(text):
        opening = text.find("「", cursor)
        if opening < 0:
            output.append(text[cursor:])
            break

        output.append(text[cursor:opening])
        depth = 0
        closing = None
        for index in range(opening, len(text)):
            if text[index] == "「":
                depth += 1
            elif text[index] == "」":
                depth -= 1
                if depth == 0:
                    closing = index
                    break

        if closing is None:
            output.append(text[opening:])
            break

        original_quote = text[opening + 1:closing]
        quote = normalize_quote_text(original_quote)
        citation_match = re.match(
            r"\s*(?:と記載されています\s*)?\[出典\s*(\d+(?:(?:\s*[,、]\s*(?:出典)?\s*\d+))*)\]"
            r"(?:\([^)]+\))?",
            text[closing + 1:],
        )
        if not citation_match:
            # Japanese prose may quote a product name or a paraphrase
            # before its actual evidence quote. Only a quote immediately
            # followed by a citation is an evidence quote to validate.
            output.append(text[opening:closing + 1])
            cursor = closing + 1
            continue
        claimed_numbers = [int(n) for n in re.findall(r"\d+", citation_match.group(1))]
        matching_pages = [
            number for number, body in page_bodies.items()
            if quote and "〔中略〕" not in quote and quote in body
        ]

        if not matching_pages:
            output.append(f"「{original_quote}」[引用元未確認]")
        else:
            actual_number = next(
                (number for number in claimed_numbers if number in matching_pages),
                matching_pages[0],
            )
            evidence = f"「{quote}」[出典{actual_number}]"
            if review_line and text.count("[出典") == 1:
                claim = _single_target(text[:opening])
                source = _single_target(quote)
                # A more specific expression like 半導体工場 can include 工場.
                if claim and source and claim not in source and source not in claim:
                    return (
                        f"- {REVIEW}要約と引用で「〜向け」の表記が異なります。"
                        f"原文をご確認ください。{evidence}"
                    )
            output.append(evidence)

        cursor = closing + 1 + len(citation_match.group(0))

    return "".join(output)


def verified_sections(report_text, page_bodies):
    report_text, allowed_headings = normalize_report_headings(report_text)
    report_text = _validate_quoted_evidence(report_text, page_bodies)
    report_text = re.sub(
        r"(?m)^.*\[引用元未確認\].*(?:\r?\n|$)",
        "",
        report_text,
    )

    # Only a same-line claim with a quote verified against the numbered page
    # may pass through. Unknown fields are added below from deterministic checks;
    # this prevents an unsupported claim from surviving just because its line
    # ends with “the public page does not say”.
    verified_lines = []
    for line in report_text.splitlines():
        stripped_line = line.strip()
        if (
            stripped_line.startswith("## ")
            or re.search(r"「.*」(?:と記載されています)?\[出典\d+\]", stripped_line)
        ):
            verified_lines.append(line)
    # Geminiが見出しより前に要約を出すことがあるため、定義済みの
    # セクション内だけを表示し、前置きと重複文を除く。
    section_lines = []
    inside_allowed_section = False
    for line in verified_lines:
        stripped_line = line.strip()
        if stripped_line.startswith("## "):
            heading = stripped_line[3:].strip()
            inside_allowed_section = heading in allowed_headings
            if inside_allowed_section:
                section_lines.append(f"## {heading}")
        elif inside_allowed_section:
            section_lines.append(line)
    return "\n".join(section_lines)


def verify_generated_lines(report_text, page_bodies):
    """Check quotes added by fallback rules as well as those supplied by the model."""
    for line in report_text.splitlines():
        if "[出典" in line:
            line = _validate_quoted_evidence(line, page_bodies, review_line=True)
            if "[引用元未確認]" in line:
                continue
        yield line
