from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "high-fidelity-demo.js"
CSS = ROOT / "app" / "static" / "high-fidelity-demo.css"


def test_five_factor_layout_has_descriptions_and_two_column_grid():
    js = JS.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")

    assert "function industryFactorDescription" in js
    assert "function industryFactorBand" in js
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in css
    assert "grid-template-columns:minmax(360px,420px) minmax(0,1fr)" in css
    assert "industry-factor-description" in css


def test_comparison_chart_clamps_positive_and_negative_labels():
    js = JS.read_text(encoding="utf-8")

    assert "function clampChartLabelY" in js
    assert "clampChartLabelY(" in js
    assert "zeroY" in js


def test_stock_status_uses_consumer_facing_chinese_labels():
    js = JS.read_text(encoding="utf-8")

    assert "function stockDataStateLabel" in js
    assert "数据更新中" in js


def test_score_card_warming_state_is_polled_until_snapshot_is_available():
    js = JS.read_text(encoding="utf-8")

    assert "function loadScoreCard" in js
    assert "data.cache&&data.cache.state==='warming'" in js
    assert "scoreRetryCount" in js
    assert "loadScoreCard(stockState.symbol" in js


def test_industry_polling_covers_slow_cold_start_without_stopping_early():
    js = JS.read_text(encoding="utf-8")

    assert "industryPollStartedAt" in js
    assert "INDUSTRY_POLL_MAX_MS=10*60*1000" in js
    assert "data.status==='warming'&&(options.retryCount||0)<30" not in js


def test_kline_warming_state_is_polled_instead_of_rendered_as_empty():
    js = JS.read_text(encoding="utf-8")

    assert "function scheduleKlineRetry" in js
    assert "klineState.meta.cache&&klineState.meta.cache.state==='warming'" in js
    assert "K线数据正在后台准备" in js


def test_warming_industry_comparison_does_not_hide_catalog_industry_name():
    js = JS.read_text(encoding="utf-8")

    assert (
        "if(industry.name||industry.l1Name)"
        "setStockField('industry',industry.name||industry.l1Name)"
    ) in js
    assert (
        "setStockField('industry',industry.name||industry.l1Name||'行业待更新')"
        not in js
    )


def test_missing_money_and_volume_are_not_rendered_as_zero():
    js = JS.read_text(encoding="utf-8")

    missing_guard = "if(value===null||value===undefined||value==='')return '--'"
    assert f"function stockMoney(value){{\n    {missing_guard}" in js
    assert f"function stockVolume(value){{\n    {missing_guard}" in js
