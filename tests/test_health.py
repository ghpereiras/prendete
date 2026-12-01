def test_health_responds_to_get_and_head(client, monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)

    get_response = client.get("/health")
    assert get_response.status_code == 200
    assert get_response.json() == {"status": "ok", "commit": None}

    head_response = client.head("/health")
    assert head_response.status_code == 200
    assert head_response.content == b""


def test_health_reports_the_commit_render_built(client, monkeypatch):
    # The deploy workflow polls this to know that the commit it deployed is the one now running.
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123456789abcdef01234567")

    assert client.get("/health").json() == {
        "status": "ok",
        "commit": "0123456789abcdef0123456789abcdef01234567",
    }
