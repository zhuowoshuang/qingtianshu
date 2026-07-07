from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_four_boards_endpoint_contract():
    response = client.get("/api/dashboard/four-boards")
    assert response.status_code == 200

    data = response.json()
    assert data["meta"]["priceAsOf"]
    assert data["meta"]["dataStatus"] in {"ready", "partial"}
    assert len(data["boards"]) == 4
    assert [item["boardKey"] for item in data["boards"]] == ["sh_main", "sz_main", "star", "chinext"]
    assert set(data["priorityByBoard"].keys()) == {"sh_main", "sz_main", "star", "chinext"}
    assert "marketTemperatureScore" in data["comparison"]["marketTemperature"]
    assert "highestPEBoard" in data["valuationAndActivity"]
