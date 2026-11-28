"""최근 소식 모으기 — ChatGPT 후보를 검사·링크 확인해 data/news.json 으로 병합한다.

    venv/bin/python -m pipeline.news --candidates research/news-2026-11-28.md
    venv/bin/python -m pipeline.news --check

입력:
    <후보 파일>                 — ChatGPT 답(마크다운·코드 펜스 안의 JSON 배열 가능)
    data/lines.json            — 노선 id 목록 (읽기만 한다)
    data/news.json             — 있으면 병합 기준 (없으면 빈 문서)

산출물 (같은 내용을 두 곳에 쓴다):
    data/news.json
    public/data/news.json

후보는 다음을 모두 통과해야 싣는다: 알려진 노선 id, http/https 주소, 제목 1~200자,
공정률 문구 없음, 제목·언론사에 꺾쇠·제어 문자 없음, 날짜가 올바르고 미래가 아니며
기준일 기준 30일 안, 그리고 링크가 응답함(HEAD → GET). 같은 주소(끝 슬래시·utm_* 무시)는
한 번만 싣는다. 노선마다 최신 5건, 60일이 지난 항목은 뺀다.
"""

from __future__ import annotations

import argparse
import datetime
import ipaddress
import json
import re
import subprocess
import sys
import unicodedata
import urllib.parse
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from pipeline.export import dumps_stable, write_text_stable
from pipeline.lines_schema import has_progress_figure

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
MAX_TITLE_LEN: Final[int] = 200
DEFAULT_MAX_AGE_DAYS: Final[int] = 30
DEFAULT_PER_LINE: Final[int] = 5
DEFAULT_KEEP_DAYS: Final[int] = 60
LINK_TIMEOUT_S: Final[float] = 10.0
# 브라우저처럼 보이는 일반 User-Agent (개인 정보 없음)
USER_AGENT: Final[str] = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko)"
)
CANDIDATE_FIELDS: Final[tuple[str, ...]] = ("line_id", "title", "url", "publisher", "published")
ITEM_FIELDS: Final[frozenset[str]] = frozenset(
    {"title", "url", "publisher", "published", "collected"}
)
# 기사 주소를 허용하는 도메인 끝부분 — 호스트가 이 값과 같거나 "." + 이 값으로 끝나야 한다
ALLOWED_HOST_SUFFIXES: Final[tuple[str, ...]] = (
    "go.kr",
    "korea.kr",
    "or.kr",
    "kr.or.kr",
    "yna.co.kr",
    "yonhapnewstv.co.kr",
    "newsis.com",
    "news1.kr",
    "kbs.co.kr",
    "imbc.com",
    "sbs.co.kr",
    "jtbc.co.kr",
    "ytn.co.kr",
    "mbn.co.kr",
    "chosun.com",
    "joongang.co.kr",
    "donga.com",
    "hani.co.kr",
    "khan.co.kr",
    "hankookilbo.com",
    "kmib.co.kr",
    "seoul.co.kr",
    "munhwa.com",
    "segye.com",
    "mk.co.kr",
    "hankyung.com",
    "sedaily.com",
    "edaily.co.kr",
    "mt.co.kr",
    "mtn.co.kr",
    "fnnews.com",
    "heraldcorp.com",
    "asiae.co.kr",
    "ajunews.com",
    "etnews.com",
    "newspim.com",
    "dnews.co.kr",
    "kyeonggi.com",
    "kyeongin.com",
    "kgnews.co.kr",
    "joongboo.com",
    "incheonilbo.com",
    "kihoilbo.co.kr",
    "mygoyang.com",
    "tf.co.kr",
    "skbroadband.com",
    "nocutnews.co.kr",
    "ohmynews.com",
    "pressian.com",
    "dailyguard.co.kr",
    "railnews.co.kr",
    "redaily.co.kr",
)
MAX_PUBLISHER_LEN: Final[int] = 40
_DEFAULT_PORTS: Final[dict[str, int]] = {"http": 80, "https": 443}
_INTERNAL_SUFFIXES: Final[tuple[str, ...]] = (".local", ".internal", ".lan")
_DAY_RE: Final[re.Pattern[str]] = re.compile(r"\d{4}-\d{2}-\d{2}")
_FENCE_RE: Final[re.Pattern[str]] = re.compile(r"```[a-zA-Z]*\s*(.*?)```", re.DOTALL)

