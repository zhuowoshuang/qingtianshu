from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DataLineage:
    provider: str = "none"
    sourceMode: str = "unavailable"
    sourceStatus: str = "unavailable"
    usedCache: bool = False
    usedFallback: bool = False
    liveFetchOk: bool = False
    fallbackProvider: Optional[str] = None
    asOfDate: str = ""
    updatedAt: str = ""
    dataQuality: dict = field(default_factory=lambda: {"complete": False, "missingFields": []})
    error: Optional[str] = None


@dataclass
class AggregateLineage:
    sourceIntegrity: str = "unavailable"
    usable: bool = False
    reasons: list[str] = field(default_factory=list)
    componentStatuses: dict = field(default_factory=dict)


def build_lineage(
    *,
    provider: str = "none",
    sourceMode: str = "unavailable",
    sourceStatus: str = "unavailable",
    usedCache: bool = False,
    usedFallback: bool = False,
    liveFetchOk: bool = False,
    fallbackProvider: Optional[str] = None,
    asOfDate: str = "",
    updatedAt: str = "",
    complete: bool = False,
    missingFields: Optional[list[str]] = None,
    error: Optional[str] = None,
) -> DataLineage:
    return DataLineage(
        provider=provider,
        sourceMode=sourceMode,
        sourceStatus=sourceStatus,
        usedCache=usedCache,
        usedFallback=usedFallback,
        liveFetchOk=liveFetchOk,
        fallbackProvider=fallbackProvider,
        asOfDate=asOfDate,
        updatedAt=updatedAt,
        dataQuality={"complete": complete, "missingFields": missingFields or []},
        error=error,
    )


def build_cache_lineage(
    origin_provider: str,
    origin_status: str = "",
    is_stale: bool = False,
    is_legacy: bool = False,
    *,
    updatedAt: str = "",
    missingFields: Optional[list[str]] = None,
) -> DataLineage:
    if origin_status == "legacy_stale_cache" or is_legacy:
        source_status = "legacy_stale_cache"
    elif is_stale:
        source_status = "stale_cache"
    else:
        source_status = "tushare_cache"
    return build_lineage(
        provider=origin_provider or "tushare",
        sourceMode="cache",
        sourceStatus=source_status,
        usedCache=True,
        updatedAt=updatedAt,
        complete=not bool(missingFields),
        missingFields=missingFields or [],
    )


def build_tushare_live_lineage(*, asOfDate: str = "", updatedAt: str = "", missingFields: Optional[list[str]] = None) -> DataLineage:
    return build_lineage(
        provider="tushare",
        sourceMode="proxy",
        sourceStatus="tushare_proxy_live",
        liveFetchOk=True,
        asOfDate=asOfDate,
        updatedAt=updatedAt,
        complete=not bool(missingFields),
        missingFields=missingFields or [],
    )


def build_tushare_empty_lineage(error: str = "rows=0") -> DataLineage:
    return build_lineage(
        provider="tushare",
        sourceMode="proxy",
        sourceStatus="tushare_proxy_empty",
        error=error,
    )


def build_tushare_error_lineage(error: str) -> DataLineage:
    return build_lineage(
        provider="tushare",
        sourceMode="proxy",
        sourceStatus="tushare_error",
        error=error[:200],
    )


def build_baostock_fallback_lineage() -> DataLineage:
    return build_lineage(
        provider="baostock",
        sourceMode="public",
        sourceStatus="public_live",
        usedFallback=True,
        liveFetchOk=True,
        fallbackProvider="baostock",
        complete=True,
    )


def build_local_mapping_lineage() -> DataLineage:
    return build_lineage(
        provider="local_mapping",
        sourceMode="local",
        sourceStatus="local_mapping",
        complete=True,
    )


def build_ifind_lineage() -> DataLineage:
    return build_lineage(
        provider="ifind",
        sourceMode="mcp",
        sourceStatus="ifind_live",
        liveFetchOk=True,
        complete=True,
    )


def build_local_template_lineage() -> DataLineage:
    return build_lineage(
        provider="local_template",
        sourceMode="local",
        sourceStatus="local_template",
        complete=True,
    )


def build_unavailable_lineage(reason: str = "") -> DataLineage:
    return build_lineage(
        provider="none",
        sourceMode="unavailable",
        sourceStatus="unavailable",
        error=reason or "data unavailable",
    )


def compute_aggregate(
    *,
    profile: Optional[DataLineage] = None,
    quote: Optional[DataLineage] = None,
    valuation: Optional[DataLineage] = None,
    financial: Optional[DataLineage] = None,
    kline: Optional[DataLineage] = None,
    concepts: Optional[DataLineage] = None,
    score_lineage: Optional[DataLineage] = None,
) -> AggregateLineage:
    components = {
        "profile": profile,
        "quote": quote,
        "valuation": valuation,
        "financial": financial,
        "kline": kline,
        "concepts": concepts,
        "score": score_lineage,
    }
    active = {key: value for key, value in components.items() if value is not None}
    if not active:
        return AggregateLineage(sourceIntegrity="unavailable", reasons=["no_components"], componentStatuses={})

    statuses = {key: value.sourceStatus for key, value in active.items()}
    values = list(active.values())
    reasons: list[str] = []

    has_public = any(value.sourceStatus == "public_live" for value in values)
    has_unavailable = any(value.sourceStatus == "unavailable" for value in values)
    has_legacy = any(value.sourceStatus == "legacy_stale_cache" for value in values)
    has_stale = any(value.sourceStatus == "stale_cache" for value in values)
    has_cache = any(value.usedCache for value in values)
    has_live = any(value.liveFetchOk for value in values)
    has_mixed_provider = len({value.provider for value in values if value.provider not in {"local_mapping", "local_template"}}) > 1

    if profile and not profile.dataQuality.get("complete"):
        reasons.append("profile_incomplete")
    if quote and "name" in quote.dataQuality.get("missingFields", []):
        reasons.append("quote_name_missing")

    if has_unavailable:
        source_integrity = "partial_unavailable"
        reasons.append("some_components_unavailable")
    elif has_public and (has_live or has_cache or has_mixed_provider):
        source_integrity = "mixed_source"
        reasons.append("contains_public_fallback")
    elif has_legacy:
        source_integrity = "legacy_cache_only"
        reasons.append("legacy_cache_used")
    elif has_cache and not has_live:
        source_integrity = "tushare_cache_only" if not has_stale else "stale_cache_only"
        if has_stale:
            reasons.append("stale_cache_used")
    elif has_live:
        source_integrity = "clean_tushare_proxy"
    else:
        source_integrity = "mixed_source"

    usable = True
    if has_unavailable and not has_live and not has_cache:
        usable = False
        reasons.append("no_data_available")
    if "profile_incomplete" in reasons:
        usable = False
        reasons.append("missing_identity")

    return AggregateLineage(
        sourceIntegrity=source_integrity,
        usable=usable,
        reasons=reasons,
        componentStatuses=statuses,
    )

