"""news 테스트 — ChatGPT 후보 파싱·검사·링크 확인·병합 규칙을 고정한다.

실제 네트워크를 쓰지 않는다. 링크 확인은 가짜 fetch 로 바꿔 본다.
"""

from __future__ import annotations

import datetime
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pipeline import news
from pipeline.news import (
    check_candidate,
    is_alive,
    main,
    merge,
    normalize_url,
    parse_candidates,
    validate_doc,
)

TODAY = datetime.date(2026, 11, 28)


def _item(**overrides: str) -> dict[str, str]:
    base = {
        "line_id": "gtx-a",
        "title": "GTX-A 수서~동탄 구간 공사 현황 점검",
        "url": "https://example.go.kr/press/123",
        "publisher": "국토교통부",
        "published": "2026-11-25",
    }
    base.update(overrides)
    return base


def _entry(
    url: str, published: str, collected: str = "2026-11-20", line_id: str = "gtx-a"
) -> dict[str, str]:
    return {
        "title": f"기사 {published}",
        "url": url,
        "publisher": "언론",
        "published": published,
        "collected": collected,
    }


# ---- parse_candidates ----


def test_news_parse_plain_json_array() -> None:
    text = json.dumps([_item()], ensure_ascii=False)
    assert parse_candidates(text) == [_item()]


def test_news_parse_fenced_json_inside_prose() -> None:
    text = "검색 결과입니다.\n```json\n" + json.dumps([_item()], ensure_ascii=False) + "\n```\n끝."
    assert parse_candidates(text) == [_item()]


def test_news_parse_drops_malformed_entries() -> None:
    bad_missing_url = {k: v for k, v in _item().items() if k != "url"}
    bad_type = _item(title=3)  # type: ignore[arg-type]
    text = json.dumps([_item(), bad_missing_url, bad_type, "문자열"], ensure_ascii=False)
    assert parse_candidates(text) == [_item()]


@pytest.mark.parametrize("text", ["", "그냥 글입니다", "{not json", "[1, 2", '{"a": 1}'])
def test_news_parse_never_raises_on_bad_input(text: str) -> None:
    assert parse_candidates(text) == []


# ---- check_candidate ----


def test_news_check_accepts_valid_item() -> None:
    assert check_candidate(_item(), {"gtx-a"}, TODAY) is None


def test_news_check_rejects_unknown_line() -> None:
    assert check_candidate(_item(line_id="zzz"), {"gtx-a"}, TODAY) is not None


@pytest.mark.parametrize(
    "url", ["ftp://example.go.kr/x", "not a url", "https://", "javascript:alert(1)"]
)
def test_news_check_rejects_non_http_url(url: str) -> None:
    assert check_candidate(_item(url=url), {"gtx-a"}, TODAY) is not None


def test_news_check_rejects_empty_title() -> None:
    assert check_candidate(_item(title="   "), {"gtx-a"}, TODAY) is not None


def test_news_check_rejects_title_longer_than_200() -> None:
    assert check_candidate(_item(title="가" * 201), {"gtx-a"}, TODAY) is not None
    assert check_candidate(_item(title="가" * 200), {"gtx-a"}, TODAY) is None


def test_news_check_rejects_progress_figure_in_title() -> None:
    assert check_candidate(_item(title="공정률 45% 달성"), {"gtx-a"}, TODAY) is not None


@pytest.mark.parametrize("field", ["title", "publisher"])
@pytest.mark.parametrize("bad", ["<b>x</b>", "a\x07b", "a\nb"])
def test_news_check_rejects_markup_or_control_chars(field: str, bad: str) -> None:
    assert check_candidate(_item(**{field: bad}), {"gtx-a"}, TODAY) is not None


@pytest.mark.parametrize("published", ["2026-13-01", "2026/11/25", "어제", ""])
def test_news_check_rejects_invalid_date(published: str) -> None:
    assert check_candidate(_item(published=published), {"gtx-a"}, TODAY) is not None


def test_news_check_rejects_future_date() -> None:
    assert check_candidate(_item(published="2026-11-29"), {"gtx-a"}, TODAY) is not None


