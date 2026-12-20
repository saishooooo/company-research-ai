import json
import sys
from unittest.mock import Mock, call

import pytest

from scripts import check_site_search as search


def panel(n):
    return [{"company": f"サンプル{i}", "url": "https://www.example.jp/company",
             "address": "非公開の所在地", "reference_url": "https://other.example.jp/"}
            for i in range(n)]


def test_default_does_not_load_credentials_or_make_requests(monkeypatch, tmp_path, capsys):
    data = tmp_path / "cases.json"
    data.write_text(json.dumps(panel(2)))
    key, lookup = Mock(), Mock()
    monkeypatch.setattr(search, "_get_api_key", key)
    monkeypatch.setattr(search, "find_official_site_candidates", lookup)
    monkeypatch.setattr(sys, "argv", ["check_site_search.py", "--cases", str(data)])
    search.main()
    key.assert_not_called()
    lookup.assert_not_called()
    summary = json.loads(capsys.readouterr().out)
    assert summary["unmeasured"] == 2 and not summary["measured"]
    assert summary["top1_rate"] is summary["top5_rate"] is summary["median_search_seconds"] is None


def test_rank_exact_www_only_empty_is_miss_and_error_excluded(monkeypatch):
    matches = {"url": "http://EXAMPLE.jp/product?a=private"}
    alternate = {"url": "https://other.example.jp/"}
    lookup = Mock(side_effect=[
        [matches], [alternate] * 4 + [matches], [alternate] * 5 + [matches],
        [], RuntimeError("private data"),
    ])
    monkeypatch.setattr(search, "find_official_site_candidates", lookup)
    monkeypatch.setattr(search, "perf_counter", Mock(side_effect=[0, 1, 1, 3, 3, 7, 7, 8, 8, 35]))
    client = object()
    output = search.check(panel(5), client)
    assert lookup.call_args_list == [call(client, f"サンプル{i}") for i in range(5)]
    assert [r.get("rank") for r in output["rows"]] == [1, 5, None, None, None]
    assert output["summary"] == {
        "total": 5, "measured": 4, "unmeasured": 0, "errors": 1, "no_candidates": 1,
        "top1_hits": 1, "top5_hits": 2, "top1_rate": 0.25, "top5_rate": 0.5,
        "median_search_seconds": 1.5,
    }
    for raw in ["サンプル", "example.jp", "private", "非公開"]:
        assert raw not in str(output)


def test_explicit_opt_in_uses_mock_and_does_not_overwrite(monkeypatch, tmp_path):
    data = tmp_path / "cases.json"
    data.write_text(json.dumps(panel(1)))
    output = tmp_path / "results.json"
    monkeypatch.setattr(search, "_get_api_key", lambda: "not-real")
    monkeypatch.setattr(search.genai, "Client", Mock())
    lookup = Mock(side_effect=RuntimeError("not-real"))
    monkeypatch.setattr(search, "find_official_site_candidates", lookup)
    monkeypatch.setattr(sys, "argv", ["check_site_search.py", "--cases", str(data), "--search",
                                    "--results", str(output)])
    search.main()
    raw = output.read_text(encoding="utf-8")
    assert "not-real" not in raw
    assert json.loads(raw)["summary"]["errors"] == 1
    assert json.loads(raw)["summary"]["top5_rate"] is None
    with pytest.raises(SystemExit):
        search.main()
    lookup.assert_called_once()
