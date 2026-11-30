
from pathlib import Path
import os
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
project_root_string = str(PROJECT_ROOT)
if project_root_string not in sys.path:
    sys.path.insert(0, project_root_string)

import pandas as pd
import pydeck as pdk
import psycopg2
import streamlit as st
from dotenv import load_dotenv

load_dotenv(PROJECT_ROOT / ".env")

from src.chatbot.gemini_client import get_model_name
from src.chatbot.service import ChatbotError, answer_question

AIRPORT_COORDINATES = {
    "AKL": (174.785, -37.008),
    "BKK": (100.750, 13.690),
    "CKG": (106.651895, 29.712254),
    "GAJ": (140.371002, 38.4119),
    "HKG": (113.915, 22.308),
    "HND": (139.786958, 35.549678),
    "KUL": (101.709, 2.746),
    "KIX": (135.244003, 34.427299),
    "MEL": (144.843, -37.673),
    "NOU": (166.213, -22.014),
    "OKA": (127.639804, 26.192437),
    "PVG": (121.805, 31.144),
    "SGN": (106.652, 10.8188),
    "SIN": (103.994, 1.364),
    "SVO": (37.414, 55.972),
    "UUS": (142.717, 46.888),
    "VVO": (132.147, 43.399),
    "ZUH": (113.375999, 22.006399),
}


# --------------------------------------------------
# Configuration
# --------------------------------------------------

