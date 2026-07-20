from app.services.resource_mutations import mutation_resource


def test_private_mutation_paths_map_to_user_scoped_resources():
    assert mutation_resource("POST", "/api/research-list") == ("research-list", True)
    assert mutation_resource("PATCH", "/api/tracking/9") == ("tracking", True)
    assert mutation_resource("DELETE", "/api/reports/4") == ("reports", True)
    assert mutation_resource("POST", "/api/memories/quick") == ("memories", True)
    assert mutation_resource("POST", "/api/reflections") == ("memories", True)
    assert mutation_resource("POST", "/api/patterns") == ("memories", True)
    assert mutation_resource("POST", "/api/memory-reports") == ("memories", True)
    assert mutation_resource("POST", "/api/conversations/3/messages") == ("assistant", True)


def test_reads_and_unrelated_mutations_do_not_advance_versions():
    assert mutation_resource("GET", "/api/reports") is None
    assert mutation_resource("POST", "/api/auth/login") is None


def test_candidate_generation_is_public_resource_change():
    assert mutation_resource("POST", "/api/candidates/generate") == ("candidates", False)
