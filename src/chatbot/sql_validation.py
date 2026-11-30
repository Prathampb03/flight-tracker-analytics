"""Parse, restrict, and bound SQL before database execution."""

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from src.chatbot.schema import APPROVED_VIEWS


MAX_QUERY_ROWS = 50
_MAX_FETCH_ROWS = MAX_QUERY_ROWS + 1
_ALLOWED_FUNCTIONS = {
    "abs",
    "avg",
    "coalesce",
    "count",
    "current_date",
    "current_timestamp",
    "date_part",
    "date_trunc",
    "extract",
    "greatest",
    "least",
    "lower",
    "max",
    "min",
    "now",
    "nullif",
    "round",
    "sum",
    "upper",
}


class SQLValidationError(ValueError):
    """Raised when generated SQL is outside the permitted read-only scope."""


def _remove_code_fence(query: str) -> str:
    match = re.fullmatch(
        r"\s*```(?:sql)?\s*(.*?)\s*```\s*",
        query,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return match.group(1).strip() if match else query.strip()


def validate_and_bound_sql(query: str) -> str:
    candidate = _remove_code_fence(query)
    if not candidate or "--" in candidate or "/*" in candidate:
        raise SQLValidationError("Empty SQL or SQL comments are not allowed.")

    try:
        statements = [
            statement
            for statement in sqlglot.parse(candidate, read="postgres")
            if statement is not None
        ]
    except ParseError as error:
        raise SQLValidationError("Gemini returned invalid PostgreSQL syntax.") from error

    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise SQLValidationError("Only one SELECT statement is allowed.")

    statement = statements[0]
    selects = list(statement.find_all(exp.Select))
    if len(selects) != 1 or statement.find(exp.CTE):
        raise SQLValidationError("CTEs and nested queries are not allowed.")
    if statement.args.get("offset") or statement.args.get("locks"):
        raise SQLValidationError("OFFSET and row-locking clauses are not allowed.")
    if statement.args.get("into"):
        raise SQLValidationError("SELECT INTO is not allowed.")

    tables = list(statement.find_all(exp.Table))
    if not tables and list(statement.find_all(exp.Column)):
        raise SQLValidationError("Queries must read an approved analytics view.")

    relation_aliases = {}
    available_columns = set()
    for table in tables:
        relation = table.name.casefold()
        schema = table.db.casefold()
        if (
            relation not in APPROVED_VIEWS
            or schema not in {"", "public"}
            or table.catalog
        ):
            raise SQLValidationError(
                "Queries may read only the approved public analytics views."
            )
        relation_aliases[relation] = relation
        if table.alias:
            relation_aliases[table.alias.casefold()] = relation
        available_columns.update(APPROVED_VIEWS[relation])

    output_aliases = {
        expression.alias.casefold()
        for expression in statement.expressions
        if isinstance(expression, exp.Alias)
    }
    for column in statement.find_all(exp.Column):
        name = column.name.casefold()
        if name == "*" or name in output_aliases:
            continue
        if column.catalog or column.db.casefold() not in {"", "public"}:
            raise SQLValidationError("Three-part column references are not allowed.")
        if column.table:
            relation = relation_aliases.get(column.table.casefold())
            if relation is None or name not in APPROVED_VIEWS[relation]:
                raise SQLValidationError(
                    f"Column '{column.sql()}' is not in the approved schema."
                )
        elif name not in available_columns:
            raise SQLValidationError(
                f"Column '{name}' is not in the approved schema."
            )

    for function in statement.find_all(exp.Func):
        if isinstance(function, (exp.Or, exp.And)):
            continue
        function_name = function.sql_name().casefold()
        if function_name == "anonymous":
            function_name = function.name.casefold()
        if function_name not in _ALLOWED_FUNCTIONS:
            raise SQLValidationError(
                f"Function '{function_name}' is not allowed."
            )

    order = statement.args.get("order")
    if order:
        for ordering in order.expressions:
            if isinstance(ordering, exp.Ordered) and ordering.args.get("desc"):
                ordering.set("nulls_first", False)

    limit = statement.args.get("limit")
    limit_value = _MAX_FETCH_ROWS
    if limit is not None:
        expression = limit.expression
        if (
            not isinstance(expression, exp.Literal)
            or expression.is_string
            or not str(expression.this).isdigit()
        ):
            raise SQLValidationError("LIMIT must be a non-negative integer.")
        limit_value = min(int(expression.this), _MAX_FETCH_ROWS)

    statement.set(
        "limit",
        exp.Limit(expression=exp.Literal.number(limit_value)),
    )
    return statement.sql(dialect="postgres")
