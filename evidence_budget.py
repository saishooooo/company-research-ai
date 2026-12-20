"""Choose bounded excerpts while keeping each numbered source and URL together."""
import re
from urllib.parse import urlsplit

_PAGE = re.compile(
    r"(?:^|/)(?:company|about|corporate|profile|business|service[s]?|product[s]?|solution[s]?)(?:[./_-]|$)"
    r"|会社概要|事業(?:紹介|内容)|製品|サービス", re.I
)
_HEADING = re.compile(
    r"会社概要|事業内容|事業紹介|主な事業|主力|主要製品|取扱商品|製品紹介|サービス紹介|"
    r"our (?:services|products|business)|what we do", re.I
)
_OFFERING = re.compile(r"製品|商品|サービス|システム|事業|products?|services?|platform", re.I)
_ACTION = re.compile(r"提供|運営|販売|開発|製造|支援|向け|provide|develop|offer|manufacture", re.I)
_GAP = "\n〔中略〕\n"


def _weight(url, title):
    return 2 if _PAGE.search(urlsplit(url).path) or _PAGE.search(title) else 1


def _allocate(lengths, weights, available):
    """Keep short pages whole. Redistribute spare space after each page fills."""
    sizes = [min(length, 1000) for length in lengths]
    available -= sum(sizes)
    while available > 0:
        active = [i for i, length in enumerate(lengths) if sizes[i] < length]
        if not active:
            break
        unit = max(1, available // sum(weights[i] for i in active))
        for i in active:
            extra = min(available, lengths[i] - sizes[i], unit * weights[i])
            sizes[i] += extra
            available -= extra
    return sizes


def _ranked_passages(text):
    # Rate sentences, including the line after a short section heading.
    # Limit unusually long lines so that one element cannot take the whole budget.
    under_heading = False
    for match in re.finditer(r"[^。！？!?\n]{1,400}[。！？!?]?|[。！？!?]", text):
        part = match.group()
        heading = bool(_HEADING.search(part))
        describes = bool(_OFFERING.search(part) and _ACTION.search(part))
        score = 4 * describes + 3 * under_heading + 2 * heading
        under_heading = heading and len(part) <= 40
        if score:
            yield (-score, match.start(), match.end())


def _excerpt(text, limit):
    if len(text) <= limit:
        return text

    # Start with the lead. Reserve up to half for relevant passages farther down.
    # Keep original order and put a visible break between nonadjacent excerpts.
    lead = limit // 2
    remaining = limit - lead
    selected = []
    for _, start, end in sorted(_ranked_passages(text)):
        if end <= lead:
            continue
        cost = end - max(start, lead) + (len(_GAP) if start > lead else 0)
        if cost <= remaining:
            selected.append((start, end, cost))
            remaining -= cost

    # When the expanded lead reaches an excerpt, spend the saved separator and
    # overlapping characters on the next part of the original text.
    lead += remaining
    tail = []
    for start, end, cost in sorted(selected):
        if start <= lead:
            lead += cost
        elif tail and not text[tail[-1][1]:start].strip() and start - tail[-1][1] <= len(_GAP):
            tail[-1] = (tail[-1][0], end)
        else:
            tail.append((start, end))
    return _GAP.join([text[:lead].rstrip(), *(text[a:b] for a, b in tail)]).rstrip()


def build_evidence(pages, max_chars):
    """Budget headers and bodies together. Never emit a URL without its text."""
    selected = []
    seen = set()
    reserved = 0
    overhead = 0
    for body, url, title in pages:
        # The parser reserves this marker for app-generated source headers.
        body = body.strip().replace("【出典番号:", "［出典番号:")
        if not body or not url or url in seen or "】" in url or len(url.splitlines()) != 1:
            continue
        title = " ".join(title.split()).replace("】", "]")[:160]
        label = f" / ページ名: {title}" if title else ""
        header = f"【出典番号: 出典{len(selected)+1} / URL: {url}{label}】\n"
        header_cost = len(header) + (2 if selected else 0)
        minimum = min(len(body), 1000)
        if reserved + header_cost + minimum > max_chars:
            continue
        seen.add(url)
        selected.append((header, body, url, _weight(url, title)))
        reserved += header_cost + minimum
        overhead += header_cost

    limits = _allocate([len(p[1]) for p in selected], [p[3] for p in selected],
                       max_chars - overhead)
    sections = [header + _excerpt(body, limit)
                for (header, body, _, _), limit in zip(selected, limits)]
    return "\n\n".join(sections), "\n".join(p[2] for p in selected)
