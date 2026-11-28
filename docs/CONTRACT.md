# CONTRACT — 파이프라인 공유 계약

| 항목 | 내용 |
|------|------|
| 버전 | v0.2 |
| 작성일 | 2026-11-28 |
| 기준 | SPEC v1.5 · PLAN v0.3 · TASKS T1-1 · T2-4 |

`pipeline/` 모듈이 서로 주고받는 타입과 함수 시그니처다. `geometry`, `transfers`·`approx`를 서로 다른 작업자가 동시에 구현하므로 **이 문서와 `pipeline/schema.py`가 기준**이다. 계약을 바꿔야 하면 구현을 먼저 바꾸지 말고 이 문서와 `schema.py`를 함께 고친다.

## 1. 공통 규칙

| 규칙 | 내용 |
|------|------|
| 좌표 순서 | 항상 `(위도, 경도)`, 십진 도(WGS84). GeoJSON의 `[경도, 위도]`로 바꾸는 일은 `export`만 한다 |
| 거리 단위 | 미터(`float`). 인자 이름이 `_m`으로 끝난다 |
| 순수 함수 | `geometry`·`transfers`·`approx`는 입출력·네트워크·시계·난수를 쓰지 않는다. 입력을 고치지 않고 새 리스트를 돌려준다 |
| 결정적 출력 | 같은 입력이면 순서까지 같은 출력. `set`·`dict` 순회 순서에 기대지 않는다 (산출물 바이트 재현, PLAN M1) |
| 좌표 값 | 함수 안에서 반올림하지 않는다. 반올림은 `export`가 한다 |
| 의존성 | 표준 라이브러리만. 모듈 의존 방향은 `schema` ← `geometry` ← `transfers`·`approx` ← `overpass`·`export` ← `main` |
| 오류 | 잘못된 입력은 `ValueError`. 조용히 빈 값을 돌려주지 않는다(아래 표에 적힌 경우는 예외) |
| 형식 | 타입 힌트 필수(mypy strict), 공개 함수에 한국어 Google style docstring, 주석은 한국어 |

## 2. 타입 (`pipeline/schema.py`)

| 이름 | 종류 | 내용 |
|------|------|------|
| `LatLon` | 별칭 | `tuple[float, float]` — (위도, 경도) |
| `Line` | 별칭 | `list[LatLon]` — 끊기지 않은 선 하나, 점 2개 이상 |
| `MultiLine` | 별칭 | `list[Line]` — 한 구간·한 노선의 선형. 리스트 순서가 경로 순서 |
| `GeometryKind` | 별칭 | `Literal["osm", "osm-partial", "osm-line", "approx", "point", "none"]` — `lines.json`의 `geometry_kind`와 같은 값(SPEC §5). `osm`: 구간 선형 있음 · `osm-line`: 노선 전체 선형만 있고 구간으로 자르지 못함 · `approx`: 개략 · `none`: 선형 없음. `SectionGeometry`는 `osm`·`approx`에만 쓴다 |
| `MatchedBy` | 별칭 | `Literal["name", "distance"]` |
| `EARTH_RADIUS_M` | 상수 | `6_371_000.0` |
| `DEFAULT_JOIN_TOL_M` | 상수 | `1.0` |
| `Way` | dataclass(frozen) | `id: int`, `tags: dict[str, str]`, `points: list[LatLon]` |
| `Station` | dataclass(frozen) | `name: str`, `lat: float`, `lon: float`, `lines: tuple[str, ...] = ()`, 속성 `at -> LatLon` |
| `SectionRef` | dataclass(frozen) | `line_id: str`, `section_id: str` — `lines.json`의 노선 id·구간 id. 구간 id는 파일 전체에서 유일 |
| `SectionGeometry` | dataclass(frozen) | `ref: SectionRef`, `lines: MultiLine`, `geometry_kind: GeometryKind` |
| `Transfer` | dataclass(frozen) | `new_station: str`, `existing_station: str`, `lines: tuple[str, ...]`, `distance_m: float`, `matched_by: MatchedBy`, `at: LatLon` |
| `OverpassPoint` | TypedDict | `lat`, `lon` |
| `OverpassElement` | TypedDict | `type`, `id`, 선택: `tags`, `lat`, `lon`, `geometry` |