Fetch = Callable[[str, str], int]


def _parse_day(value: object) -> datetime.date | None:
    """YYYY-MM-DD 문자열을 날짜로 바꾼다. 틀리면 None."""
    if not isinstance(value, str) or _DAY_RE.fullmatch(value) is None:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _is_http_url(value: object) -> bool:
    """공백 없는 http/https 주소이고 호스트가 있는지 본다."""
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return False
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and parts.netloc != ""


def _has_bad_chars(text: str) -> bool:
    """꺾쇠(<, >)나 제어 문자가 있는지 본다."""
    return any(c in "<>" or unicodedata.category(c) == "Cc" for c in text)


def normalize_url(url: str) -> str:
    """중복 판정용 주소 — 끝 슬래시, utm_* 쿼리, 조각(#)을 뺀다.

    Args:
        url: 원래 주소.

    Returns:
        정규화된 주소.
    """
    parts = urllib.parse.urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not k.startswith("utm_")
    ]
    path = parts.path.rstrip("/")
    return urllib.parse.urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urllib.parse.urlencode(query), "")
    )


def _extract_json_array(text: str) -> list[Any]:
    """텍스트에서 JSON 배열을 찾는다. 찾지 못하면 ValueError."""
    stripped = text.strip()
    attempts = [stripped]
    attempts += [m.strip() for m in _FENCE_RE.findall(text)]
    start, end = text.find("["), text.rfind("]")
    if start != -1 and end > start:
        attempts.append(text[start : end + 1])
    for chunk in attempts:
        try:
            value = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(value, list):
            return value
    raise ValueError("JSON 배열을 찾지 못했다")


def parse_candidates(text: str) -> list[dict[str, str]]:
    """ChatGPT 답에서 후보를 뽑는다. 틀린 항목은 버리고, 예외를 내지 않는다.

    Args:
        text: 후보 파일 전체 글.

    Returns:
        line_id·title·url·publisher·published 가 모두 문자열인 후보 목록.
    """
    try:
        raw = _extract_json_array(text)
    except ValueError:
        return []
    out: list[dict[str, str]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        if not all(isinstance(entry.get(key), str) for key in CANDIDATE_FIELDS):
            continue
        out.append({key: str(entry[key]) for key in CANDIDATE_FIELDS})
    return out


def _url_reason(url: object) -> str | None:
    """주소를 검사한다. 통과하면 None, 빠지면 사유(한국어)."""
    if not _is_http_url(url):
        return "주소 형식 오류"
    assert isinstance(url, str)
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return "주소 형식 오류"
    host = (parts.hostname or "").lower()
    if not host:
        return "주소 형식 오류"
    if port is not None and port != _DEFAULT_PORTS.get(parts.scheme):
        return "비표준 포트"
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return "IP 주소 직접 사용"
    if host == "localhost" or host.endswith(_INTERNAL_SUFFIXES) or "." not in host:
        return "내부 주소"
    if not any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES):
        return "도메인 미허용"
    return None


def _structural_reason(item: Mapping[str, Any]) -> str | None:
    """항목의 모양 규칙(주소·제목·발행처·날짜 형식). 기간 규칙은 여기 없다.

    Args:
        item: 후보 또는 저장된 항목.

    Returns:
        거절 사유(한국어) 또는 None.
    """
    title = item.get("title")
    publisher = item.get("publisher")
    if not isinstance(title, str) or not isinstance(publisher, str):
        return "형식 오류"
    reason = _url_reason(item.get("url"))
    if reason is not None:
        return reason
    if not title.strip():
        return "제목 없음"
    if len(title) > MAX_TITLE_LEN:
        return "제목이 너무 김"
    if not 1 <= len(publisher.strip()) <= MAX_PUBLISHER_LEN:
        return "발행처 길이 오류"
    if has_progress_figure(title) or has_progress_figure(publisher):
        return "공정률 문구"
    if _has_bad_chars(title) or _has_bad_chars(publisher):
        return "꺾쇠·제어 문자"
    if _parse_day(item.get("published")) is None:
        return "날짜 형식 오류"
    if "collected" in item and _parse_day(item["collected"]) is None:
        return "날짜 형식 오류"
    return None


