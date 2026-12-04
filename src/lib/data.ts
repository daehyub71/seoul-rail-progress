/**
 * 빌드 때 public/data/* 를 읽는다 — 서버(빌드)에서만 쓴다. 클라이언트 컴포넌트에서 가져오지 않는다.
 * 외부 호출은 없다 (SPEC N1).
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { parseChangesDoc } from "./changes";
import { parseNewsDoc } from "./news";
import { parseLinesDoc } from "./lines";
import type {
  AppData,
  ExistingFeatureCollection,
  Meta,
  SchematicDoc,
  SectionFeatureCollection,
  StationsDoc,
} from "./types";

function readJson(name: string): unknown {
  return JSON.parse(readFileSync(path.join(process.cwd(), "public", "data", name), "utf8"));
}

/** 없거나 깨진 파일이면 null. 매일 자동으로 바뀌는 파일에만 쓴다. */
function readOptionalJson(name: string): unknown {
  try {
    return readJson(name);
  } catch {
    return null;
  }
}

/** 화면이 쓰는 데이터를 읽는다. 최근 소식(news.json)과 변경 목록(changes.json)은 검사만 하고 깨져도 빈 값으로 둔다. lines.json 은 검사하고, 어긋나면 오류로 빌드를 멈춘다. */
export function loadAppData(): AppData {
  return {
    lines: parseLinesDoc(readJson("lines.json")),
    sectionFeatures: readJson("sections.geojson") as SectionFeatureCollection,
    existing: readJson("existing.geojson") as ExistingFeatureCollection,
    stations: readJson("stations.json") as StationsDoc,
    meta: readJson("meta.json") as Meta,
    schematic: readJson("schematic.json") as SchematicDoc,
    news: parseNewsDoc(readOptionalJson("news.json")),
    changes: parseChangesDoc(readOptionalJson("changes.json")),
    buildDate: new Date().toISOString().slice(0, 10),
  };
}
