import pandas as pd

from src.App.live_flights import (
    LIVE_MAP_BOUNDS,
    OpenSkyClient,
    parse_live_states,
)
from src.App.collect_live_flights import write_live_positions


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(
                f"HTTP {self.status_code}",
                response=self,
            )

    def json(self):
        return self.payload


def test_parse_live_states_keeps_only_aircraft_with_positions():
    aircraft = parse_live_states(
        {
            "states": [
                [
                    "abc123",
                    "  TEST123 ",
                    "Example",
                    1_800_000_000,
                    1_800_000_001,
                    103.8,
                    1.3,
                    10_000,
                    False,
                    230,
                    90,
                    0,
                    10_200,
                    "1234",
                    False,
                    0,
                    3,
                ],
                [
                    "def456",
                    "NO-POS",
                    "Example",
                    None,
                    1_800_000_001,
                    None,
                    None,
                    None,
                    False,
                    None,
                    None,
                    None,
                    None,
                    None,
                    False,
                    0,
                    0,
                ],
            ]
        }
    )

    assert len(aircraft) == 1
    assert aircraft.iloc[0]["callsign"] == "TEST123"
    assert aircraft.iloc[0]["position"] == [103.8, 1.3]
    assert aircraft.iloc[0]["baro_altitude"] == 10_000


def test_parse_empty_live_states_returns_empty_frame_with_position_column():
    aircraft = parse_live_states({"states": None})

    assert aircraft.empty
    assert "position" in aircraft.columns


def test_opensky_client_fetches_bounded_live_states(monkeypatch):
    post_calls = []
    get_calls = []

    def fake_post(url, **kwargs):
        post_calls.append((url, kwargs))
        return FakeResponse(
            {"access_token": "test-token", "expires_in": 1800}
        )

    def fake_get(url, **kwargs):
        get_calls.append((url, kwargs))
        return FakeResponse({"time": 1_800_000_000, "states": []})

    monkeypatch.setattr("src.App.live_flights.requests.post", fake_post)
    monkeypatch.setattr("src.App.live_flights.requests.get", fake_get)

    client = OpenSkyClient("client-id", "client-secret")
    response = client.fetch_states(LIVE_MAP_BOUNDS)

    assert response["time"] == 1_800_000_000
    assert len(post_calls) == 1
    assert post_calls[0][1]["data"]["client_id"] == "client-id"
    assert post_calls[0][1]["data"]["client_secret"] == "client-secret"
    assert len(get_calls) == 1
    assert get_calls[0][1]["params"] == LIVE_MAP_BOUNDS
    assert get_calls[0][1]["headers"] == {
        "Authorization": "Bearer test-token"
    }


def test_live_aircraft_positions_are_lists_for_pydeck():
    aircraft = parse_live_states(
        {
            "states": [
                [
                    "abc123",
                    "TEST123",
                    "Example",
                    1_800_000_000,
                    1_800_000_001,
                    103.8,
                    1.3,
                ]
            ]
        }
    )
    assert isinstance(aircraft.loc[0, "position"], list)
    assert isinstance(aircraft.loc[0, "latitude"], (int, float))
    assert isinstance(aircraft, pd.DataFrame)


def test_write_live_positions_replaces_postgres_snapshot(monkeypatch):
    class FakeCursor:
        def __init__(self):
            self.executed = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query):
            self.executed.append(query)

    class FakeConnection:
        def __init__(self):
            self.fake_cursor = FakeCursor()
            self.closed = False

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return self.fake_cursor

        def close(self):
            self.closed = True

    aircraft = parse_live_states(
        {
            "states": [
                [
                    "abc123",
                    "TEST123",
                    "Example",
                    1_800_000_000,
                    1_800_000_001,
                    103.8,
                    1.3,
                    10_000,
                    False,
                    230,
                    90,
                    0,
                    10_200,
                    "1234",
                    False,
                    0,
                    3,
                ]
            ]
        }
    )
    connection = FakeConnection()
    inserted = []

    def fake_execute_values(cursor, query, records):
        inserted.extend(records)

    monkeypatch.setattr(
        "src.App.collect_live_flights.execute_values",
        fake_execute_values,
    )
    count = write_live_positions(
        aircraft,
        snapshot_time=1_800_000_000,
        connection_factory=lambda: connection,
    )

    assert count == 1
    assert len(inserted) == 1
    assert inserted[0][0:4] == ("abc123", "TEST123", "Example", 103.8)
    assert "CREATE TABLE IF NOT EXISTS live_aircraft_positions" in (
        connection.fake_cursor.executed[0]
    )
    assert connection.fake_cursor.executed[1] == (
        "TRUNCATE TABLE live_aircraft_positions"
    )
    assert connection.closed
