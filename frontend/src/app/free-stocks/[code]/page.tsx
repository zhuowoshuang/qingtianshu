"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { getFreeStockDetail, explainStock } from "@/services/freeStockApi";
import { mapSourceLabel } from "@/lib/displayMappers";
import type { StockDetailResponse, FreeStockQuote, SkillExplanation } from "@/types/freeStock";

function ChangeBadge({ value }: { value: number }) {
  const color =
    value > 0 ? "text-red-600 bg-red-50" : value < 0 ? "text-green-600 bg-green-50" : "text-slate-500 bg-slate-50";
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${color}`}>
      {value > 0 ? "+" : ""}{value.toFixed(2)}%
    </span>
  );
}

function MetricCard({ label, value, unit }: { label: string; value: string | number | null | undefined; unit?: string }) {
  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 font-medium text-slate-800">
        {value !== null && value !== undefined && value !== 0 ? `${value}${unit || ""}` : "-"}
      </p>
    </div>
  );
}

export default function FreeStockDetailPage() {
  const params = useParams();
  const router = useRouter();
  const code = params.code as string;
  const [data, setData] = useState<StockDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [explaining, setExplaining] = useState(false);
  const [aiExplanation, setAiExplanation] = useState<SkillExplanation | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    getFreeStockDetail(code)
      .then((d) => {
        setData(d);
        if (d.aiExplanation) setAiExplanation(d.aiExplanation);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "数据加载失败"))
      .finally(() => setLoading(false));
  }, [code]);

  const handleExplain = async () => {
    setExplaining(true);
    try {
      const result = await explainStock(code);
      // result.explanation 是 SkillExplanation 对象（或 null），不是 string
      if (result.explanation) {
        // 诚实展示：source 用后端返回的，不伪装成 ifind_skill
        setAiExplanation({
          type: result.explanation.type || "reason",
          content: result.explanation.content || result.explanationText || "",
          source: result.source || result.explanation.source || "local_template",
          generatedAt: result.explanation.generatedAt || "",
          cached: result.explanation.cached,
        });
      } else if (result.status === "ifind_unavailable" || result.source === "local_template") {
        // iFinD tools/call 不可用，诚实降级为基础说明，不伪装为已生成
        setAiExplanation({
          type: "reason",
          content: result.explanationText || result.message || "iFinD 解读暂不可用，当前为基础说明",
          source: "local_template",
          generatedAt: "",
        });
      }
    } catch {
      // 忽略前端展示层错误
    } finally {
      setExplaining(false);
    }
  };

  if (loading) {
    return <div className="py-20 text-center text-slate-400">正在加载 {code} 数据...</div>;
  }

  if (error || !data || !data.quote) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center">
          <p className="text-lg font-semibold text-slate-700">未找到股票数据</p>
          <p className="mt-2 text-sm text-slate-500">{error || `股票 ${code} 暂无数据`}</p>
          <button onClick={() => router.back()} className="mt-4 rounded-lg bg-slate-100 px-4 py-2 text-sm text-slate-600 hover:bg-slate-200">
            返回
          </button>
        </div>
      </div>
    );
  }

  const q: FreeStockQuote = data.quote;
  const profile = data.profile;
  const val = data.valuation;
  const fin = data.financial;

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      {/* 头部 */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">{q.name || code}</h1>
          <p className="font-mono text-sm text-slate-500">{q.code}</p>
          {(profile?.industry || q.sector) && (
            <p className="mt-1 text-xs text-slate-400">行业：{profile?.industry || q.sector}</p>
          )}
          {profile?.area && (
            <p className="text-xs text-slate-400">地区：{profile.area}</p>
          )}
          {data.concepts.length > 0 && (
            <div className="mt-1 flex flex-wrap gap-1">
              {data.concepts.map((c) => (
                <span key={c} className="rounded bg-blue-50 px-2 py-0.5 text-xs text-blue-600">{c}</span>
              ))}
            </div>
          )}
        </div>
        <div className="text-right">
          <p className="font-mono text-3xl font-bold text-slate-900">
            {q.latestPrice > 0 ? q.latestPrice.toFixed(2) : "-"}
          </p>
          <ChangeBadge value={q.changePct} />
          <p className="mt-1 text-xs text-slate-400">来源：{mapSourceLabel(q.source)} · {q.updatedAt}</p>
        </div>
      </div>

      {/* 行情概览 */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <MetricCard label="开盘" value={q.open > 0 ? q.open.toFixed(2) : null} />
        <MetricCard label="最高" value={q.high > 0 ? q.high.toFixed(2) : null} />
        <MetricCard label="最低" value={q.low > 0 ? q.low.toFixed(2) : null} />
        <MetricCard label="昨收" value={q.preClose > 0 ? q.preClose.toFixed(2) : null} />
        <MetricCard label="成交量" value={q.volume > 0 ? `${(q.volume / 10000).toFixed(0)}万` : null} />
        <MetricCard label="成交额" value={q.amount > 0 ? `${(q.amount / 100000000).toFixed(2)}亿` : null} />
        <MetricCard label="数据来源" value={mapSourceLabel(q.source)} />
        <MetricCard label="更新时间" value={q.updatedAt || "-"} />
      </div>

      {/* 估值数据 */}
      {val && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-lg font-semibold text-slate-800">估值数据</h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <MetricCard label="PE(动)" value={val.pe?.toFixed(1)} />
            <MetricCard label="PE(TTM)" value={val.pe_ttm?.toFixed(1)} />
            <MetricCard label="PB" value={val.pb?.toFixed(2)} />
            <MetricCard label="PS" value={val.ps?.toFixed(2)} />
            <MetricCard label="总市值" value={val.total_mv ? `${(val.total_mv / 10000).toFixed(0)}亿` : null} />
            <MetricCard label="流通市值" value={val.circ_mv ? `${(val.circ_mv / 10000).toFixed(0)}亿` : null} />
            <MetricCard label="换手率" value={val.turnover_rate?.toFixed(2)} unit="%" />
            <MetricCard label="量比" value={val.volume_ratio?.toFixed(2)} />
          </div>
          <p className="mt-2 text-xs text-slate-400">来源：{mapSourceLabel(val.source)} · {mapSourceLabel(val.sourceStatus)}</p>
        </div>
      )}

      {/* 财务指标 */}
      {fin && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-lg font-semibold text-slate-800">财务指标</h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <MetricCard label="ROE" value={fin.roe?.toFixed(2)} unit="%" />
            <MetricCard label="毛利率" value={fin.grossprofit_margin?.toFixed(2)} unit="%" />
            <MetricCard label="净利率" value={fin.netprofit_margin?.toFixed(2)} unit="%" />
            <MetricCard label="资产负债率" value={fin.debt_to_assets?.toFixed(2)} unit="%" />
            <MetricCard label="净利润同比" value={fin.netprofit_yoy?.toFixed(2)} unit="%" />
            <MetricCard label="营收同比" value={fin.or_yoy?.toFixed(2)} unit="%" />
            <MetricCard label="EPS" value={fin.eps?.toFixed(2)} />
            <MetricCard label="BPS" value={fin.bps?.toFixed(2)} />
          </div>
          <p className="mt-2 text-xs text-slate-400">报告期：{fin.report_period} · 来源：{mapSourceLabel(fin.source)}</p>
        </div>
      )}

      {/* K线数据表 */}
      {data.klines && data.klines.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-lg font-semibold text-slate-800">
            历史行情 ({data.klineCount} 条)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-100">
                  <th className="px-3 py-2 text-left text-xs text-slate-500">日期</th>
                  <th className="px-3 py-2 text-right text-xs text-slate-500">开盘</th>
                  <th className="px-3 py-2 text-right text-xs text-slate-500">最高</th>
                  <th className="px-3 py-2 text-right text-xs text-slate-500">最低</th>
                  <th className="px-3 py-2 text-right text-xs text-slate-500">收盘</th>
                  <th className="px-3 py-2 text-right text-xs text-slate-500">涨跌幅</th>
                </tr>
              </thead>
              <tbody>
                {data.klines.slice(-10).reverse().map((k, i) => (
                  <tr key={i} className="border-b border-slate-50 hover:bg-slate-50">
                    <td className="px-3 py-1.5 text-slate-600">{k.date}</td>
                    <td className="px-3 py-1.5 text-right font-mono text-slate-700">{k.open.toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right font-mono text-slate-700">{k.high.toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right font-mono text-slate-700">{k.low.toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right font-mono text-slate-700">{k.close.toFixed(2)}</td>
                    <td className="px-3 py-1.5 text-right">
                      <ChangeBadge value={k.changePct} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* AI 解读 */}
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-800">AI 解读</h2>
          <button
            onClick={handleExplain}
            disabled={explaining}
            className="rounded-lg bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-600 hover:bg-blue-100 disabled:opacity-50"
          >
            {explaining ? "生成中..." : aiExplanation ? "重新生成" : "生成 AI 解读"}
          </button>
        </div>
        {aiExplanation ? (
          <div>
            <p className="text-sm text-slate-700 leading-relaxed">{aiExplanation.content}</p>
            <p className="mt-2 text-xs text-slate-400">
              来源：{aiExplanation.source === "local_template"
                ? "基础说明（iFinD 解读暂不可用）"
                : aiExplanation.source === "ifind_skill" || aiExplanation.source === "ifind_generated"
                ? "iFinD AI 解读"
                : aiExplanation.source}
              {aiExplanation.generatedAt ? ` · 生成时间：${aiExplanation.generatedAt}` : ""}
              {aiExplanation.cached ? " · 缓存数据" : ""}
            </p>
          </div>
        ) : (
          <p className="text-sm text-slate-400">
            {data.aiExplanationStatus === "ifind_unavailable" || data.aiExplanationStatus === "not_generated"
              ? "iFinD 解读暂不可用，当前为基础说明"
              : "尚未生成 AI 解读，点击上方按钮生成"}
          </p>
        )}
      </div>

      <div className="text-center text-xs text-slate-400">
        数据来源：{mapSourceLabel(data.source)} · 非实时 · 仅研究辅助 · 不构成投资建议
      </div>
    </div>
  );
}