기존 역 CSV(`../basic_data2/station_coords_canonical.csv`)는 역·노선마다 한 줄이라 같은 이름의 `Station`이 여러 개 들어온다. 묶는 일은 `match_transfers`가 한다(§4).

## 3. `pipeline/geometry.py`

```python
def dist_m(a: LatLon, b: LatLon) -> float: ...
def point_segment_dist_m(p: LatLon, a: LatLon, b: LatLon) -> float: ...
def simplify(points: Sequence[LatLon], tol_m: float) -> list[LatLon]: ...
def join_ways(ways: Sequence[Way], tol_m: float = DEFAULT_JOIN_TOL_M) -> list[list[LatLon]]: ...
def one_direction(lines: Sequence[Sequence[LatLon]], tol_m: float) -> list[list[LatLon]]: ...
def split_at(
    points_lines: Sequence[Sequence[LatLon]], cut_points: Sequence[LatLon], tol_m: float
) -> list[list[list[LatLon]]]: ...
def length_m(lines: Sequence[Sequence[LatLon]]) -> float: ...
```

| 함수 | 돌려주는 값 | 동작 규칙 |
|------|-------------|-----------|
| `dist_m(a, b)` | 두 점 사이 거리(m) | 등장방형 근사: `x = radians(b.lon − a.lon) · cos(radians((a.lat + b.lat) / 2))`, `y = radians(b.lat − a.lat)`, 결과 `EARTH_RADIUS_M · hypot(x, y)`. 같은 점이면 `0.0`. 대칭 |
| `point_segment_dist_m(p, a, b)` | 점 `p`에서 선분 `a–b`까지 가장 짧은 거리(m) | `p`를 원점으로 한 평면 투영(`x = radians(lon − p.lon) · cos(radians(p.lat)) · R`, `y = radians(lat − p.lat) · R`)에서 계산. 수선의 발이 선분 밖이면 가까운 끝점까지 거리. `a == b`이면 `a`까지 거리 |
| `simplify(points, tol_m)` | 단순화한 점 목록 | Douglas–Peucker, 거리는 `point_segment_dist_m`. 첫 점과 끝 점은 늘 남긴다. 남는 점은 입력 순서 그대로. 점이 3개 미만이거나 `tol_m <= 0`이면 입력의 사본. 재귀 대신 스택(긴 way에서 재귀 한도) |
| `join_ways(ways, tol_m)` | 이어 붙인 선 목록 | 아래 §3.1 |
| `one_direction(lines, tol_m)` | 한 방향의 대표선 목록 | 아래 §3.3 |
| `split_at(points_lines, cut_points, tol_m)` | 조각 목록 — 조각마다 `MultiLine` | 아래 §3.2 |
| `length_m(lines)` | 선 길이의 합(m) | 선마다 이웃한 점 사이 `dist_m`의 합. 선과 선 사이의 틈은 더하지 않는다. 빈 입력·점 1개짜리 선은 `0.0` |

### 3.1 `join_ways` — way 잇기

끝점이 `tol_m` 안에서 만나는 way를 이어 긴 선으로 만든다.

1. 점이 2개 미만인 way는 버린다. 나머지를 `id` 오름차순으로 본다.
2. 아직 쓰지 않은 way 중 `id`가 가장 작은 것을 씨앗으로 삼는다. 씨앗의 점 순서는 뒤집지 않는다.
3. 선의 **끝쪽**에서, 아직 쓰지 않은 way 가운데 어느 한 끝점이 선의 끝점과 `dist_m <= tol_m`인 것을 찾는다. 후보가 여럿이면 거리가 가장 짧은 것, 거리가 같으면 `id`가 작은 것. 필요하면 그 way를 뒤집어 붙인다. 후보가 없을 때까지 되풀이한다.
4. 같은 방법으로 선의 **앞쪽**을 늘린다.
5. 붙일 때 이음 점이 겹치면(좌표가 정확히 같으면) 하나만 남긴다. 정확히 같지 않고 `tol_m` 안이면 두 점 모두 남긴다.
6. 쓰지 않은 way가 남아 있으면 2로 돌아간다.

