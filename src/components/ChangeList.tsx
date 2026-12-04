"use client";

/**
 * ChangeList — 변경 목록 (F18). 구간 상세 자리에 뜬다. 구간이 있는 항목을 누르면 그 구간의 상세로 넘어간다.
 * 자리(위치·크기)는 `.slot-detail` 이 정한다 — 여기서는 내용과 겉모양만 그린다.
 */
import { CHANGE_GROUP_BADGE, CHANGE_GROUP_TITLE, changeCounts, groupItems } from "@/lib/changes";
import type { ChangeItem } from "@/lib/types";

import type { ChangeListProps } from "./props";

const SUBHEAD = "m-0 mb-1.5 flex items-center gap-2 text-[12.5px] font-semibold text-muted";
const ITEM_CLASS = "grid gap-0.5 rounded border px-2.5 py-1.5 text-[13px]";

/** 항목 하나 — 구간이 있으면 누를 수 있는 단추, 없으면 글만. */
function ItemRow({ item, selectable, current, onSelect }: {
  item: ChangeItem;
  selectable: boolean;
  current: boolean;
  onSelect: () => void;
}) {
  const detail = item.after ?? item.note;
  const body = (
    <>
      <span className="font-semibold">{item.label}</span>
      {detail !== null && <span className="text-[12px] text-muted">{detail}</span>}
    </>
  );

  if (selectable) {
    return (
      <button
        type="button"
        aria-current={current ? "true" : undefined}
        onClick={onSelect}
        className={`${ITEM_CLASS} w-full cursor-pointer text-left text-ink hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-pale min-h-[30px] ${
          current ? "border-amber bg-hover" : "border-rule bg-transparent"
        }`}
      >
        {body}
      </button>
    );
  }

  return (
    <div className={`${ITEM_CLASS} border-rule text-ink`}>
      {body}
      {item.kind === "new" && <span className="text-[11.5px] text-muted">구간 미정</span>}
    </div>
  );
}

export default function ChangeList({ set, state, dispatch, onClose }: ChangeListProps) {
  const counts = changeCounts(set);
  const groups = groupItems(set);

  return (
    <section
      aria-label="변경 목록"
      className="flex max-h-full flex-col overflow-hidden rounded-lg border border-rule border-l-4 border-l-new bg-card text-ink"
    >
      <header className="flex items-start justify-between gap-3 border-b border-rule bg-raised px-3.5 py-2.5">
        <div className="min-w-0">
          <h2 className="m-0 text-[15px] font-bold leading-snug">{set.title}</h2>
          <p className="m-0 flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
            <span className="year font-mono">{set.date}</span>
            {set.status === "draft" && (
              <span className="chg-badge" data-kind="draft">
                고시 전
              </span>
            )}
          </p>
        </div>
        <button
          type="button"
          aria-label="변경 목록 닫기"
          onClick={onClose}
          className="min-h-[30px] flex-none cursor-pointer rounded border border-rule bg-transparent px-2.5 py-1 text-[12.5px] text-ink hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-pale"
        >
          닫기
        </button>
      </header>

      <div className="grid gap-3.5 overflow-y-auto px-3.5 pb-3.5 pt-3">
        {groups.map((group) => (
          <section key={group.key} aria-label={CHANGE_GROUP_TITLE[group.key]} className="grid gap-1.5">
            <h3 className={SUBHEAD}>
              <span className="chg-badge" data-kind={group.key}>
                {CHANGE_GROUP_BADGE[group.key]}
              </span>
              <span>{CHANGE_GROUP_TITLE[group.key]}</span>
              <span className="font-mono">{counts[group.key]}</span>
            </h3>
            {group.items.map((item, index) => {
              const selectable = item.line_id !== null && item.section_id !== null;
              return (
                <ItemRow
                  key={`${group.key}-${index}`}
                  item={item}
                  selectable={selectable}
                  current={selectable && state.selectedSectionId === item.section_id}
                  onSelect={() =>
                    dispatch({ type: "section/select", lineId: item.line_id ?? "", sectionId: item.section_id ?? "" })
                  }
                />
              );
            })}
          </section>
        ))}

        {set.sources.length > 0 && (
          <div>
            <h3 className={SUBHEAD}>출처</h3>
            <ul aria-label="출처" className="m-0 grid list-none gap-1 p-0 text-[13px]">
              {set.sources.map((source) => (
                <li key={source.url}>
                  <a href={source.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                    {source.title}
                    <span className="visually-hidden"> (새 탭)</span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="m-0 text-[11.5px] text-muted">기준일 {set.date}</p>
      </div>
    </section>
  );
}
