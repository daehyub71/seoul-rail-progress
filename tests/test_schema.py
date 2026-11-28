"""schema 타입과 픽스처가 계약대로 읽히는지 확인한다."""

from __future__ import annotations

from pipeline.schema import SectionRef, Station, Way


def test_schema_fixture_ways_load(ways: list[Way], new_line_ways: list[Way]) -> None:
    assert [w.id for w in ways] == [101, 102, 103, 104, 105, 106]
    assert [w.id for w in new_line_ways] == [101, 102, 103, 104]
    assert all(len(w.points) >= 2 for w in ways)


def test_schema_fixture_stations_load(
    new_stations: list[Station], existing_stations: list[Station]
) -> None:
    assert len(new_stations) == 4
    assert len(existing_stations) == 4
    assert new_stations[0].at == (37.0, 131.0)


def test_schema_section_ref_is_hashable() -> None:
    assert len({SectionRef("line-a", "line-a-1"), SectionRef("line-a", "line-a-1")}) == 1
