import pytest

from src.chatbot import service


class FakeCursor:
    def __init__(self):
        self.statements = []
        self.description = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=None):
        self.statements.append(statement)
        if statement.startswith("SELECT"):
            self.description = [("total",)]

    def fetchmany(self, _size):
        return [(40,)]


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self.fake_cursor

    def close(self):
        self.closed = True


def test_answer_executes_only_validated_sql_in_read_only_transaction(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT COUNT(*) AS total FROM flights_cleaned",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question("How many flights are there?")

    assert connection.fake_cursor.statements[0] == "SET TRANSACTION READ ONLY"
    assert (
        connection.fake_cursor.statements[1]
        == "SET LOCAL statement_timeout = '5000ms'"
    )
    assert connection.fake_cursor.statements[2].endswith("LIMIT 51")
    assert "| 40 |" in answer
    assert connection.closed


def test_debug_logging_reports_question_sql_execution_and_row_count(
    monkeypatch, caplog
):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT COUNT(*) AS total FROM flights_cleaned",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)
    caplog.set_level("DEBUG", logger=service.__name__)

    service.answer_question("How many flights are there?")

    messages = [record.getMessage() for record in caplog.records]
    assert any("Chatbot user question: How many flights are there?" in m for m in messages)
    assert any(
        "Chatbot selected SQL: SELECT COUNT(*) AS total FROM flights_cleaned"
        in message
        for message in messages
    )
    assert "Chatbot SQL source: gemini" in messages
    assert any(
        "Chatbot PostgreSQL execution succeeded: rows_fetched=1 rows_displayed=1"
        in message
        for message in messages
    )


def test_debug_logging_redacts_credential_like_question_values(
    monkeypatch, caplog
):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT COUNT(*) AS total FROM flights_cleaned",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)
    caplog.set_level("DEBUG", logger=service.__name__)

    service.answer_question(
        "Count flights api_key=secret-value token is private-value"
    )

    logged_messages = " ".join(
        record.getMessage() for record in caplog.records
    )
    assert "secret-value" not in logged_messages
    assert "private-value" not in logged_messages
    assert "[REDACTED]" in logged_messages


def test_debug_logging_reports_postgres_execution_failure(monkeypatch, caplog):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT COUNT(*) AS total FROM flights_cleaned",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)
    caplog.set_level("DEBUG", logger=service.__name__)

    def fail_select(statement, params=None):
        connection.fake_cursor.statements.append(statement)
        if statement.startswith("SELECT"):
            raise service.psycopg2.Error("execution details are not logged")

    connection.fake_cursor.execute = fail_select

    with pytest.raises(service.ChatbotError):
        service.answer_question("How many flights are there?")

    messages = [record.getMessage() for record in caplog.records]
    assert "Chatbot PostgreSQL execution failed: error_type=Error" in messages
    assert not any(
        "execution details are not logged" in message for message in messages
    )


def test_answer_reports_empty_results(monkeypatch):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: []
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT flight_iata FROM flights_cleaned WHERE false",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    assert (
        service.answer_question("Show matching flights")
        == "No matching records were found."
    )


def test_answer_rejects_non_string_questions():
    try:
        service.answer_question(None)
    except service.ChatbotError as error:
        assert "Enter a question" in str(error)
    else:
        raise AssertionError("A non-string question should be rejected.")


@pytest.mark.parametrize(
    "question",
    [
        "Which flights are departing from Malaysia",
        "Which Malaysia Airlines flights are departing from Malaysia",
    ],
)
def test_country_departure_question_uses_reference_airport_codes(
    monkeypatch, question
):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: []

    def unexpected_generation(*_args):
        raise AssertionError("This question should not need SQL generation.")

    monkeypatch.setattr(service, "generate_sql", unexpected_generation)
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question(question)

    query = connection.fake_cursor.statements[2]
    assert "departure_iata IN (" in query
    assert "'KUL'" in query
    assert "ILIKE" not in query
    assert "FROM flights_cleaned" in connection.fake_cursor.statements[2]
    assert answer == "No matching records were found."


def test_japan_departure_question_uses_same_country_lookup(monkeypatch):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: []

    def unexpected_generation(*_args):
        raise AssertionError("This question should not need SQL generation.")

    monkeypatch.setattr(service, "generate_sql", unexpected_generation)
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question("Which flights are departing from Japan")

    query = connection.fake_cursor.statements[2]
    assert "departure_iata IN (" in query
    assert "'HND'" in query
    assert "FROM flights_cleaned" in query
    assert answer == "No matching records were found."


