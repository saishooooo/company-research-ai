"""Count sections containing citations after validate_report_citations()."""
import re

BOTH = "主要2項目取得"
PARTIAL = "部分取得"
INSUFFICIENT = "情報不足"
REVIEW = "【要確認】"
REPORT_STATUSES = (BOTH, PARTIAL, INSUFFICIENT)
CORE = {"会社の事業", "主なサービス"}
COMPANY_SECTIONS = CORE | {
    "代表者", "顧客・対象市場", "新規事業・最近の動き", "企業規模・導入実績・事業特性",
}
LINK = re.compile(r"」(?:と記載されています)?\[出典([1-9]\d{0,2})\]\(")


def classify_report(validated_report, company_urls):
    """Use verified output and the original company URL list, without external sources.

    This measures coverage. It does not establish the truth of each claim.
    """
    urls = [url.strip() for url in company_urls.splitlines() if url.strip()]
    covered = set()
    section = ""
    for line in validated_report.splitlines():
        line = line.strip()
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if section not in COMPANY_SECTIONS or "公式ページ記載の会社名" in line:
            continue
        if line.startswith(f"- {REVIEW}"):
            continue
        for link in LINK.finditer(line):
            index = int(link.group(1)) - 1
            if index >= len(urls) or not line.startswith(urls[index] + ")", link.end()):
                continue
            # Do not count bare source links or empty quotes.
            prefix = line[:link.start()].rstrip()
            if "「" in prefix and not prefix.endswith("「"):
                covered.add(section)
                break
    if CORE <= covered:
        return BOTH
    return PARTIAL if covered else INSUFFICIENT


def report_counts(history):
    """Exclude old '成功', transport failures and other unclassified attempts."""
    return {s: sum(row["結果"] == s for row in history) for s in REPORT_STATUSES}
