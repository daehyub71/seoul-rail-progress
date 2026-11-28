/** 실제 public/data 파일이 계약(types.ts)과 맞는지 본다. */
import { describe, expect, it } from "vitest";

import { EXISTING_LINE_COLORS, OTHER_RAIL_NAME, existingLineNameOf } from "./colors";
import { loadAppData } from "./data";
import { flattenSections, sectionIdsOfFeature } from "./lines";

const data = loadAppData();
const flat = flattenSections(data.lines.lines);

describe("public/data 계약", () => {
  it("lines.json 이 검증을 통과하고 구간이 있다", () => {
    expect(data.lines.lines.length).toBeGreaterThan(0);
    expect(flat.length).toBeGreaterThanOrEqual(data.lines.lines.length);
  });

  it("선형이 있는 구간 ↔ sections.geojson feature 가 1:1 로 맞는다", () => {
    const fromFeatures = data.sectionFeatures.features.flatMap((f) => sectionIdsOfFeature(f.properties));
    const withGeometry = flat.filter((f) => f.section.geometry_kind !== "none").map((f) => f.section.id);
    expect([...fromFeatures].sort()).toEqual([...withGeometry].sort());
    expect(new Set(fromFeatures).size).toBe(fromFeatures.length);
  });

  it("feature 의 line_id·geometry_kind 가 lines.json 과 같다", () => {
    const byId = new Map(flat.map((f) => [f.section.id, f]));
    for (const feature of data.sectionFeatures.features) {
      for (const id of sectionIdsOfFeature(feature.properties)) {
        const found = byId.get(id);
        expect(found?.lineId, id).toBe(feature.properties.line_id);
        expect(found?.section.geometry_kind, id).toBe(feature.properties.geometry_kind);
      }
      // 역 하나짜리 구간(point)만 점이고, 나머지는 선이다 (osm · osm-partial · osm-line)
      const isPoint = feature.properties.geometry_kind === "point";
      expect(feature.geometry.type).toBe(isPoint ? "Point" : "MultiLineString");
      if (feature.geometry.type === "MultiLineString") expect(feature.geometry.coordinates.length).toBeGreaterThan(0);
    }
  });

  it("기존 노선(kind=line)은 모두 색이 정해져 있다", () => {
    const names = data.existing.features.filter((f) => f.properties.kind === "line").map((f) => f.properties.name);
    expect(names.length).toBeGreaterThan(0);
    for (const name of names) {
      if (name !== OTHER_RAIL_NAME) expect(EXISTING_LINE_COLORS[name], name).toBeDefined();
    }
  });

  it("nearby_stations 의 노선 이름은 모두 기존 노선 이름으로 바뀐다", () => {
    const existingNames = new Set(data.existing.features.map((f) => f.properties.name));
    const csvNames = new Set(flat.flatMap((f) => f.section.nearby_stations.flatMap((n) => n.lines)));
    for (const name of csvNames) {
      const mapped = existingLineNameOf(name);
      expect(mapped, name).not.toBeNull();
      expect(existingNames.has(mapped as string), name).toBe(true);
    }
  });

  it("역 좌표는 수도권 범위의 숫자다", () => {
    for (const st of [...data.stations.existing, ...data.stations.new]) {
      expect(st.lat).toBeGreaterThan(36);
      expect(st.lat).toBeLessThan(39);
      expect(st.lon).toBeGreaterThan(125);
      expect(st.lon).toBeLessThan(129);
    }
  });

  it("meta 에 기준일과 OSM 출처 표기가 있다 (F9)", () => {
    expect(data.meta.as_of).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(data.meta.osm.attribution).toContain("OpenStreetMap");
    expect(data.meta.osm.copyright_url).toMatch(/^https:\/\//);
  });

  it("schematic.json 의 구간은 lines.json 구간과 id·노선이 맞고, 경로의 역은 모두 있다 (F10)", () => {
    const byId = new Map(flat.map((f) => [f.section.id, f]));
    const nodeIds = new Set(data.schematic.nodes.map((node) => node.id));
    expect(nodeIds.size).toBe(data.schematic.nodes.length);
    for (const item of data.schematic.sections) {
      expect(byId.get(item.section_id)?.lineId, item.section_id).toBe(item.line_id);
      for (const id of item.path) expect(nodeIds.has(id), `${item.section_id}: ${id}`).toBe(true);
    }
  });
});