- 결과 순서는 씨앗 `id` 오름차순.
- 세 갈래로 갈라지는 곳에서는 3의 규칙으로 하나만 이어지고 나머지는 따로 선이 된다.
- 태그는 보지 않는다. 노선·구간별로 way를 고르는 일은 호출하는 쪽(`main`)이 한다.
- 빈 입력이면 `[]`.

픽스처 기준: 가상선 way 101~104를 넣으면 선 2개 — `101 + 102(뒤집음) + 103`(102 끝과 103 시작의 틈 0.44 m)과 `104`(틈 888 m).

### 3.2 `split_at` — 구간 경계에서 자르기

`points_lines`를 주어진 순서대로 이어진 하나의 경로로 본다(선 `i`가 선 `i+1`보다 앞). 순서를 맞추는 일은 호출하는 쪽이 한다.

1. 자를 점마다 경로에서 가장 가까운 점(선분 위 수선의 발)을 찾는다. 거리가 같으면 경로에서 앞선 것.
2. 가장 가까운 거리가 `tol_m`보다 크면 `ValueError` — 경계 역이 선형에서 벗어났다는 뜻이므로 조용히 넘기지 않는다. 메시지에 자를 점의 좌표와 거리를 넣는다.
3. 자르는 자리를 경로 순서(선 번호 → 선분 번호 → 선분 안 위치)로 정렬한다. `cut_points`의 입력 순서는 결과에 영향을 주지 않는다.
4. 자르는 자리의 좌표(수선의 발)를 앞 조각의 끝 점과 뒤 조각의 첫 점으로 넣는다. 원래 꼭짓점과 정확히 같으면 겹쳐 넣지 않는다.
5. 결과는 늘 **자를 점 수 + 1개** 조각이고 경로 순서다. 자른 뒤 점이 2개 미만인 선은 버린다. 그래서 경로의 맨 앞·맨 끝에서 자르거나 같은 자리를 두 번 자르면 그 조각은 빈 리스트 `[]`다.
6. 한 조각 안에 원래 선 사이의 틈이 있으면 그 조각의 선이 여러 개다.

- `cut_points`가 비어 있으면 `[경로 전체의 사본]`(조각 1개).
- `points_lines`가 비어 있거나 쓸 수 있는 선분이 없는데 `cut_points`가 있으면 `ValueError`.
- 조각 길이의 합은 원래 길이와 같다(`length_m`, 부동소수 오차 안).

구간과 조각의 대응: 한 노선의 구간이 경로 순서로 `s0, s1, …, sN`이고 경계가 `N`개이면 `split_at`의 결과 `i`번이 `si`의 선형이다.

### 3.3 `one_direction` — 복선에서 한 방향 고르기 (T2-4)

OSM 묶음은 대부분 상·하행 두 선이다. `join_ways` 결과에서는 두 선이 따로 나오거나, 한쪽 끝에서 만나 **왕복 한 선**으로 이어져 있다(예: 옥정포천선 33.8 km = 16.9 km × 2). 그대로 그리면 선이 겹치고 길이가 두 배가 되며, `split_at`은 한 경로를 전제로 하므로 자르기 전에 이 함수를 거친다.

1. 점이 2개 미만인 선은 버린다.
2. **왕복선 펴기** — 선의 시작과 끝이 `tol_m` 안이고 점이 3개 이상이면: 첫 점에서 가장 먼 꼭짓점 `p`, `p`에서 가장 먼 꼭짓점 `q`를 양 끝점으로 본다(거리가 같으면 앞선 번호). 번호 순으로 `p`·`q` 사이의 점들을 남길 쪽으로 하고, 나머지(끝을 지나 처음으로 돌아오는 쪽)의 **모든 꼭짓점이 남길 쪽에서 `tol_m` 안**이면 남길 쪽만 돌려준다. 아니면(넓게 도는 순환선) 그대로 둔다. 양 끝에서 모두 만나 고리가 된 선도 같은 규칙으로 펴진다.
3. **나란한 선 버리기** — 길이가 긴 선부터(같으면 입력에서 앞선 것부터) 보면서, 모든 꼭짓점이 이미 남긴 선들에서 `tol_m` 안인 선은 버린다. 반대 방향 선, 끊겨 있는 반대 방향 선의 토막이 여기서 빠진다. 갈라져 나가는 지선은 끝이 본선에서 멀어 남는다.
4. 결과는 남긴 선을 입력 순서로. 좌표는 고치지 않는다 — 두 선의 가운데를 새로 만들지 않고 실제 한쪽 선로를 그대로 쓴다.

