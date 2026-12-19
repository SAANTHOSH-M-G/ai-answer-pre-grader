"""Shared helper for calling the local Ollama model and getting JSON back."""

import json
import re

import requests

import config


class LLMError(RuntimeError):
    """Raised when the model cannot be reached or keeps returning bad JSON."""


_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _parse_json(content):
    """Parse model output, tolerating <think> blocks and stray text."""
    text = _THINK_BLOCK.sub("", content or "").strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Fall back to the outermost {...} block.
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start:end + 1])

    raise json.JSONDecodeError("No JSON object found", text, 0)


def chat_json(prompt, system=None):
    """Send a prompt to Ollama and return the parsed JSON object.

    Retries when the model returns something that is not valid JSON.
    """
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": config.MODEL,
        "messages": messages,
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0},
    }

    last_error = None

    for _ in range(max(1, config.LLM_RETRIES + 1)):
        try:
            response = requests.post(
                config.OLLAMA_URL, json=payload, timeout=config.OLLAMA_TIMEOUT
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise LLMError(
                f"Could not reach Ollama at {config.OLLAMA_URL}. "
                f"Is it running and is '{config.MODEL}' pulled? ({exc})"
            ) from exc

        try:
            content = response.json()["message"]["content"]
            result = _parse_json(content)
            if isinstance(result, dict):
                return result
            last_error = ValueError("Model returned JSON that is not an object.")
        except (KeyError, ValueError) as exc:
            last_error = exc

    raise LLMError(f"Model did not return valid JSON: {last_error}")


def to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp(value, low, high):
    return max(low, min(high, value))


def question_number(value):
    """Normalise a question label such as 1, "1", "Q1", "Question 1" to an int."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    match = re.search(r"\d+", str(value or ""))
    return int(match.group()) if match else None


def join_reasons(reason, extra):
    """Append extra review reasons to a sentence, with proper punctuation."""
    parts = [str(reason or "").strip()] + [str(e).strip() for e in extra]
    parts = [p if p[-1] in ".!?" else p + "." for p in parts if p]
    return " ".join(parts)