def test_city_arrival_question_uses_same_location_lookup(monkeypatch):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: []

    def unexpected_generation(*_args):
        raise AssertionError("This question should not need SQL generation.")

    monkeypatch.setattr(service, "generate_sql", unexpected_generation)
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question("Which flights are going to Melbourne")

    query = connection.fake_cursor.statements[2]
    assert "arrival_iata IN (" in query
    assert "'MEL'" in query
    assert answer == "No matching records were found."


@pytest.mark.parametrize(
    "question",
    [
        "Which Malaysian Airline flights are arriving in Kuala Lumpur?",
        "Show Malaysian Airlines arriving in Kuala Lumpur",
        "Which Malaysia Airlines flights are landing at KUL?",
    ],
)
def test_malaysia_airlines_arrivals_use_deterministic_query(monkeypatch, question):
    connection = FakeConnection()

    def unexpected_generation(*_args):
        raise AssertionError("This question should not need SQL generation.")

    monkeypatch.setattr(service, "generate_sql", unexpected_generation)
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    service.answer_question(question)

    query = connection.fake_cursor.statements[2]
    assert "flight_iata AS flight_number" in query
    assert "airline_name" in query
    assert "departure_airport" in query
    assert "departure_iata" in query
    assert "arrival_airport" in query
    assert "arrival_iata = 'KUL'" in query
    assert "flight_status" in query
    assert "airline_name ILIKE '%Malaysia Airlines%'" in query


def test_malaysia_airlines_arrivals_format_matching_flights(monkeypatch):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: [
        (
            "MH128",
            "Malaysia Airlines",
            "Melbourne Airport",
            "MEL",
            "Kuala Lumpur International Airport",
            "KUL",
            "active",
        ),
        (
            "MH132",
            "Malaysia Airlines",
            "Auckland Airport",
            "AKL",
            "Kuala Lumpur International Airport",
            "KUL",
            "active",
        ),
    ]

    def execute(statement, _params=None):
        connection.fake_cursor.statements.append(statement)
        if statement.startswith("SELECT"):
            connection.fake_cursor.description = [
                (column,)
                for column in (
                    "flight_number",
                    "airline_name",
                    "departure_airport",
                    "departure_iata",
                    "arrival_airport",
                    "arrival_iata",
                    "flight_status",
                )
            ]

    connection.fake_cursor.execute = execute
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: (_ for _ in ()).throw(
            AssertionError("This question should not need SQL generation.")
        ),
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question(
        "Which Malaysian Airline flights are arriving in Kuala Lumpur?"
    )

    assert "| MH128 |" in answer
    assert "| MH132 |" in answer
    assert "| flight_number | airline_name |" in answer
    assert "| MEL |" in answer
    assert "| AKL |" in answer
    assert "| KUL |" in answer


def test_malaysia_airlines_arrival_reports_empty_results(monkeypatch):
    connection = FakeConnection()
    connection.fake_cursor.fetchmany = lambda _size: []
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: (_ for _ in ()).throw(
            AssertionError("This question should not need SQL generation.")
        ),
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    answer = service.answer_question(
        "Which Malaysia Airlines flights are landing at KUL?"
    )

    assert answer == "No matching records were found."


def test_question_with_origin_and_destination_filters_both(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: (_ for _ in ()).throw(
            AssertionError("Known locations should use the reference lookup.")
        ),
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    service.answer_question("Which flights are departing from Japan to Australia?")

    query = connection.fake_cursor.statements[2]
    assert "departure_iata IN (" in query
    assert "'HND'" in query
    assert "arrival_iata IN (" in query
    assert "'SYD'" in query


def test_unknown_endpoint_does_not_silently_drop_a_location_filter(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(
        service,
        "generate_sql",
        lambda *_: "SELECT flight_iata FROM flights_cleaned",
    )
    monkeypatch.setattr(service, "get_connection", lambda: connection)

    service.answer_question("Which flights are going from Atlantis to Australia?")

    query = connection.fake_cursor.statements[2]
    assert "arrival_iata IN" not in query
    assert "LIMIT 51" in query
