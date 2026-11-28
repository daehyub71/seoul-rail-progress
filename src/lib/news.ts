/**
 * 최근 소식(F16) 파일 검사 — `public/data/news.json`.
 * 이 파일은 매일 자동으로 모인다. 내용은 모두 믿지 않는 글이므로 주소·날짜·제목을 여기서 거른다.
 * 파일이 없거나 깨졌으면 빈 문서를 돌려준다 — 하루치 파일 때문에 빌드가 멈추면 안 된다.
 */
import type { NewsDoc, NewsItem } from "./types";

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** http 또는 https 주소인가. 읽지 못하는 문자열은 거짓이다. */
export function isHttpUrl(value: string): boolean {
  try {
    const protocol = new URL(value).protocol;
    return protocol === "http:" || protocol === "https:";
  } catch {
    return false;
  }
}

/** 항목 하나를 검사한다. 쓸 수 없으면 null. */
function parseNewsItem(raw: unknown): NewsItem | null {
  if (!isRecord(raw)) return null;
  const { title, url, published } = raw;
  if (typeof title !== "string" || title.trim() === "") return null;
  if (typeof url !== "string" || !isHttpUrl(url)) return null;
  if (typeof published !== "string" || !DATE_PATTERN.test(published)) return null;
  return {
    title,
    url,
    publisher: typeof raw.publisher === "string" ? raw.publisher : "",
    published,
    collected: typeof raw.collected === "string" ? raw.collected : "",
  };
}

/** 소식 파일을 검사해 `NewsDoc` 로 돌려준다. 어긋난 항목만 버리고, 파일 전체가 어긋나면 빈 문서다. */
export function parseNewsDoc(raw: unknown): NewsDoc {
  const empty: NewsDoc = { updated: "", lines: {} };
  if (!isRecord(raw)) return empty;
  const updated = typeof raw.updated === "string" ? raw.updated : "";
  if (!isRecord(raw.lines)) return { updated, lines: {} };
  // Object.fromEntries 는 __proto__ 같은 이름도 자기 속성으로 둔다
  const entries = Object.entries(raw.lines).map(([lineId, items]) => {
    const parsed = Array.isArray(items)
      ? items.flatMap((item) => {
          const found = parseNewsItem(item);
          return found === null ? [] : [found];
        })
      : [];
    return [lineId, parsed] as const;
  });
  return { updated, lines: Object.fromEntries(entries) };
}
