"""Compare two local versions on the same public HTML without a Gemini key."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
from time import perf_counter
from unittest.mock import patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import site_fetcher
from analysis_core import validate_report_citations
from report_quality import classify_report
from scripts.verify_live_sites import _audit_report, _source_bodies, _source_page_titles


def load_baseline(directory, module_name):
    spec = importlib.util.spec_from_file_location("before_" + module_name, directory / (module_name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def before_fetcher(directory):
    return load_baseline(directory, "site_fetcher")


def fallback_metrics(validate, text, urls, case):
    """Measure only deterministic recovery when the model supplied no answers."""
    unknown = "## 会社の事業\n- 確認したページからは分かりません。\n## 主なサービス\n- 確認したページからは分かりません。"
    report = validate(unknown, text, urls, company_name=case["company"])
    audit = _audit_report(report, text, urls)
    citations = audit["citations"]
    # For the 20-site panel, ask whether the matching term is in the relevant
    # section's quote. A service name in the company-name line does not count.
    section_hits = []
    for section, term in zip(("会社の事業", "主なサービス"), case["expected_terms"]):
        content = report.partition(f"## {section}\n")[2].partition("\n## ")[0]
        lines = [line for line in content.splitlines()
                 if "公式ページ記載の会社名" not in line and not line.startswith("- 【要確認】")]
        section_hits.append(any(
            c["url_matches_number"] and c["quote_exists_on_linked_page"]
            and indicators(c["quote"], [term])[0]
            and any(f'「{c["quote"]}」' in line for line in lines)
            for c in citations
        ))
    return {
        "status": classify_report(report, urls),
        "business": audit["field_checks"]["company_business"],
        "services": audit["field_checks"]["main_services"],
        "citations": len(citations),
        "matched": sum(c["url_matches_number"] and c["quote_exists_on_linked_page"] for c in citations),
        "unmatched_adoption_label": sum(
            c["quote"] == "導入実績" and not c["quote_exists_on_linked_page"] for c in citations
        ),
        "terms_in_section_quotes": section_hits,
        "terms_in_quotes": [
            any(indicators(c["quote"], [term])[0] for c in citations)
            for term in case["expected_terms"]
        ],
    }


def indicators(text, terms):
    """Never count company names in generated source headers as page content."""
    body = re.sub(r"(?m)^【出典番号: [^\n]+】$", "", text)
    body = re.sub(r"\s+", "", body).casefold()
    return [re.sub(r"\s+", "", t).casefold() in body for t in terms]


def coverage(text, urls):
    """Only count URLs whose own numbered body actually reached the prompt."""
    bodies = _source_bodies(text)
    headers = _source_page_titles(text)
    listed = urls.splitlines()
    aligned = sum(
        n <= len(headers) and headers[n-1]["url"] == url and bool(bodies.get(n, "").strip())
        for n, url in enumerate(listed, start=1)
    )
    return {"pages": len(listed), "body_pages": aligned, "orphan_urls": len(listed) - aligned}


def compare(old, current, case, baseline_validator=None):
    # Only the original retrieval contacts the network. Replay its HTTP responses
    # in memory to avoid double requests and mixing different page versions.
    responses = {}
    fetch = current._fetch_bounded_response

    def record(url, timeout):
        try:
            response = fetch(url, timeout)
        except requests.RequestException as error:
            responses[url] = error
            raise
        responses[url] = response
        return response

    def replay(url, timeout):
        if url not in responses:
            raise RuntimeError("Page selection changed. Re-record the comparison.")
        response = responses[url]
        if isinstance(response, Exception):
            raise response
        return response

    row = {"company": case["company"]}
    for label, module, get in (("before", old, record), ("after", current, replay)):
        started = perf_counter()
        try:
            with patch.object(module, "_fetch_bounded_response", get):
                text, urls = module.fetch_company_pages(case["url"])
        except requests.RequestException as exc:
            row[label] = {"error": type(exc).__name__}
        else:
            row[label] = {
                "chars": len(text),
                **coverage(text, urls),
                "terms": indicators(text, case["expected_terms"]),
            }
        key = "fetch_ms" if label == "before" else "replay_ms"
        row[label][key] = round((perf_counter() - started) * 1000)
        if baseline_validator and row[label].get("chars"):
            validator = baseline_validator if label == "before" else validate_report_citations
            row[label]["fallback"] = fallback_metrics(validator, text, urls, case)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True, help="Trusted local checkout of the baseline")
    parser.add_argument("--cases", type=Path, default=ROOT / "scripts/retrieval_cases.json")
    args = parser.parse_args()
    old = before_fetcher(args.before)
    old_validator = load_baseline(args.before, "analysis_core").validate_report_citations
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    count = 0
    for case in cases:
        row = compare(old, site_fetcher, case, old_validator)
        print("RETRIEVAL", json.dumps(row, ensure_ascii=False), flush=True)
        count += bool(row["after"].get("chars"))
    if not count:
        raise SystemExit("No readable company pages")


if __name__ == "__main__":
    main()
