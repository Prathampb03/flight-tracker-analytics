from src.chatbot import gemini_client


def test_generate_sql_uses_gemini_api_key_from_environment(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "SELECT COUNT(*) FROM flights_cleaned"
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = json
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(gemini_client.requests, "post", fake_post)

    sql = gemini_client.generate_sql(
        "How many flights are there?",
        [{"role": "assistant", "content": "The total is 40"}],
    )

    assert sql == "SELECT COUNT(*) FROM flights_cleaned"
    assert captured["headers"]["x-goog-api-key"] == "test-only-key"
    assert "gemini-3.5-flash-lite" in captured["url"]
    assert captured["payload"]["generationConfig"] == {"maxOutputTokens": 512}
    assert captured["payload"]["contents"][-1]["parts"][0]["text"] == (
        "How many flights are there?"
    )
    assert captured["payload"]["contents"] == [
        {"role": "user", "parts": [{"text": "How many flights are there?"}]}
    ]


def test_deprecated_model_setting_uses_supported_replacement(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {"content": {"parts": [{"text": "SELECT 1"}]}}
                ]
            }

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        return FakeResponse()

    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(gemini_client.requests, "post", fake_post)

    gemini_client.generate_sql("How many flights?")

    assert "gemini-3.5-flash-lite:generateContent" in captured["url"]
    assert gemini_client.get_model_name() == "gemini-3.5-flash-lite"


def test_generate_sql_ignores_unpaired_assistant_history(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {"content": {"parts": [{"text": "SELECT 1"}]}}
                ]
            }

    def fake_post(url, headers, json, timeout):
        captured["contents"] = json["contents"]
        return FakeResponse()

    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setattr(gemini_client.requests, "post", fake_post)

    gemini_client.generate_sql(
        "How many flights?",
        [
            {"role": "assistant", "content": "Previous answer"},
            {"role": "user", "content": "Previous question"},
            {"role": "user", "content": "Duplicate user turn"},
            {"role": "assistant", "content": "Previous answer"},
        ],
    )

    assert captured["contents"] == [
        {"role": "user", "parts": [{"text": "Previous question"}]},
        {"role": "model", "parts": [{"text": "Previous answer"}]},
        {"role": "user", "parts": [{"text": "How many flights?"}]},
    ]


def test_generate_sql_reports_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    try:
        gemini_client.generate_sql("How many flights?")
    except gemini_client.GeminiError as error:
        assert "GEMINI_API_KEY is not set" in str(error)
    else:
        raise AssertionError("A missing API key should raise GeminiError.")


def test_generate_sql_rejects_malformed_response(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": ["not an object"]}

    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")
    monkeypatch.setattr(
        gemini_client.requests,
        "post",
        lambda *_args, **_kwargs: FakeResponse(),
    )

    try:
        gemini_client.generate_sql("How many flights?")
    except gemini_client.GeminiError as error:
        assert "empty SQL response" in str(error)
    else:
        raise AssertionError("A malformed Gemini response should be rejected.")


def test_generate_sql_includes_network_error_details(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")

    def fail_request(*_args, **_kwargs):
        raise gemini_client.requests.ConnectionError("DNS lookup failed")

    monkeypatch.setattr(gemini_client.requests, "post", fail_request)

    try:
        gemini_client.generate_sql("How many flights?")
    except gemini_client.GeminiError as error:
        assert "DNS lookup failed" in str(error)
    else:
        raise AssertionError("A network error should raise GeminiError.")


def test_generate_sql_includes_http_status_when_error_has_no_body(monkeypatch):
    response = gemini_client.requests.Response()
    response.status_code = 403
    response.url = "https://generativelanguage.googleapis.com/"
    error = gemini_client.requests.HTTPError(response=response)

    monkeypatch.setenv("GEMINI_API_KEY", "test-only-key")

    def fail_request(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(gemini_client.requests, "post", fail_request)

    try:
        gemini_client.generate_sql("How many flights?")
    except gemini_client.GeminiError as caught:
        assert "HTTP 403" in str(caught)
    else:
        raise AssertionError("An HTTP error should raise GeminiError.")
