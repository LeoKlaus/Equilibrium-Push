def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_health_reports_an_unreachable_database(client, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("disk gone")

    monkeypatch.setattr(client.app.state.engine, "connect", broken)

    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["ok"] is False