def test_news_check_rejects_older_than_max_age() -> None:
    assert check_candidate(_item(published="2026-10-28"), {"gtx-a"}, TODAY) is not None
    assert check_candidate(_item(published="2026-10-29"), {"gtx-a"}, TODAY) is None


# ---- normalize_url ----


def test_news_normalize_url_drops_slash_utm_and_fragment() -> None:
    a = normalize_url("https://example.go.kr/press/123/?utm_source=x&id=5#top")
    b = normalize_url("https://example.go.kr/press/123?id=5")
    assert a == b


# ---- is_alive ----


def test_news_is_alive_head_ok_without_get() -> None:
    calls: list[str] = []

    def fake(url: str, method: str) -> int:
        calls.append(method)
        return 200

    assert is_alive("https://example.go.kr/a", fetch=fake) is True
    assert calls == ["HEAD"]


def test_news_is_alive_falls_back_to_get_after_head_refused() -> None:
    def fake(url: str, method: str) -> int:
        return 405 if method == "HEAD" else 302

    assert is_alive("https://example.go.kr/a", fetch=fake) is True


def test_news_is_alive_false_on_404_and_on_transport_error() -> None:
    def not_found(url: str, method: str) -> int:
        return 404

    def broken(url: str, method: str) -> int:
        raise OSError("연결 실패")

    assert is_alive("https://example.go.kr/a", fetch=not_found) is False
    assert is_alive("https://example.go.kr/a", fetch=broken) is False


# ---- merge ----


def test_news_merge_dedupes_by_normalized_url_keeping_existing() -> None:
    existing = {
        "updated": "2026-11-20",
        "lines": {"gtx-a": [_entry("https://example.go.kr/p/1", "2026-11-18")]},
    }
    accepted = [{**_item(url="https://example.go.kr/p/1/?utm_source=z"), "published": "2026-11-18"}]
    doc = merge(existing, accepted, TODAY)
    items = doc["lines"]["gtx-a"]
    assert len(items) == 1
    assert items[0]["collected"] == "2026-11-20"


def test_news_merge_newest_first_and_capped_per_line() -> None:
    accepted = [
        {**_item(url=f"https://example.go.kr/p/{i}"), "published": f"2026-11-{10 + i:02d}"}
        for i in range(7)
    ]
    doc = merge({"updated": "2026-11-27", "lines": {}}, accepted, TODAY, per_line=5)
    published = [it["published"] for it in doc["lines"]["gtx-a"]]
    assert len(published) == 5
    assert published == sorted(published, reverse=True)
    assert published[0] == "2026-11-16"


def test_news_merge_drops_items_older_than_keep_days() -> None:
    existing = {
        "updated": "2026-11-20",
        "lines": {
            "gtx-a": [
                _entry("https://example.go.kr/old", "2026-09-01"),
                _entry("https://example.go.kr/new", "2026-11-20"),
            ]
        },
    }
    doc = merge(existing, [], TODAY, keep_days=60)
    assert [it["url"] for it in doc["lines"]["gtx-a"]] == ["https://example.go.kr/new"]


def test_news_merge_unchanged_keeps_content_and_updated_date() -> None:
    existing = {
        "updated": "2026-11-20",
        "lines": {"gtx-a": [_entry("https://example.go.kr/p/1", "2026-11-18")]},
    }
    doc = merge(existing, [], TODAY)
    assert doc == existing


def test_news_merge_changed_sets_updated_to_today() -> None:
    existing = {"updated": "2026-11-20", "lines": {}}
    accepted = [_item()]
    doc = merge(existing, accepted, TODAY)
    assert doc["updated"] == "2026-11-28"
    assert doc["lines"]["gtx-a"][0]["collected"] == "2026-11-28"


# ---- validate_doc ----


def test_news_validate_doc_accepts_well_formed() -> None:
    doc = {"updated": "2026-11-28", "lines": {"gtx-a": [_entry("https://x.go.kr/a", "2026-11-25")]}}
    assert validate_doc(doc, {"gtx-a"}) == []


