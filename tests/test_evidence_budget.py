"""Only HTTP is simulated. Exercise discovery, extraction and the model input."""
from unittest.mock import patch

import pytest

import site_fetcher
from analysis_core import make_prompt
from scripts.verify_live_sites import _source_bodies, _source_page_titles

ROOT = "https://a.example/"
CHILDREN = ["/company/", "/company/about/", "/service/1/", "/service/2/", "/service/3/"]
PATHS = ["/", *CHILDREN, "/service/1/sub1/", "/service/2/sub2/", "/service/3/sub3/", "/service/3/sub4/"]
PRODUCT = "主力製品「サンプル工程表」は工場向けの生産管理サービスです。"


def ten_pages(size, target, offset):
    site = {}
    for path in PATHS:
        links = CHILDREN if path == "/" else [
            link for link in PATHS[6:] if link.startswith(path) and path != link
        ]
        nav = "".join(
            f'<a href="{link}">{"会社情報" if "company" in link else "サービス紹介"}</a>'
            for link in links
        )
        body = ("当社の歩みや事業の沿革について詳しくご紹介します。" * 300)[:size]
        if path == target:
            body = body[:offset] + PRODUCT + body[offset + len(PRODUCT):]
        site[ROOT + path[1:]] = (
            f'<html><head><meta charset="utf-8"></head><body><nav>{nav}</nav>'
            f'<main><p>{body}</p></main></body></html>'
        ).encode()
    return site


@pytest.mark.parametrize("size,target,offset,number", [
    (600, "/service/1/sub1/", 0, 10),
    (5000, "/service/1/sub1/", 0, 10),
    (5000, "/company/about/", 1800, 4),
    (5000, "/", 3000, 1),
])
def test_ten_pages_cover_late_and_deep_product_information(size, target, offset, number):
    site = ten_pages(size, target, offset)
    with patch.object(site_fetcher, "_fetch_bounded_response",
                      lambda url, timeout: (site[url], url, {"content-type": "text/html"})):
        text, urls = site_fetcher.fetch_company_pages(ROOT)
    prompt, evidence, listed = make_prompt("テスト企業", text, urls)
    bodies = _source_bodies(evidence)
    assert 0 < len(evidence) <= 20_000
    assert listed.splitlines()[number-1] == ROOT + target[1:]
    assert PRODUCT in prompt and PRODUCT in bodies.get(number, "")
    assert [entry["url"] for entry in _source_page_titles(evidence)] == listed.splitlines()
    assert sorted(bodies) == list(range(1, 11))
    assert all(body.strip() for body in bodies.values())
    if size == 600:
        assert all(len(body.strip()) == 600 for body in bodies.values())


def test_unusable_page_has_no_citable_url(monkeypatch):
    monkeypatch.setattr(site_fetcher, "_read_page", lambda *a, **k: ("", ROOT, "", []))
    assert site_fetcher.fetch_company_pages(ROOT) == ("", "")


def test_too_short_page_has_no_citable_url(monkeypatch):
    monkeypatch.setattr(site_fetcher, "_read_page", lambda *a, **k: ("字"*249, ROOT, "", []))
    assert site_fetcher.fetch_company_pages(ROOT) == ("", "")