- 거리는 꼭짓점에서 선분까지(`point_segment_dist_m`). 꼭짓점만 보므로 `tol_m`은 선로 간격보다 넉넉히 잡는다. `build_lines`는 200 m(실측: 두 선 간격의 최댓값이 대부분 60 m 아래, GTX-B 93 m, OSM 경강선 월곶~판교 170 m).
- `tol_m`이 음수이면 `ValueError`. 빈 입력이면 `[]`.
- 한계: 상·하행이 `tol_m`보다 넓게 벌어진 곳이 있으면 두 선이 모두 남는다(화성고속연결선 246 m). 본선에 `tol_m` 안으로 붙어 가는 짧은 선은 지선이어도 빠진다.

## 4. `pipeline/transfers.py`

```python
def normalize_station_name(name: str) -> str: ...
def match_transfers(
    new_stations: Sequence[Station], existing_stations: Sequence[Station], max_m: float
) -> list[Transfer]: ...
def stations_near_line(
    lines: Sequence[Sequence[LatLon]], stations: Sequence[Station], max_m: float
) -> list[Station]: ...
```

| 함수 | 돌려주는 값 | 동작 규칙 |
|------|-------------|-----------|
| `normalize_station_name(name)` | 대조용 이름 | 아래 순서로: ① 유니코드 NFC ② 괄호와 그 안의 글자를 지움 — 반각 `()`와 전각 `（）` ③ 모든 공백을 지움 ④ 영문은 소문자로 ⑤ 끝의 `역` 한 글자를 지움(지우면 빈 문자열이 되는 경우는 그대로 둠). 두 번 적용해도 결과가 같다. 예: `"다솔역(가상대입구)"` → `"다솔"`, `" 나루 역 "` → `"나루"`, `"역"` → `"역"` |
| `match_transfers(new_stations, existing_stations, max_m)` | 환승 목록 | 아래 §4.1 |
| `stations_near_line(lines, stations, max_m)` | 선형 가까이에 있는 역 | 역에서 선형의 모든 선분까지 `point_segment_dist_m`의 최솟값이 `max_m` 이하인 역. 입력 `Station` 객체를 그대로 돌려준다(묶지 않고 중복도 그대로). 순서는 가장 가까운 자리의 경로 순서(선 번호 → 선분 번호 → 선분 안 위치), 같으면 입력 순서. 점이 2개 미만인 선은 무시. 선형이 비어 있으면 `[]` |

### 4.1 `match_transfers` — 신규 역 ↔ 기존 역

신규 역마다:

1. `dist_m(신규.at, 기존.at) <= max_m`인 기존 역 줄을 모은다. 거리 밖의 역은 이름이 같아도 대상이 아니다(다른 곳의 같은 이름).
2. 모은 줄을 `normalize_station_name(기존.name)`으로 묶는다. 묶음마다 `Transfer` 하나:
   - `new_station`: 신규 역의 원래 이름
   - `existing_station`: 정규화한 기존 역 이름
   - `lines`: 묶음에 든 기존 노선 이름의 합집합에서 **신규 역 자신의 `lines`를 뺀 것**, 오름차순. 빼고 나서 비면 그 묶음은 환승이 아니다(연장 구간의 끝이 자기 노선의 기존 역과 만나는 경우)
   - `distance_m`·`at`: 묶음에서 가장 가까운 줄의 거리와 좌표(거리가 같으면 입력에서 앞선 줄)
   - `matched_by`: 정규화한 이름이 신규 역과 같으면 `"name"`, 다르면 `"distance"`
3. 결과 순서: 신규 역의 입력 순서 → `"name"`이 `"distance"`보다 앞 → `distance_m` 오름차순 → `existing_station` 오름차순.

`"distance"` 대조는 이름이 달라 사람이 봐야 하는 후보다. 싣느냐는 호출하는 쪽이 정한다.

