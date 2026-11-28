/**
 * 빌드 때 public/data/* 를 읽는다 — 서버(빌드)에서만 쓴다. 클라이언트 컴포넌트에서 가져오지 않는다.
 * 외부 호출은 없다 (SPEC N1).
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { parseLinesDoc } from "./lines";
import type {
  AppData,
  ExistingFeatureCollection,
  Meta,
  SectionFeatureCollection,
  StationsDoc,
} from "./types";

function readJson(name: string): unknown {
  return JSON.parse(readFileSync(path.join(process.cwd(), "public", "data", name), "utf8"));
}

/** 화면이 쓰는 데이터 다섯 개를 읽는다. lines.json 은 검사하고, 어긋나면 오류로 빌드를 멈춘다. */
export function loadAppData(): AppData {
  return {
    lines: parseLinesDoc(readJson("lines.json")),
    sectionFeatures: readJson("sections.geojson") as SectionFeatureCollection,
    existing: readJson("existing.geojson") as ExistingFeatureCollection,
    stations: readJson("stations.json") as StationsDoc,
    meta: readJson("meta.json") as Meta,
  };
}