st.set_page_config(
    page_title="Flight Tracker",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --------------------------------------------------
# Styling
# --------------------------------------------------

st.markdown(
    """
    <style>
    .stApp {
        color-scheme: dark;
        background:
            radial-gradient(ellipse at 50% -20%, #182544 0%, transparent 55%),
            #080d1b;
        color: #e7ecf7;
    }

    header[data-testid="stHeader"] {
        background: #080d1b;
    }

    [data-testid="stAppViewContainer"] .main .block-container {
        max-width: 1760px;
        padding: 1.25rem 1.6rem 2rem;
    }

    [data-testid="stSidebar"] {
        background-color: #0d1426;
        border-right: 1px solid #202b42;
    }

    [data-testid="stVerticalBlockBorderWrapper"] {
        background: linear-gradient(145deg, #111a2d 0%, #0c1425 100%);
        border-color: #26334d !important;
        border-radius: 12px;
    }

    [data-testid="stVerticalBlockBorderWrapper"] > div {
        gap: 0.65rem;
    }

    [data-testid="stMetric"] {
        background: #111b30;
        border: 1px solid #26334d;
        padding: 14px 16px;
        border-radius: 10px;
    }

    [data-testid="stMetricLabel"] {
        color: #9eacc4;
    }

    [data-testid="stMetricValue"] {
        color: #f2f5fc;
        font-weight: 700;
    }

    h1, h2, h3, h4 {
        color: #f0f3fb;
    }

    h2 {
        font-size: 1.35rem !important;
        letter-spacing: -0.02em;
    }

    h3 {
        font-size: 1.1rem !important;
    }

    h4 {
        font-size: 0.95rem !important;
    }

    [data-testid="stCaptionContainer"] {
        color: #8998b2;
    }

    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div,
    div[data-baseweb="datepicker"] > div {
        background: #111a2d !important;
        border-color: #2a3854 !important;
        color: #e7ecf7 !important;
    }

    div[data-baseweb="select"] *,
    div[data-baseweb="input"] input,
    div[data-baseweb="datepicker"] input {
        color: #e7ecf7 !important;
    }

    .stButton button,
    .stDownloadButton button {
        background: #111a2d;
        border-color: #2a3854;
        color: #e7ecf7;
    }

    .stButton button:hover,
    .stDownloadButton button:hover {
        background: #1b2942;
        border-color: #57708f;
        color: #ffffff;
    }

    [data-testid="stDataFrame"] {
        border: 1px solid #26334d;
        border-radius: 8px;
    }

    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------
# Data access
# --------------------------------------------------

@st.cache_data(ttl=60)
def load_data():
    """Read cleaned flights and airline analytics from PostgreSQL."""

    required_settings = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing_settings = [
        setting for setting in required_settings if not os.getenv(setting)
    ]
    if missing_settings:
        raise RuntimeError(
            "Missing PostgreSQL configuration: "
            + ", ".join(missing_settings)
            + ". Set these values in the project .env file."
        )

    conn = psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM flights_cleaned")
            flights = pd.DataFrame.from_records(
                cursor.fetchall(),
                columns=[column[0] for column in cursor.description],
            )

            cursor.execute(
                """
            SELECT
                airline_name,
                airline_iata,
                total_flights,
                avg_departure_delay AS avg_departure_delay_minutes,
                avg_arrival_delay,
                delayed_flights,
                on_time_flights,
                on_time_percentage
            FROM airline_performance
                """
            )
            airlines = pd.DataFrame.from_records(
                cursor.fetchall(),
                columns=[column[0] for column in cursor.description],
            )

        return flights, airlines

    finally:
        conn.close()


try:
    flights, airlines = load_data()
except (psycopg2.Error, RuntimeError) as error:
    st.error(
        "Could not load dashboard data from PostgreSQL. "
        "Check the PostgreSQL connection settings and confirm that the "
        f"required tables exist. Details: {error}"
    )
    st.stop()


def render_route_map(mapped_routes: pd.DataFrame) -> None:
    layers = []
    if not mapped_routes.empty:
        airport_data = pd.concat(
            [
                mapped_routes[["departure_iata", "source_position"]].rename(
                    columns={
                        "departure_iata": "code",
                        "source_position": "position",
                    }
                ),
                mapped_routes[["arrival_iata", "target_position"]].rename(
                    columns={
                        "arrival_iata": "code",
                        "target_position": "position",
                    }
                ),
            ],
            ignore_index=True,
        ).drop_duplicates(subset=["code"])

        layers.extend(
            [
                pdk.Layer(
                    "ArcLayer",
                    data=mapped_routes,
                    get_source_position="source_position",
                    get_target_position="target_position",
                    get_source_color=[82, 190, 219, 190],
                    get_target_color=[238, 199, 83, 230],
                    get_width=3,
                    width_min_pixels=2,
                    pickable=True,
                    auto_highlight=True,
                ),
                pdk.Layer(
                    "ScatterplotLayer",
                    data=airport_data,
                    get_position="position",
                    get_radius=26000,
                    radius_min_pixels=4,
                    get_fill_color=[238, 199, 83, 230],
                    pickable=True,
                ),
                pdk.Layer(
                    "TextLayer",
                    data=airport_data,
                    get_position="position",
                    get_text="code",
                    get_size=12,
                    size_min_pixels=10,
                    get_color=[230, 237, 248, 255],
                    get_pixel_offset=[0, -10],
                ),
            ]
        )

    if not layers:
        st.info("No routes with known airport coordinates match these filters.")
        return

    route_map = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(
            latitude=17,
            longitude=115,
            zoom=1.35,
            pitch=20,
        ),
        map_style=(
            "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/"
            "style.json"
        ),
        tooltip={
            "html": (
                "<b>{flight_iata}</b><br/>{departure_iata} → "
                "{arrival_iata}<br/>Delay: "
                "{departure_delay_minutes} min"
            ),
            "style": {
                "backgroundColor": "#111827",
                "color": "#f8fafc",
            },
        },
    )
    st.pydeck_chart(route_map, width="stretch", height=330)


# --------------------------------------------------
# Dashboard header and filters
# --------------------------------------------------

brand_col, title_col, refresh_col = st.columns([0.6, 5.2, 1.1])
with brand_col:
    st.markdown(
        """
        <div style="width:42px;height:42px;border:2px solid #dce6fa;
        border-radius:50%;display:flex;align-items:center;justify-content:center;
        color:#dce6fa;font-size:23px;font-weight:700;">✈</div>
        """,
        unsafe_allow_html=True,
    )
with title_col:
    st.markdown("## Airline Dashboard")
    st.caption("Flight operations · PostgreSQL analytics")
with refresh_col:
    st.write("")
    if st.button("↻  Refresh data", width="stretch"):
        load_data.clear()
        st.rerun()

filtered = flights.copy()
flight_dates = pd.to_datetime(
    filtered["flight_date"],
    errors="coerce",
).dt.date
available_dates = flight_dates.dropna()

with st.container(border=True):
    filter_cols = st.columns([1.2, 1.2, 1.2, 1.3])

    if not available_dates.empty:
        min_date = available_dates.min()
        max_date = available_dates.max()
        with filter_cols[0]:
            selected_dates = st.date_input(
                "Date range",
                value=(min_date, max_date),
                min_value=min_date,
                max_value=max_date,
            )
        if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
            start_date, end_date = selected_dates
            filtered = filtered[flight_dates.between(start_date, end_date)]

    selected_airline = "All airlines"
    if "airline_name" in flights.columns:
        airline_options = sorted(
            flights["airline_name"].dropna().astype(str).unique()
        )
        with filter_cols[1]:
            selected_airline = st.selectbox(
                "Airline",
                ["All airlines", *airline_options],
            )
        if selected_airline != "All airlines":
            filtered = filtered[filtered["airline_name"] == selected_airline]

    selected_status = "All statuses"
    if "flight_status" in flights.columns:
        status_options = sorted(
            flights["flight_status"].dropna().astype(str).unique()
        )
        with filter_cols[2]:
            selected_status = st.selectbox(
                "Flight status",
                ["All statuses", *status_options],
            )
        if selected_status != "All statuses":
            filtered = filtered[
                filtered["flight_status"].astype(str) == selected_status
            ]

    with filter_cols[3]:
        st.metric("Records in view", f"{len(filtered):,}")

delay_values = pd.to_numeric(
    filtered["departure_delay_minutes"],
    errors="coerce",
)
known_delays = delay_values.dropna()
on_time_flights = int(known_delays.le(15).sum())
on_time_percentage = (
    on_time_flights / len(known_delays) * 100
    if not known_delays.empty
    else 0.0
)
delayed_flights = int(known_delays.gt(15).sum())
average_delay = float(known_delays.mean()) if not known_delays.empty else None
status_values = filtered["flight_status"].fillna("").astype(str).str.upper()

st.markdown("### Operations overview")
kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric("Total flights", f"{len(filtered):,}")
kpi2.metric("On-time performance", f"{on_time_percentage:.1f}%")
kpi3.metric("Delayed > 15 min", f"{delayed_flights:,}")
kpi4.metric(
    "Average departure delay",
    f"{average_delay:.1f} min" if average_delay is not None else "N/A",
)

left_col, center_col, right_col = st.columns([1.0, 1.12, 1.18], gap="medium")

with left_col:
    with st.container(border=True):
        st.markdown("#### On-Time Performance")
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:18px;padding:12px 4px 18px">
              <div style="width:112px;height:112px;border-radius:50%;
                background:conic-gradient(#b8e35e {on_time_percentage:.1f}%,
                #26364a 0);display:grid;place-items:center;flex:none">
                <div style="width:88px;height:88px;border-radius:50%;
                  background:#10192b;display:grid;place-items:center;
                  color:#f3f6fc;font-size:22px;font-weight:700">
                  {on_time_percentage:.1f}%
                </div>
              </div>
              <div>
                <div style="font-size:25px;font-weight:700;color:#f3f6fc">
                  {on_time_percentage:.1f}%
                </div>
                <div style="color:#9eacc4;font-size:13px">On-time flights</div>
                <div style="margin-top:10px;color:#e6c46b;font-size:13px">
                  {on_time_flights:,} on time / {len(known_delays):,} known
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("**Flight status**")
        status_counts = (
            status_values.replace("", "Unknown")
            .value_counts()
            .rename_axis("Status")
            .to_frame("Flights")
        )
        if not status_counts.empty:
            st.bar_chart(status_counts, color="#e5c34f", height=170)
        else:
            st.info("No flights match these filters.")

    with st.container(border=True):
        st.markdown("#### Delay breakdown")
        delay_summary = pd.DataFrame(
            {
                "Flights": [
                    int(known_delays.le(0).sum()),
                    int(known_delays.between(1, 15).sum()),
                    delayed_flights,
                    int(delay_values.isna().sum()),
                ]
            },
            index=["On time / early", "1–15 min", "> 15 min", "Unknown"],
        )
        st.bar_chart(delay_summary, color="#53b4da", height=190)
        st.caption(
            f"{int(delay_values.isna().sum()):,} flight(s) have no reported delay."
        )

with center_col:
    with st.container(border=True):
        st.markdown("#### Flights by scheduled hour")
        scheduled = pd.to_datetime(
            filtered["departure_scheduled"],
            errors="coerce",
            utc=True,
        ).dropna()
        if scheduled.empty:
            st.info("No scheduled departure times are available.")
        else:
            activity = (
                scheduled.dt.hour.value_counts()
                .sort_index()
                .rename_axis("UTC hour")
                .to_frame("Flights")
            )
            st.line_chart(activity, color="#e5c34f", height=240)
            st.caption("Departure counts grouped by scheduled UTC hour.")

    with st.container(border=True):
        st.markdown("#### Flights by airline")
        airline_activity = (
            filtered.groupby("airline_name", dropna=False)
            .size()
            .sort_values(ascending=False)
            .head(8)
            .sort_values()
            .rename("Flights")
            .to_frame()
        )
        airline_activity.index = airline_activity.index.fillna("Unknown")
        if airline_activity.empty:
            st.info("No airline records match these filters.")
        else:
            st.bar_chart(airline_activity, color="#56a8c9", height=230)

with right_col:
    with st.container(border=True):
        st.markdown("#### Route disruptions")
        st.caption(
            "Airport-to-airport routes and delay summaries from flight records."
        )
        route_data = filtered[
            ["flight_iata", "departure_iata", "arrival_iata",
             "departure_delay_minutes"]
        ].copy()
        route_data["source_position"] = route_data["departure_iata"].map(
            AIRPORT_COORDINATES
        )
        route_data["target_position"] = route_data["arrival_iata"].map(
            AIRPORT_COORDINATES
        )
        unmapped_route_count = int(
            route_data[["source_position", "target_position"]]
            .isna()
            .any(axis=1)
            .sum()
        )
        mapped_routes = route_data.dropna(
            subset=["source_position", "target_position"]
        )
        render_route_map(mapped_routes)
        if unmapped_route_count:
            st.caption(
                f"{unmapped_route_count} route(s) are not mapped because "
                "airport coordinates are unavailable."
            )

    with st.container(border=True):
        st.markdown("#### Route delay summary")
        route_summary = (
            filtered.groupby(
                ["departure_iata", "arrival_iata"],
                dropna=False,
            )
            .agg(
                Flights=("flight_iata", "size"),
                **{
                    "Avg delay (min)": (
                        "departure_delay_minutes",
                        "mean",
                    ),
                    "Delayed > 15 min": (
                        "departure_delay_minutes",
                        lambda values: int(values.gt(15).sum()),
                    ),
                },
            )
            .reset_index()
            .sort_values(
                ["Delayed > 15 min", "Flights"],
                ascending=False,
            )
            .head(5)
        )
        if route_summary.empty:
            st.info("No route data matches these filters.")
        else:
            st.dataframe(
                route_summary,
                width="stretch",
                hide_index=True,
                height=200,
            )

st.markdown("### Airline performance")
airline_view = airlines.copy()
if selected_airline != "All airlines":
    airline_view = airline_view[
        airline_view["airline_name"] == selected_airline
    ]

if airline_view.empty:
    st.info("No airline analytics match these filters.")
else:
    performance_col, details_col = st.columns([1, 1.2], gap="medium")
    with performance_col:
        with st.container(border=True):
            st.markdown("#### Average departure delay")
            delay_chart = airline_view[
                ["airline_name", "avg_departure_delay_minutes"]
            ].dropna(subset=["avg_departure_delay_minutes"])
            if delay_chart.empty:
                st.info("No known departure delays are available.")
            else:
                delay_chart["avg_departure_delay_minutes"] = pd.to_numeric(
                    delay_chart["avg_departure_delay_minutes"],
                    errors="coerce",
                ).astype(float)
                delay_chart = delay_chart.dropna(
                    subset=["avg_departure_delay_minutes"]
                )
                delay_chart = (
                    delay_chart.sort_values("avg_departure_delay_minutes")
                    .set_index("airline_name")
                )
                st.bar_chart(
                    delay_chart,
                    color="#e5c34f",
                    horizontal=True,
                    height=260,
                )
    with details_col:
        with st.container(border=True):
            st.markdown("#### Airline performance data")
            display_airlines = airline_view.rename(
                columns={
                    "avg_departure_delay_minutes": "Avg departure delay (min)",
                    "avg_arrival_delay": "Avg arrival delay (min)",
                    "on_time_percentage": "On-time (%)",
                }
            )
            st.dataframe(
                display_airlines,
                width="stretch",
                hide_index=True,
                height=260,
            )

st.markdown("### Flight details")
st.caption(
    f"Showing {len(filtered):,} of {len(flights):,} flight records."
)
display_columns = [
    "flight_date",
    "flight_status",
    "airline_name",
    "flight_iata",
    "departure_iata",
    "arrival_iata",
    "departure_scheduled",
    "departure_delay_minutes",
    "departure_delay_category",
]
display_columns = [
    column for column in display_columns if column in filtered.columns
]
st.dataframe(
    filtered[display_columns],
    width="stretch",
    hide_index=True,
    height=350,
)

csv_data = filtered.to_csv(index=False).encode("utf-8")
st.download_button(
    label="Download filtered flights (CSV)",
    data=csv_data,
    file_name="flight_tracker_data.csv",
    mime="text/csv",
)

st.caption(
    "Flight Tracker · Analytics from PostgreSQL. Route lines show airport "
    "pairs recorded in the flight data."
)



# --------------------------------------------------
# Controlled Text-to-SQL flight assistant

GEMINI_MODEL = get_model_name()

# Streamlit chatbot UI
# --------------------------------------------------

with st.sidebar:

    st.markdown("## ✈️ Flight AI Assistant")
    st.caption(f"Powered by Gemini · {GEMINI_MODEL}")

    st.caption(
        "Ask questions about flights, delays, airlines "
        "and airport performance."
    )

    if "flight_chat_messages" not in st.session_state:
        st.session_state.flight_chat_messages = []

    if st.button(
        "Clear chat",
        key="clear_flight_chat",
        width="stretch"
    ):
        st.session_state.flight_chat_messages = []
        st.rerun()

    for chat_message in st.session_state.flight_chat_messages:
        with st.chat_message(chat_message["role"]):
            st.markdown(chat_message["content"])

    user_question = st.chat_input(
        "Ask about flights or delays...",
        key="flight_assistant_input",
    )

    if user_question:

        st.session_state.flight_chat_messages.append({
            "role": "user",
            "content": user_question
        })

        with st.chat_message("user"):
            st.markdown(user_question)

        with st.chat_message("assistant"):

            try:
                prior_history = [
                    message
                    for message in st.session_state.flight_chat_messages[:-1]
                ]

                with st.spinner(
                    f"{GEMINI_MODEL} is querying the approved flight views..."
                ):
                    answer = answer_question(user_question, prior_history)
                st.markdown(answer)

            except ChatbotError as error:
                answer = f"Could not safely answer the question. {error}"
                st.error(answer)

        st.session_state.flight_chat_messages.append({
            "role": "assistant",
            "content": answer
        })
