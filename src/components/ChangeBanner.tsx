"use client";

/**
 * ChangeBanner — 변경 소식 띠 (F17). 지도 위 한 줄. 「닫기」는 이 화면에서만 띠를 숨긴다(컴포넌트 안의 상태).
 * 자리(위치·폭)는 `.slot-banner` 가 정한다 — 여기서는 내용과 겉모양만 그린다.
 */
import { useState } from "react";

import { bannerCounts } from "@/lib/changes";

import type { ChangeBannerProps } from "./props";

export default function ChangeBanner({ set, onOpen }: ChangeBannerProps) {
  const [dismissed, setDismissed] = useState(false);
  if (dismissed) return null;

  const counts = bannerCounts(set);

  return (
    <aside
      role="status"
      aria-label="변경 소식"
      className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[13px] text-ink"
    >
      <span className="year font-mono text-[12px] text-muted">{set.date}</span>
      <strong className="min-w-0 text-[13.5px]">{set.title}</strong>
      {set.status === "draft" && (
        <span className="chg-badge" data-kind="draft">
          고시 전
        </span>
      )}
      <span className="chg-badge" data-kind="new">
        NEW 새 구간 {counts.newSections}
      </span>
      {counts.changedSections > 0 && (
        <span className="chg-badge" data-kind="changed">
          바뀜 {counts.changedSections}
        </span>
      )}
      {counts.unplaced > 0 && (
        <span className="chg-badge" data-kind="candidate">
          구간 미정 {counts.unplaced}
        </span>
      )}
      <button
        type="button"
        onClick={onOpen}
        className="min-h-[30px] cursor-pointer rounded border border-amber bg-transparent px-2.5 text-[12.5px] font-semibold text-amber-pale hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-pale"
      >
        변경 보기
      </button>
      <button
        type="button"
        aria-label="변경 소식 닫기"
        onClick={() => setDismissed(true)}
        className="min-h-[30px] cursor-pointer rounded border border-rule bg-transparent px-2.5 text-[12.5px] text-ink hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-pale"
      >
        닫기
      </button>
    </aside>
  );
}
