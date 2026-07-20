"use client";

import { useEffect, useState } from "react";
import TradingViewKlineChart from "./TradingViewKlineChart";
import type { KLineBar } from "@/lib/technicalIndicators";

interface Props {
  open: boolean;
  onClose: () => void;
  data: KLineBar[];
  title?: string;
}

/**
 * K 线放大弹窗 — 轻量组件，不引入 modal 库
 * - ESC 或点击遮罩 / 关闭按钮可关闭
 * - body 滚动穿透通过 overflow hidden 临时控制
 * - 弹窗内复用 TradingViewKlineChart 完整能力（周期 / MA / BOLL / 成交量 / MACD / KDJ / markers / tooltip）
 */
export default function KlineFullscreenModal({ open, onClose, data, title }: Props) {
  // 移动端图表高度自适应：桌面默认 720，客户端检测到小屏后降为 520（避免 hydration 不匹配）
  const [chartHeight, setChartHeight] = useState(720);
  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 640) {
      setChartHeight(520);
    }
  }, []);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50"
      onClick={onClose}
    >
      <div
        className="relative rounded-xl shadow-2xl w-[96vw] max-w-[1500px] max-h-[95vh] overflow-hidden flex flex-col"
        style={{ background: "#0d0d0d" }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* 头部 */}
        <div className="flex items-center justify-between px-4 py-2 border-b border-[#2a2525] shrink-0">
          <h3 className="text-sm font-semibold text-gray-300">{title || "K 线走势（放大）"}</h3>
          <button
            onClick={onClose}
            className="px-3 py-1 rounded text-xs font-medium border border-gray-600 text-gray-400 hover:bg-gray-800 hover:text-gray-200"
            aria-label="关闭"
          >
            ✕ 关闭
          </button>
        </div>

        {/* 图表区 */}
        <div className="flex-1 min-h-0">
          <TradingViewKlineChart data={data} height={chartHeight} hideFullscreenButton />
        </div>
      </div>
    </div>
  );
}