def check_candidate(
    item: Mapping[str, Any],
    known_line_ids: Collection[str],
    today: datetime.date,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> str | None:
    """후보 하나를 검사한다. 통과하면 None, 빠지면 사유.

    Args:
        item: 후보 항목.
        known_line_ids: lines.json 의 노선 id 들.
        today: 기준일.
        max_age_days: 이보다 오래된 보도는 뺀다.

    Returns:
        거절 사유(한국어) 또는 None.
    """
    line_id = item.get("line_id")
    if not isinstance(line_id, str):
        return "형식 오류"
    if line_id not in known_line_ids:
        return "모르는 노선"
    reason = _structural_reason(item)
    if reason is not None:
        return reason
    published = _parse_day(item.get("published"))
    if published is None:
        return "날짜 형식 오류"
    if published > today:
        return "미래 날짜"
    if (today - published).days > max_age_days:
        return "기간 지남"
    return None


def _curl_fetch(url: str, method: str) -> int:
    """curl 로 요청하고 최종 HTTP 상태 코드를 돌려준다 (리다이렉트는 따라간다).

    이 맥의 파이썬 urllib 은 인증서 오류가 나서 curl 을 쓴다. 주소는 셸을 거치지 않고
    인자 하나로 넘긴다. 호출 전에 check_candidate 가 http/https 와 호스트를 확인한다.

    Args:
        url: 요청 주소.
        method: "HEAD" 또는 "GET".

    Returns:
        HTTP 상태 코드.

    Raises:
        OSError: curl 이 실패했거나(연결·시간 초과) 상태 코드를 읽지 못했을 때.
    """
    args = [
        "curl",
        "-sS",
        "-o",
        "/dev/null",
        "-L",
        "--proto",
        "=http,https",
        "--proto-redir",
        "=http,https",
        "--max-redirs",
        "5",
        "--max-time",
        str(int(LINK_TIMEOUT_S)),
        "-A",
        USER_AGENT,
        "-w",
        "%{http_code}",
    ]
    if method == "HEAD":
        args.append("-I")
    args += ["--", url]
    try:
        done = subprocess.run(
            args, capture_output=True, text=True, timeout=LINK_TIMEOUT_S + 5, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OSError(type(exc).__name__) from exc
    if done.returncode != 0:
        raise OSError(f"curl 종료 코드 {done.returncode}")
    try:
        return int(str(done.stdout).strip())
    except ValueError as exc:
        raise OSError("curl 상태 코드를 읽지 못했다") from exc


def is_alive(url: str, fetch: Fetch = _curl_fetch) -> bool:
    """링크가 응답하는지 본다. HEAD 를 먼저 하고 안 되면 GET 을 한다.

    봇을 막는 언론 사이트는 401·403 을 돌려주지만 페이지는 있으므로 살아 있다고 본다.

    Args:
        url: 확인할 주소.
        fetch: (주소, 방식) → HTTP 상태 코드. 응답이 없으면 OSError 를 낸다.

    Returns:
        2xx·3xx·401·403 이면 True.
    """
    for method in ("HEAD", "GET"):
        try:
            status = fetch(url, method)
        except (OSError, ValueError):
            continue
        if 200 <= status < 400 or status in (401, 403):
            return True
    return False


def _item_problems(items: Any, where: str, per_line: int) -> list[str]:  # noqa: ANN401
    """노선 하나의 항목 목록을 검사한다."""
    problems: list[str] = []
    if not isinstance(items, list):
        return [f"{where}: 목록이 아니다"]
    if len(items) > per_line:
        problems.append(f"{where}: {per_line}건을 넘는다 ({len(items)}건)")
    published: list[str] = []
    for i, item in enumerate(items):
        tag = f"{where}[{i}]"
        if not isinstance(item, dict) or set(item) != ITEM_FIELDS:
            problems.append(f"{tag}: 항목 키가 맞지 않는다")
            continue
        reason = _structural_reason(item)
        if reason is not None:
            problems.append(f"{tag}: {reason}")
        published.append(str(item["published"]))
    if published != sorted(published, reverse=True):
        problems.append(f"{where}: 최신순이 아니다")
    return problems


def validate_doc(
    doc: Any,  # noqa: ANN401 — 파일에서 읽은 임의의 JSON
    known_line_ids: Collection[str],
    per_line: int = DEFAULT_PER_LINE,
) -> list[str]:
    """data/news.json 모양을 검사한다. 문제 목록을 돌려준다(비었으면 통과).

    Args:
        doc: 파일에서 읽은 값.
        known_line_ids: 알려진 노선 id.
        per_line: 노선당 최대 건수.

    Returns:
        문제 설명 목록.
    """
    if not isinstance(doc, dict):
        return ["최상위가 객체가 아니다"]
    problems: list[str] = []
    if set(doc) != {"updated", "lines"}:
        problems.append(f"최상위 키가 맞지 않는다: {sorted(doc)}")
    if _parse_day(doc.get("updated")) is None:
        problems.append("updated 날짜 형식 오류")
    lines = doc.get("lines")
    if not isinstance(lines, dict):
        return [*problems, "lines 가 객체가 아니다"]
    for line_id, items in lines.items():
        if line_id not in known_line_ids:
            problems.append(f"모르는 노선 id: {line_id}")
        problems += _item_problems(items, f"lines.{line_id}", per_line)
    return problems


def merge(
    existing_doc: Mapping[str, Any],
    accepted: Sequence[Mapping[str, Any]],
    today: datetime.date,
    per_line: int = DEFAULT_PER_LINE,
    keep_days: int = DEFAULT_KEEP_DAYS,
) -> dict[str, Any]:
    """기존 문서와 새 후보를 합친다. 바뀐 것이 없으면 내용을 그대로 돌려준다.

    같은 주소(정규화 기준)는 기존 항목을 남긴다(collected 날짜 보존). 노선마다 최신순
    per_line 건, keep_days 가 지난 항목은 뺀다.

    Args:
        existing_doc: 현재 data/news.json 내용.
        accepted: 검사·링크 확인을 통과한 후보(line_id 포함).
        today: 기준일. 새 항목의 collected 와 바뀐 문서의 updated 가 된다.
        per_line: 노선당 최대 건수.
        keep_days: 이보다 오래된 보도는 뺀다.

    Returns:
        새 문서 {"updated", "lines"}.
    """
    existing_lines: dict[str, list[dict[str, Any]]] = {
        str(k): [dict(it) for it in v] for k, v in dict(existing_doc.get("lines", {})).items()
    }
    pooled: dict[str, list[dict[str, Any]]] = {k: list(v) for k, v in existing_lines.items()}
    pooled = {k: [it for it in v if _structural_reason(it) is None] for k, v in pooled.items()}
    for item in accepted:
        entry = {
            "title": str(item["title"]),
            "url": str(item["url"]),
            "publisher": str(item["publisher"]),
            "published": str(item["published"]),
            "collected": today.isoformat(),
        }
        pooled.setdefault(str(item["line_id"]), []).append(entry)

    cutoff = today - datetime.timedelta(days=keep_days)
    new_lines: dict[str, list[dict[str, Any]]] = {}
    for line_id, items in pooled.items():
        seen: set[str] = set()
        kept: list[dict[str, Any]] = []
        for it in items:  # 기존 항목이 앞에 있으므로 같은 주소면 기존 것이 남는다
            key = normalize_url(str(it["url"]))
            day = _parse_day(it.get("published"))
            if key in seen or day is None or day < cutoff:
                continue
            seen.add(key)
            kept.append(it)
        kept.sort(key=lambda it: str(it["published"]), reverse=True)
        kept = kept[:per_line]
        if kept:
            new_lines[line_id] = kept

    if new_lines == existing_lines:
        return {
            "updated": str(existing_doc.get("updated") or today.isoformat()),
            "lines": new_lines,
        }
    return {"updated": today.isoformat(), "lines": new_lines}


def _load_known_line_ids(lines_path: Path) -> set[str]:
    """lines.json 의 노선 id 목록."""
    doc = json.loads(lines_path.read_text(encoding="utf-8"))
    return {str(line["id"]) for line in doc.get("lines", [])}


def _load_news(path: Path, today: datetime.date) -> dict[str, Any]:
    """data/news.json 을 읽는다. 없으면 빈 문서."""
    if not path.exists():
        return {"updated": today.isoformat(), "lines": {}}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"news.json 최상위가 객체가 아니다: {path}")
    return loaded


def _summary(accepted: int, reasons: Counter[str]) -> str:
    """한 줄 요약."""
    detail = ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())) or "없음"
    return f"accepted {accepted} · rejected {sum(reasons.values())} ({detail})"


