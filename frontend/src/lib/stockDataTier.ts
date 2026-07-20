export type DataTier = "real" | "partial" | "insufficient" | "demo";

type DetailState = {
  scoreStatus?: string | null;
  scoreConfidence?: string | null;
  score?: number | null;
  quote?: unknown;
  klines?: unknown[];
  aggregateLineage?: {
    usable?: boolean;
    componentStatuses?: Record<string, string>;
  } | null;
};

type FormalScoreState = {
  unavailable?: boolean;
  calculation_mode?: string | null;
  completeness_score?: number | null;
} | null;

export function deriveStockDataTier(data: DetailState | null, formalScore: FormalScoreState): DataTier {
  if (formalScore) {
    if (formalScore.unavailable) return "insufficient";
    if (formalScore.calculation_mode === "demo") return "demo";
    if (formalScore.calculation_mode === "full_fundamental") {
      return (formalScore.completeness_score ?? 0) >= 0.8 ? "real" : "partial";
    }
    if (["partial_fundamental", "price_driven"].includes(formalScore.calculation_mode || "")) {
      return "partial";
    }
    if (["insufficient", "unknown"].includes(formalScore.calculation_mode || "")) {
      return "insufficient";
    }
  }

  if (!data) return "insufficient";
  if (data.scoreStatus === "unavailable_due_to_mixed_source") return "demo";
  if (data.scoreConfidence === "low" && data.score === null) return "insufficient";
  if (data.aggregateLineage?.usable) return "real";
  if (data.aggregateLineage && !data.aggregateLineage.usable) {
    const statuses = Object.values(data.aggregateLineage.componentStatuses || {});
    if (statuses.some((status) => ["tushare_live", "tushare_cache", "public_live"].includes(status))) {
      return "partial";
    }
  }
  if (data.quote && (data.klines?.length || 0) >= 5) return "partial";
  return "insufficient";
}