픽스처 기준(`max_m = 100`): 신규 `다솔` → `Transfer(existing_station="다솔", lines=("기존1호선", "기존2호선"), distance_m≈34.52, matched_by="name", at=(37.0003, 131.0201))`, 신규 `마루` → `새터`(`"distance"`, 약 23.95 m), `가람`·`나루역`은 없음(`나루`는 17.8 km 밖).

## 5. `pipeline/approx.py`

```python
def approx_line(waypoints: Sequence[LatLon]) -> list[LatLon]: ...
```

| 함수 | 돌려주는 값 | 동작 규칙 |
|------|-------------|-----------|
| `approx_line(waypoints)` | 경유 좌표를 순서대로 이은 선 | OSM에 없는 구간의 개략 선형(SPEC F8). 경유 좌표를 준 순서 그대로 직선으로 잇는다 — 곡선으로 다듬거나 점을 더 넣지 않는다(개략임을 숨기지 않는다). 이웃한 같은 좌표는 하나로 줄인다. 줄인 뒤 점이 2개 미만이면 `ValueError`. 이 선으로 만든 구간의 `geometry_kind`는 `"approx"` |

## 6. 통합 단계 모듈 (시그니처 제안 — T1-6에서 확정)

```python
# pipeline/overpass.py
def build_query(bbox: tuple[float, float, float, float], railway_values: Sequence[str]) -> str: ...
def fetch(query: str, *, endpoint: str, retries: int = 3, timeout_s: float = 180.0) -> dict[str, Any]: ...
def parse_ways(elements: Sequence[OverpassElement]) -> list[Way]: ...
def parse_stations(elements: Sequence[OverpassElement]) -> list[Station]: ...

# pipeline/export.py
def to_feature_collection(sections: Sequence[SectionGeometry], *, precision: int = 5) -> dict[str, Any]: ...
def dumps_stable(obj: Any) -> str: ...
def write_text_stable(path: Path, text: str) -> None: ...

# pipeline/main.py
def main(argv: Sequence[str] | None = None) -> int: ...
```

| 모듈 | 제안 |
|------|------|
| `overpass` | `bbox`는 `(남, 서, 북, 동)`. `fetch`만 네트워크를 쓰고(`urllib`), 테스트는 응답 stub. `parse_ways`는 `type == "way"`이고 `geometry`가 있는 것만, `id` 오름차순. 원본 응답은 `data/raw/`(커밋 안 함) |
| `export` | 좌표를 `[경도, 위도]`로 바꾸고 `precision` 자리로 반올림. feature 속성: `line_id`, `section_id`, `geometry_kind`. feature는 `section_id` 오름차순. `dumps_stable`은 `ensure_ascii=False`, 키 정렬, 구분자 고정, 끝에 줄바꿈 하나 — 두 번 돌려 바이트가 같아야 한다 |
| `main` | 받기 → way 고르기(노선·구간) → `join_ways` → `split_at` 또는 `approx_line` → `simplify` → `match_transfers` → 내보내기. 산출물: `public/data/existing.geojson`·`new_lines.geojson`·`stations.json`·`meta.json`(PLAN §1) |

단순화는 자른 **뒤에** 한다 — 먼저 단순화하면 경계 역이 선형에서 멀어져 `split_at`의 `tol_m`을 넘길 수 있다.

## 6.1 `pipeline/build_lines.py` — 구간 병합과 구간 선형 (T2-4)

```python
def load_rows(research_dir: Path) -> list[dict[str, Any]]: ...
def build(inputs: BuildInputs, config: BuildConfig = DEFAULT_CONFIG) -> BuildResult: ...
def main(argv: Sequence[str] | None = None) -> int: ...   # python -m pipeline.build_lines --as-of YYYY-MM-DD
```

`data/lines.json`은 손으로 고치지 않는다. 값을 바꾸려면 `research/verify-part-*.json`(대조 행)이나 이 모듈의 표(`SLUGS`·`OSM_LINKS`·`SPLIT_PLANS`)를 고치고 다시 만든다. 입력은 저장소 파일과 `../basic_data2/station_coords_canonical.csv`(읽기만)이고 네트워크·시계를 쓰지 않는다. `lines_schema` 검증을 통과한 뒤에만 파일을 쓴다.

