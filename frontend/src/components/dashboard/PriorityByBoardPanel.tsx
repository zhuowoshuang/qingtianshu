"use client";

import type { DashboardFourBoardsResponse, FourBoardPriorityItem } from "@/types";

const boardOrder = ["sh_main", "sz_main", "star", "chinext"] as const;

function reasonText(item: FourBoardPriorityItem) {
  return item.reasonSummary || [item.industry, item.observationLabel].filter(Boolean).join("，");
}

export default function PriorityByBoardPanel({ data }: { data: DashboardFourBoardsResponse }) {
  const boards = boardOrder.map((boardKey) => data.boards.find((item) => item.boardKey === boardKey)).filter(Boolean);

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.22)]">
      <div>
        <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">今日优先关注（按板块汇总）</h2>
        <p className="mt-1 text-sm text-slate-500">每个板块展示真实评分链路下的 Top 3，统一映射为研究观察口径。</p>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 xl:grid-cols-4">
        {boards.map((board) => (
          <article key={board!.boardKey} className="rounded-[24px] border border-slate-100 bg-slate-50/60 p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[22px] font-semibold tracking-[-0.03em]" style={{ color: board!.color }}>
                {board!.boardName}
              </h3>
              <span className="rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-500">Top 3</span>
            </div>

            <div className="mt-4 grid grid-cols-[120px_72px_1fr] gap-2 px-1 text-[11px] font-medium uppercase tracking-[0.08em] text-slate-400">
              <span>代码 / 名称</span>
              <span className="text-center">关注度</span>
              <span>观察理由</span>
            </div>

            <div className="mt-2 space-y-2">
              {data.priorityByBoard[board!.boardKey].map((item) => (
                <div key={item.symbol} className="grid grid-cols-[120px_72px_1fr] gap-2 rounded-[18px] bg-white px-3 py-2.5">
                  <div className="min-w-0">
                    <p className="font-mono text-sm font-semibold text-slate-900">{item.symbol}</p>
                    <p className="mt-1 truncate text-sm text-slate-600">{item.name}</p>
                  </div>
                  <div className="flex items-center justify-center">
                    <span
                      className="inline-flex min-w-[48px] items-center justify-center rounded-full px-2.5 py-1 text-sm font-semibold"
                      style={{ backgroundColor: `${board!.color}18`, color: board!.color }}
                    >
                      {item.score ?? "--"}
                    </span>
                  </div>
                  <div className="min-w-0">
                    <p className="line-clamp-2 text-sm leading-5 text-slate-700">{reasonText(item)}</p>
                    <p className="mt-1 text-xs text-slate-400">{item.observationLabel}</p>
                  </div>
                </div>
              ))}
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