def run(
    candidates_path: Path,
    root: Path,
    today: datetime.date,
    fetch: Fetch = _curl_fetch,
) -> str:
    """후보 파일을 검사·병합해 두 news.json 을 쓴다.

    Args:
        candidates_path: ChatGPT 답 파일.
        root: 프로젝트 루트.
        today: 기준일.
        fetch: 링크 확인용 요청 함수(테스트에서는 가짜).

    Returns:
        한 줄 요약.
    """
    known = _load_known_line_ids(root / "data" / "lines.json")
    text = candidates_path.read_text(encoding="utf-8")
    accepted: list[dict[str, str]] = []
    reasons: Counter[str] = Counter()
    for item in parse_candidates(text):
        reason = check_candidate(item, known, today)
        if reason is None and not is_alive(item["url"], fetch):
            reason = "링크 응답 없음"
        if reason is None:
            accepted.append(item)
        else:
            reasons[reason] += 1
    existing = _load_news(root / "data" / "news.json", today)
    doc = merge(existing, accepted, today)
    body = dumps_stable(doc)
    write_text_stable(root / "data" / "news.json", body)
    write_text_stable(root / "public" / "data" / "news.json", body)
    return _summary(len(accepted), reasons)


def check(root: Path) -> list[str]:
    """두 news.json 의 모양과 동일성을 검사한다. 문제 목록(비었으면 통과)."""
    path = root / "data" / "news.json"
    public = root / "public" / "data" / "news.json"
    if not path.exists():
        return ["data/news.json 이 없다"]
    doc = json.loads(path.read_text(encoding="utf-8"))
    known = _load_known_line_ids(root / "data" / "lines.json")
    problems = validate_doc(doc, known)
    if not public.exists() or public.read_bytes() != path.read_bytes():
        problems.append("public/data/news.json 이 data/news.json 과 다르다")
    return problems


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pipeline.news", description="최근 소식 후보를 검사해 data/news.json 으로 병합한다."
    )
    parser.add_argument("--candidates", type=Path, help="ChatGPT 답 파일(마크다운 가능)")
    parser.add_argument("--today", help="기준일 YYYY-MM-DD (기본: 오늘)")
    parser.add_argument("--check", action="store_true", help="두 news.json 을 검사만 한다")
    parser.add_argument("--root", type=Path, default=ROOT, help="프로젝트 루트")
    args = parser.parse_args(argv)
    if args.candidates is None and not args.check:
        parser.error("--candidates 또는 --check 가 필요하다")
    return args


def main(argv: Sequence[str] | None = None, fetch: Fetch = _curl_fetch) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자 목록. None 이면 sys.argv.
        fetch: 링크 확인용 요청 함수(테스트에서는 가짜).

    Returns:
        종료 코드. 검사 실패·파일 오류는 1.
    """
    args = _parse_args(argv)
    root: Path = args.root
    if args.check:
        problems = check(root)
        for problem in problems:
            print(f"문제: {problem}", file=sys.stderr)
        if problems:
            return 1
        print("OK news.json — 모양·공개 사본 일치")
        return 0
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
        print(run(args.candidates, root, today, fetch=fetch))
    except (OSError, ValueError) as exc:
        print(f"실패: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