| 항목 | 규칙 |
|------|------|
| 구간 id | `<노선 슬러그>-<노선 안에서 대조 행이 나온 순번>`. `verified=false`인 행도 번호를 차지한다 — 나중에 확인돼도 다른 구간의 id가 밀리지 않는다. 미확인 행은 `research/unverified-<기준일>.md`로만 간다 |
| 영상 | `research/youtube-<기준일>.json`(`{"<노선 id>": [{title, channel, url, published}]}`)이 있으면 노선의 `videos`로, 없으면 빈 배열. 모르는 노선 id는 오류 |
| OSM 대응 | `OSM_LINKS`: 대조 행 번호 → OSM 묶음 이름(+ OSM 태그 construction·proposed). 줄마다 근거 종류가 있고 실행 때 확인한다 — `name`(노선 이름 = OSM 이름), `text`(대조 행의 글에 그 문구가 있음), `ends`(시·종점 역이 모두 선에서 600 m 안), `tag`(OSM 원본 태그 — 주석으로만). 표에 적힌 노선 이름이 행과 다르면 오류(행 번호가 밀린 경우) |
| 한 방향 | 묶음의 선을 `one_direction(…, 200)`으로 줄인다 |
| 구간 하나 ↔ 묶음 하나 | 선 전체가 구간 선형 — `osm` |
| 구간 여럿 ↔ 묶음 하나 | `SPLIT_PLANS`의 경계 역 좌표(이름으로 `stations.json`·운영 역 CSV에서 찾아 선에 가장 가까운 것)에서 `split_at(…, 300)` — `osm`. 경계 역을 못 찾거나 300 m 넘게 떨어져 있거나 한 방향 선이 여러 개면 자르지 않는다 — 그 구간들은 `osm-line`(노선 선형 공유) |
| 덮는지 확인 | 구간의 시점·종점 가운데 `…역`으로 적힌 이름의 좌표가 구간 선형에서 1,500 m 넘게 떨어져 있으면 그 OSM 선은 구간을 덮지 않는다 — `none`. `…역`이 아닌 지명은 좌표로 찾지 않고(같은 이름의 다른 역을 집을 수 있다) "확인 못 함"으로 보고만 한다 |
| `nearby_stations` | `osm` 구간의 선형에서 150 m 안의 운영 역(`stations_near_line`, 운영 역 CSV)을 이름으로 묶어 `[{station, lines}]`, 경로 순서. **선형 가까이에 있는 기존 역 후보이지 확정된 환승역이 아니다** — 지나가기만 하는 역도 들어간다. SPEC §5의 `transfers`(확정 환승)와 다른 필드다. `osm-line`·`none`은 빈 배열 |

### `public/data/sections.geojson`

| 항목 | 내용 |
|------|------|
| `osm` 구간 | feature 하나, `properties`: `{line_id, section_id, geometry_kind: "osm"}` |
| `osm-line` 구간들 | 노선 선형을 feature 하나로, `properties`: `{line_id, section_id: null, section_ids: [공유 구간 id…], geometry_kind: "osm-line"}` |
| `osm-partial` 구간 | feature 하나, `properties`: `{line_id, section_id, geometry_kind: "osm-partial"}` — 덮은 토막만 |
| `point` 구간 | `Point` feature 하나, `properties`: `{line_id, section_id, geometry_kind: "point"}`, 좌표 `[경도, 위도]` 한 점 |
| `none` 구간 | feature 없음 |
| 형식 | `MultiLineString`, 좌표 `[경도, 위도]` 소수 5자리, feature는 `section_id`(공유는 `section_ids[0]`) 오름차순, `dumps_stable`(키 정렬) — 바이트 재현 |
| 검사 | `lines_schema.validate_section_features(doc, geojson)` — 구간 id ↔ feature 대응, `geometry_kind`·`line_id` 일치, 빈 좌표 없음. 명령줄: `python -m pipeline.lines_schema data/lines.json --osm public/data/new_osm.geojson --sections public/data/sections.geojson` |

