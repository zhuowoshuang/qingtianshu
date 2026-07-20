def test_formal_research_api_has_no_preview_payload_contract():
    from app.api import research
    source = open(research.__file__, encoding="utf-8").read()
    assert "RESEARCH_LIST_PREVIEW_ITEMS" not in source
    assert "preview=1" not in source
