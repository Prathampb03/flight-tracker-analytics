"""Orchestration and deterministic rendering for flight analytics queries."""

import logging
import re
from collections.abc import Sequence

import psycopg2

from src.chatbot.airport_reference import resolve_location_codes
from src.chatbot.gemini_client import GeminiError, generate_sql
from src.chatbot.sql_validation import (
    MAX_QUERY_ROWS,
    SQLValidationError,
    validate_and_bound_sql,
)
from src.db.connection import get_connection


logger = logging.getLogger(__name__)


class ChatbotError(RuntimeError):
    """Raised when a flight question cannot be queried safely."""


_LOCATION_TAIL = re.compile(
    r"\b(?:to|from|and|between|before|after|on|during|with|for|whose)\b|[?.!,;]",
    flags=re.IGNORECASE,
)
_MALAYSIA_AIRLINES = re.compile(
    r"\bmalaysi(?:a|an)\s+airlines?\b",
    flags=re.IGNORECASE,
)
_ARRIVAL_WORD = re.compile(r"\b(?:arriv\w*|land\w*)\b", flags=re.IGNORECASE)
_KUALA_LUMPUR = re.compile(
    r"\b(?:kuala\s+lumpur|kul)\b",
    flags=re.IGNORECASE,
)
_DEBUG_SECRET_PATTERNS = (
    re.compile(
        r"\b(password|passwd|api[_-]?key|secret|token)\b"
        r"(\s*(?:[:=]\s*|\bis\b\s+)|\s+)([^\s,;]+)",
        flags=re.IGNORECASE,
    ),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(
        r"(postgres(?:ql)?://[^:/\s]+:)[^@\s]+(@)",
        flags=re.IGNORECASE,
    ),
)


def _safe_debug_text(value: str) -> str:
    safe_value = " ".join(value.split())
    for pattern in _DEBUG_SECRET_PATTERNS:
        if pattern.groups == 3:
            safe_value = pattern.sub(r"\1\2[REDACTED]", safe_value)
        elif pattern.groups == 2:
            safe_value = pattern.sub(r"\1[REDACTED]\2", safe_value)
        else:
            safe_value = pattern.sub("[REDACTED]", safe_value)
    return safe_value


def _extract_location(question: str, direction: str) -> str | None:
    question = " ".join(question.split())
    if direction == "departure":
        patterns = (
            r"\bfrom\s+(.+)",
            r"\bdepart(?:ing|ure)?\s+(?:from\s+)?(.+)",
            r"\bleaving\s+(.+)",
        )
    else:
        patterns = (
            r"\b(?:to|into|bound\s+for)\s+(.+)",
            r"\b(?:arriv(?:ing|al)?|landing)\s+(?:in|at)\s+(.+)",
        )

    for pattern in patterns:
        match = re.search(pattern, question, flags=re.IGNORECASE)
        if match:
            location = _LOCATION_TAIL.split(match.group(1), maxsplit=1)[0].strip()
            if location:
                return location
    return None


def _location_filters(question: str) -> dict[str, tuple[str, ...]]:
    filters = {}
    for direction, column in (
        ("departure", "departure_iata"),
        ("arrival", "arrival_iata"),
    ):
        location = _extract_location(question, direction)
        if location:
            airport_codes = resolve_location_codes(location)
            if not airport_codes:
                return {}
            filters[column] = airport_codes
    return filters


def _location_query(filters: dict[str, tuple[str, ...]]) -> str:
    conditions = []
    for column, codes in filters.items():
        code_list = ", ".join(f"'{code}'" for code in codes)
        conditions.append(f"{column} IN ({code_list})")
    where_clause = " AND ".join(conditions)
    return (
        "SELECT flight_iata, flight_number, flight_date, airline_name, "
        "departure_airport, departure_iata, arrival_iata, arrival_airport, "
        "flight_status FROM flights_cleaned "
        f"WHERE {where_clause} "
        "ORDER BY departure_scheduled DESC NULLS LAST"
    )