**`osm-partial`·`point` 두 종류 (2026-11-28 추가).** `osm-partial`은 대응 OSM 선이 구간의 일부만 덮는 경우다(`OsmLink(partial=True)`). 시·종점 가운데 선에서 1,500 m 넘게 떨어진 끝이 있으면 구간 전체를 그리지 않고, 대응 묶음의 선(또는 `SPLIT_PLANS`로 자른 토막)을 그대로 쓴다 — `osm_name`·`nearby_stations`는 `osm`과 같다. `point`는 시점과 종점이 같은 `…역` 하나인 구간(역 하나짜리)으로, 대응 없이 역 좌표 한 점을 쓴다. 좌표는 신규 역(`stations.json` new) → 기존 역(`stations.json` existing) → 운영 역 CSV 순으로 찾고, 같은 이름이 150 m 밖에 여럿이면 어느 것인지 가릴 수 없어 `none`이다. `point`에는 `osm_name`·`nearby_stations`를 적지 않는다. 점 2개로만 이은 직선이 5 km를 넘으면 실제 선형이 아니므로 버리고, 남는 선이 없으면 `none`이다. `osm-partial`은 `MultiLineString`, `point`는 `Point`로 검사한다(`validate_section_features`).

`public/data/lines.json`은 `data/lines.json`과 바이트가 같은 사본이다(웹이 읽는다).

## 7. 테스트 픽스처 (`tests/fixtures/`, `tests/conftest.py`)

손으로 만든 가상 데이터다. 좌표는 동해 위(위도 37, 경도 131)이고 이름은 실제 지명이 아니다.

| 픽스처 | 내용 |
|--------|------|
| `ways` | way 6개. 가상선 101(서→동, 점 3개)·102(동→서로 적힘)·103(시작이 102 끝에서 0.44 m 떨어짐, 가운데 점이 북쪽으로 굽음)·104(103 끝에서 888 m 떨어짐), 가상지선 105(101·102가 만나는 점에서 북쪽으로), 기존1호선 106(경도 131.02에서 남북으로 가로지름) |
| `new_line_ways` | 가상선 way 4개 |
| `new_stations` | 가람(131.00)·나루역(131.01)·다솔(131.02)·마루(131.03), 모두 위도 37.0 |
| `existing_stations` | 다솔(기존1호선)·다솔역(가상대입구)(기존2호선)·새터(기존2호선)·나루(기존3호선, 먼 곳) |
| `overpass_raw` | `ways.json`을 Overpass 응답 모양 그대로 |
| `fixtures_dir` | 픽스처 디렉토리 경로 |

참고 거리(위 `dist_m` 공식): 위도 37에서 경도 0.01도 = 888.04 m, 위도 0.01도 = 1111.95 m.

픽스처 파일은 여러 테스트가 함께 쓰므로 고치지 않는다. 다른 모양이 필요하면 테스트 파일 안에서 값을 직접 만든다.

## 8. 작업 나누기

| 파일 | 맡는 쪽 |
|------|---------|
| `pipeline/geometry.py`, `tests/test_geometry.py` | geometry 작업 (T1-2·T1-3) |
| `pipeline/transfers.py`, `pipeline/approx.py`, `tests/test_transfers.py`, `tests/test_approx.py` | transfers·approx 작업 (T1-4·T1-5) |
| `pipeline/overpass.py`, `pipeline/export.py`, `pipeline/main.py`와 그 테스트 | 통합 단계 (T1-6) |
| `pipeline/build_lines.py`, `tests/test_build_lines.py` | 구간 병합 (T2-4) |
| `pipeline/schema.py`, `tests/conftest.py`, `tests/fixtures/`, `pyproject.toml`, 이 문서 | 공유 — 혼자 고치지 않는다 |

`transfers`는 `geometry`의 `dist_m`·`point_segment_dist_m`을 가져다 쓴다. 두 작업이 동시에 돌 때 `geometry.py`가 아직 없으면 `transfers` 쪽은 위 §3의 공식 그대로 동작한다고 보고 테스트를 쓴다(거리 기대값은 이 문서와 `conftest.py`의 참고 거리).

검증 명령(프로젝트 루트에서):

```bash
venv/bin/ruff check .
venv/bin/mypy
venv/bin/pytest
```
