"""Synchronous Gemini client for SQL generation."""

import json
import os

import requests

from src.chatbot.schema import SCHEMA_DESCRIPTION


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
_MODEL_REPLACEMENTS = {
    "gemini-2.5-flash": DEFAULT_GEMINI_MODEL,
}
GEMINI_TIMEOUT_SECONDS = 60

SYSTEM_PROMPT = f"""
You translate flight analytics questions into PostgreSQL.
Return exactly one PostgreSQL SELECT statement, with no markdown or prose.
Use only the approved schema below. Never write or modify data.
Use explicit columns instead of SELECT * when practical.
When sorting descending by a metric, use NULLS LAST unless the question
specifically asks about missing values. Qualify columns when joining views.
Do not use CTEs, subqueries, system catalogs, or functions other than
standard aggregates and date/string operations.
If the question cannot be answered from these views, return:
SELECT 'This question cannot be answered from the available flight views.'
AS explanation

{SCHEMA_DESCRIPTION}
""".strip()


class GeminiError(RuntimeError):
    """Raised when Gemini cannot generate a SQL statement."""


def get_model_name() -> str:
    configured_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    return _MODEL_REPLACEMENTS.get(configured_model, configured_model)


def generate_sql(question: str, chat_history: list[dict] | None = None) -> str:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise GeminiError(
            "GEMINI_API_KEY is not set. Add it to the app environment or "
            "project .env file."
        )

    contents = []
    history = []
    for message in chat_history or []:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        if role in {"user", "assistant"} and isinstance(content, str):
            if not history and role != "user":
                continue
            if history and role == history[-1]["role"]:
                continue
            history.append(
                {
                    "role": "user" if role == "user" else "model",
                    "parts": [{"text": content[:400]}],
                }
            )

    history = history[-4:]
    if history and history[0]["role"] == "model":
        history = history[1:]
    if history and history[-1]["role"] == "user":
        history = history[:-1]
    contents.extend(history)
    contents.append({"role": "user", "parts": [{"text": question}]})

    model = get_model_name()
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": 512,
        },
    }

    try:
        response = requests.post(
            url,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=GEMINI_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        detail = ""
        try:
            payload = error.response.json() if error.response else {}
            error_info = payload.get("error") if isinstance(payload, dict) else None
            detail = (
                error_info.get("message", "")
                if isinstance(error_info, dict)
                else ""
            )
        except (AttributeError, ValueError):
            detail = getattr(error.response, "text", "") if error.response else ""
        if not detail:
            detail = str(error).strip() or type(error).__name__
        status = (
            f" (HTTP {error.response.status_code})"
            if error.response is not None
            else ""
        )
        raise GeminiError(
            f"Gemini request failed{status}: {detail[:400]}"
        ) from error

    try:
        result = response.json()
    except json.JSONDecodeError as error:
        raise GeminiError("Gemini returned an invalid JSON response.") from error

    if not isinstance(result, dict):
        raise GeminiError("Gemini returned an invalid response.")

    candidates = result.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        feedback = result.get("promptFeedback")
        raise GeminiError(
            f"Gemini returned no SQL response: {feedback}"
            if feedback
            else "Gemini returned no SQL response."
        )

    candidate = candidates[0]
    content = candidate.get("content") if isinstance(candidate, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    text = (
        "".join(
            part["text"]
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
        if isinstance(parts, list)
        else ""
    )
    if not text.strip():
        raise GeminiError("Gemini returned an empty SQL response.")
    return text.strip()