def _is_malaysia_airlines_arrival_question(question: str) -> bool:
    return all(
        pattern.search(question)
        for pattern in (_MALAYSIA_AIRLINES, _ARRIVAL_WORD, _KUALA_LUMPUR)
    )


def _malaysia_airlines_arrival_query() -> str:
    return (
        "SELECT flight_iata AS flight_number, airline_name, "
        "departure_airport, departure_iata, arrival_airport, arrival_iata, "
        "flight_status FROM flights_cleaned "
        "WHERE arrival_iata = 'KUL' "
        "AND airline_name ILIKE '%Malaysia Airlines%' "
        "ORDER BY departure_scheduled DESC NULLS LAST"
    )


def _format_cell(value: object) -> str:
    if value is None:
        return "—"
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def _format_result(columns: list[str], rows: list[tuple], truncated: bool) -> str:
    if not rows:
        return "No matching records were found."

    visible_rows = rows[:MAX_QUERY_ROWS]
    lines = [
        "| " + " | ".join(_format_cell(column) for column in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines.extend(
        "| " + " | ".join(_format_cell(value) for value in row) + " |"
        for row in visible_rows[:20]
    )

    answer = "\n".join(lines)
    if len(visible_rows) > 20:
        total_description = (
            f"at least {len(visible_rows)}"
            if truncated
            else str(len(visible_rows))
        )
        answer += f"\n\nShowing the first 20 of {total_description} rows."
    if truncated:
        answer += "\n\nThe query output reached the 50-row safety limit."
    return answer


def answer_question(
    question: str,
    chat_history: Sequence[dict] | None = None,
) -> str:
    if not isinstance(question, str) or not question.strip():
        raise ChatbotError("Enter a question about the flight analytics.")

    logger.debug("Chatbot user question: %s", _safe_debug_text(question))

    try:
        if _is_malaysia_airlines_arrival_question(question):
            query_source = "deterministic"
            safe_sql = validate_and_bound_sql(
                _malaysia_airlines_arrival_query()
            )
        else:
            location_filters = _location_filters(question)
            if location_filters:
                query_source = "airport_reference"
                safe_sql = validate_and_bound_sql(_location_query(location_filters))
            else:
                query_source = "gemini"
                generated_sql = generate_sql(question, list(chat_history or []))
                safe_sql = validate_and_bound_sql(generated_sql)
    except (GeminiError, SQLValidationError) as error:
        raise ChatbotError(str(error)) from error
    except (OSError, KeyError, ValueError) as error:
        raise ChatbotError(
            f"Airport location reference data could not be loaded: {error}"
        ) from error

    logger.debug("Chatbot SQL source: %s", query_source)
    logger.debug("Chatbot selected SQL: %s", _safe_debug_text(safe_sql))

    connection = None
    try:
        connection = get_connection()
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute("SET LOCAL statement_timeout = '5000ms'")
                cursor.execute(safe_sql)
                columns = [description[0] for description in cursor.description]
                rows = cursor.fetchmany(MAX_QUERY_ROWS + 1)
                truncated = len(rows) > MAX_QUERY_ROWS
                logger.debug(
                    "Chatbot PostgreSQL execution succeeded: "
                    "rows_fetched=%d rows_displayed=%d",
                    len(rows),
                    min(len(rows), MAX_QUERY_ROWS),
                )
                return _format_result(
                    columns,
                    rows[:MAX_QUERY_ROWS],
                    truncated,
                )
    except psycopg2.Error as error:
        logger.debug(
            "Chatbot PostgreSQL execution failed: error_type=%s",
            type(error).__name__,
        )
        detail = error.pgerror or str(error)
        raise ChatbotError(
            f"PostgreSQL could not run the validated query: {detail}"
        ) from error
    finally:
        if connection is not None:
            connection.close()
