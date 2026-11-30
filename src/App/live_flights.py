from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any

import pandas as pd
import requests


TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/opensky-network/"
    "protocol/openid-connect/token"
)
STATES_URL = "https://opensky-network.org/api/states/all"
REQUEST_TIMEOUT = (5, 20)
LIVE_MAP_BOUNDS = {
    "lamin": -45,
    "lomin": 30,
    "lamax": 65,
    "lomax": 180,
}
LIVE_REFRESH_SECONDS = 60

STATE_COLUMNS = [
    "icao24",
    "callsign",
    "origin_country",
    "time_position",
    "last_contact",
    "longitude",
    "latitude",
    "baro_altitude",
    "on_ground",
    "velocity",
    "true_track",
    "vertical_rate",
    "geo_altitude",
    "squawk",
    "spi",
    "position_source",
    "category",
]


class OpenSkyError(RuntimeError):
    """Raised when the OpenSky API cannot return live aircraft positions."""


class OpenSkyClient:
    def __init__(self, client_id: str, client_secret: str) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: str | None = None
        self._token_expires_at = datetime.min.replace(tzinfo=timezone.utc)
        self._lock = Lock()

    def _get_access_token(self, force_refresh: bool = False) -> str:
        with self._lock:
            now = datetime.now(timezone.utc)
            if (
                not force_refresh
                and self._token
                and now < self._token_expires_at
            ):
                return self._token

            try:
                response = requests.post(
                    TOKEN_URL,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                    },
                    timeout=REQUEST_TIMEOUT,
                )
                response.raise_for_status()
                token_data = response.json()
            except requests.RequestException as error:
                raise OpenSkyError(
                    "Could not authenticate with OpenSky. Check the network "
                    "connection and API client credentials."
                ) from error
            except ValueError as error:
                raise OpenSkyError(
                    "OpenSky returned an invalid authentication response."
                ) from error

            token = token_data.get("access_token")
            if not isinstance(token, str) or not token:
                raise OpenSkyError(
                    "OpenSky authentication response did not contain an "
                    "access token."
                )

            expires_in = token_data.get("expires_in", 1800)
            try:
                expires_in = int(expires_in)
            except (TypeError, ValueError):
                expires_in = 1800

            self._token = token
            self._token_expires_at = now + timedelta(
                seconds=max(1, expires_in - 60)
            )
            return token

    def fetch_states(
        self,
        bounds: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        params = bounds or LIVE_MAP_BOUNDS

        for attempt in range(2):
            token = self._get_access_token(force_refresh=attempt > 0)
            try:
                response = requests.get(
                    STATES_URL,
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=REQUEST_TIMEOUT,
                )
                if response.status_code == 401 and attempt == 0:
                    continue
                response.raise_for_status()
                payload = response.json()
            except requests.RequestException as error:
                status_code = getattr(
                    getattr(error, "response", None),
                    "status_code",
                    None,
                )
                if status_code == 429:
                    message = (
                        "OpenSky rate limit reached. Wait before refreshing "
                        "the live map."
                    )
                elif status_code is not None and status_code >= 500:
                    message = "OpenSky is temporarily unavailable."
                else:
                    message = (
                        "Could not load live aircraft from OpenSky. Check "
                        "the network and API client settings."
                    )
                raise OpenSkyError(message) from error
            except ValueError as error:
                raise OpenSkyError(
                    "OpenSky returned an invalid aircraft-data response."
                ) from error

            if not isinstance(payload, dict):
                raise OpenSkyError(
                    "OpenSky returned an unexpected aircraft-data response."
                )
            return payload

        raise OpenSkyError(
            "OpenSky authentication expired and could not be refreshed."
        )


def parse_live_states(payload: dict[str, Any]) -> pd.DataFrame:
    states = payload.get("states") or []
    if not isinstance(states, list):
        raise OpenSkyError(
            "OpenSky returned an invalid aircraft state list."
        )

    records = []
    for state in states:
        if not isinstance(state, (list, tuple)):
            continue
        values = list(state[: len(STATE_COLUMNS)])
        values.extend([None] * (len(STATE_COLUMNS) - len(values)))
        records.append(values)

    aircraft = pd.DataFrame.from_records(records, columns=STATE_COLUMNS)
    if aircraft.empty:
        aircraft["position"] = pd.Series(dtype=object)
        return aircraft

    aircraft["longitude"] = pd.to_numeric(
        aircraft["longitude"],
        errors="coerce",
    )
    aircraft["latitude"] = pd.to_numeric(
        aircraft["latitude"],
        errors="coerce",
    )
    aircraft = aircraft.dropna(subset=["longitude", "latitude"]).copy()
    aircraft["position"] = aircraft.apply(
        lambda row: [row["longitude"], row["latitude"]],
        axis=1,
    )
    aircraft["callsign"] = (
        aircraft["callsign"].fillna("").astype(str).str.strip()
    )
    aircraft["baro_altitude"] = pd.to_numeric(
        aircraft["baro_altitude"],
        errors="coerce",
    )
    aircraft["velocity"] = pd.to_numeric(
        aircraft["velocity"],
        errors="coerce",
    )
    aircraft["true_track"] = pd.to_numeric(
        aircraft["true_track"],
        errors="coerce",
    )
    aircraft["last_contact"] = pd.to_numeric(
        aircraft["last_contact"],
        errors="coerce",
    )
    return aircraft