def test_news_validate_doc_reports_shape_problems() -> None:
    bad: dict[str, Any] = {
        "updated": "어제",
        "lines": {"zzz": [_entry("ftp://x", "2026-11-25")]},
        "extra": 1,
    }
    problems = validate_doc(bad, {"gtx-a"})
    assert problems
    assert any("extra" in p for p in problems)


# ---- CLI ----


def _make_root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "public" / "data").mkdir(parents=True)
    (root / "data" / "lines.json").write_text(
        json.dumps({"as_of": "2026-11-28", "lines": [{"id": "gtx-a", "name": "GTX-A"}]}),
        encoding="utf-8",
    )
    return root


def _ok_fetch(url: str, method: str) -> int:
    return 200


def test_news_cli_writes_both_files_identically(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    cand = tmp_path / "cand.md"
    cand.write_text("```json\n" + json.dumps([_item()], ensure_ascii=False) + "\n```\n")
    code = main(
        ["--candidates", str(cand), "--today", "2026-11-28", "--root", str(root)],
        fetch=_ok_fetch,
    )
    assert code == 0
    a = (root / "data" / "news.json").read_bytes()
    b = (root / "public" / "data" / "news.json").read_bytes()
    assert a == b
    assert json.loads(a)["lines"]["gtx-a"][0]["url"] == _item()["url"]


def test_news_cli_empty_candidates_creates_empty_doc(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    cand = tmp_path / "empty.md"
    cand.write_text("[]\n", encoding="utf-8")
    assert main(["--candidates", str(cand), "--today", "2026-11-28", "--root", str(root)]) == 0
    doc = json.loads((root / "data" / "news.json").read_text(encoding="utf-8"))
    assert doc == {"updated": "2026-11-28", "lines": {}}


def test_news_cli_check_fails_when_public_copy_differs(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    cand = tmp_path / "empty.md"
    cand.write_text("[]\n", encoding="utf-8")
    main(["--candidates", str(cand), "--today", "2026-11-28", "--root", str(root)])
    (root / "public" / "data" / "news.json").write_text("{}\n", encoding="utf-8")
    assert main(["--check", "--root", str(root)]) == 1


def test_news_cli_check_passes_for_consistent_files(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    cand = tmp_path / "empty.md"
    cand.write_text("[]\n", encoding="utf-8")
    main(["--candidates", str(cand), "--today", "2026-11-28", "--root", str(root)])
    assert main(["--check", "--root", str(root)]) == 0


def test_news_cli_rejects_dead_links_in_summary(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    cand = tmp_path / "cand.md"
    cand.write_text(json.dumps([_item()], ensure_ascii=False), encoding="utf-8")

    def dead(url: str, method: str) -> int:
        return 404

    assert (
        main(
            ["--candidates", str(cand), "--today", "2026-11-28", "--root", str(root)],
            fetch=dead,
        )
        == 0
    )
    doc = json.loads((root / "data" / "news.json").read_text(encoding="utf-8"))
    assert doc["lines"] == {}


def test_news_is_alive_accepts_401_and_403_as_page_exists() -> None:
    def blocked(url: str, method: str) -> int:
        return 403

    def unauthorized(url: str, method: str) -> int:
        return 401

    assert is_alive("https://news.example.com/a", fetch=blocked) is True
    assert is_alive("https://news.example.com/a", fetch=unauthorized) is True


def test_news_curl_fetch_passes_url_as_single_argv_without_shell(monkeypatch: Any) -> None:  # noqa: ANN401
    seen: dict[str, Any] = {}

    def fake_run(args: list[str], **kwargs: Any) -> Any:  # noqa: ANN401
        seen["args"] = args
        seen["kwargs"] = kwargs

        class Done:
            returncode = 0
            stdout = "200"

        return Done()

    monkeypatch.setattr(subprocess, "run", fake_run)
    url = "https://example.go.kr/press/1?a=1&b=2"
    assert news._curl_fetch(url, "HEAD") == 200
    args = seen["args"]
    assert isinstance(args, list) and args[0] == "curl"
    assert args[-2:] == ["--", url]
    assert "-I" in args
    assert seen["kwargs"].get("shell", False) is False
    assert "-A" in args and news.USER_AGENT in args


def test_news_curl_fetch_raises_oserror_on_failure(monkeypatch: Any) -> None:  # noqa: ANN401
    def fake_run(args: list[str], **kwargs: Any) -> Any:  # noqa: ANN401
        class Done:
            returncode = 6
            stdout = "000"

        return Done()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(OSError):
        news._curl_fetch("https://example.go.kr/x", "GET")


@pytest.mark.parametrize(
    "publisher",
    ["", "가" * 41, "공정률 30% 기사"],
)
def test_news_check_rejects_bad_publisher(publisher: str) -> None:
    assert check_candidate(_item(publisher=publisher), {"gtx-a"}, TODAY) is not None


@pytest.mark.parametrize(
    "url",
    [
        "https://1.2.3.4/press/1",
        "https://[2001:db8::1]/press/1",
        "https://localhost/press/1",
        "https://intranet/press/1",
        "https://printer.local/press/1",
        "https://api.internal/press/1",
        "https://gw.lan/press/1",
    ],
)
def test_news_check_rejects_internal_or_ip_hosts(url: str) -> None:
    assert check_candidate(_item(url=url), {"gtx-a"}, TODAY) is not None


def test_news_check_rejects_non_default_port_but_accepts_default_port() -> None:
    assert check_candidate(_item(url="https://www.go.kr:8443/p"), {"gtx-a"}, TODAY) is not None
    assert check_candidate(_item(url="https://www.go.kr:443/p"), {"gtx-a"}, TODAY) is None


@pytest.mark.parametrize(
    "url",
    ["https://evil.example.com/p", "https://go.kr.evil.com/p", "https://xgo.kr/p"],
)
def test_news_check_rejects_domains_outside_allow_list(url: str) -> None:
    assert check_candidate(_item(url=url), {"gtx-a"}, TODAY) == "도메인 미허용"


def test_news_check_accepts_allow_listed_subdomain_and_bare_domain() -> None:
    assert check_candidate(_item(url="https://news.edaily.co.kr/p"), {"gtx-a"}, TODAY) is None
    assert check_candidate(_item(url="https://go.kr/p"), {"gtx-a"}, TODAY) is None


def test_news_allow_list_contains_initial_domains() -> None:
    for host in ("skbroadband.com", "mygoyang.com", "dailyguard.co.kr", "edaily.co.kr", "korea.kr"):
        assert host in news.ALLOWED_HOST_SUFFIXES


def test_news_curl_fetch_restricts_protocols_and_redirects(monkeypatch: Any) -> None:  # noqa: ANN401
    seen: dict[str, Any] = {}

    def fake_run(args: list[str], **kwargs: Any) -> Any:  # noqa: ANN401
        seen["args"] = args

        class Done:
            returncode = 0
            stdout = "200"

        return Done()

    monkeypatch.setattr(subprocess, "run", fake_run)
    news._curl_fetch("https://www.go.kr/p", "GET")
    args = seen["args"]
    assert args[args.index("--proto") + 1] == "=http,https"
    assert args[args.index("--proto-redir") + 1] == "=http,https"
    assert args[args.index("--max-redirs") + 1] == "5"


def test_news_merge_drops_existing_items_failing_structural_rules() -> None:
    existing = {
        "updated": "2026-11-20",
        "lines": {
            "gtx-a": [
                _entry("https://192.168.0.5/p/1", "2026-11-25"),
                _entry("https://evil.example.com/p/2", "2026-11-24"),
                _entry("https://www.go.kr/p/3", "2026-11-23"),
            ]
        },
    }
    doc = merge(existing, [], TODAY)
    assert [it["url"] for it in doc["lines"]["gtx-a"]] == ["https://www.go.kr/p/3"]


def test_news_validate_doc_flags_disallowed_stored_domain() -> None:
    doc = {
        "updated": "2026-11-28",
        "lines": {"gtx-a": [_entry("https://evil.example.com/a", "2026-11-25")]},
    }
    assert any("도메인 미허용" in p for p in validate_doc(doc, {"gtx-a"}))
