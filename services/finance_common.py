import json
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from models import AIInsightCache, db, utcnow


ZERO = Decimal("0")
LLM_API_URL = "https://api.openai.com/v1/chat/completions"


def decimal_value(value, default=ZERO):
    if value is None or value == "":
        return default
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return default
    return result if result.is_finite() else default


def money_value(value):
    return decimal_value(value).quantize(Decimal("0.01"))


def parse_iso_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def llm_api_key():
    return os.environ.get("OPENAI_API_KEY", "").strip()


def request_llm_summary(aggregated_numbers):
    api_key = llm_api_key()
    if not api_key:
        return None
    payload = {
        "model": os.environ.get("AGRICONNECT_LLM_MODEL", "gpt-4o-mini"),
        "temperature": 0.2,
        "max_tokens": 500,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write a short plain-language summary, exactly three observations, "
                    "and exactly three suggested actions. Use only the aggregated numbers "
                    "provided by the user. Do not infer missing values; explicitly say when "
                    "the data is insufficient. Do not make guarantees."
                ),
            },
            {"role": "user", "content": json.dumps(aggregated_numbers, sort_keys=True)},
        ],
    }
    request = Request(
        LLM_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError("The optional AI summary service could not be reached.") from exc
    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("The optional AI summary returned an invalid response.") from exc
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("The optional AI summary returned no text.")
    return content.strip()[:5000]


def cached_llm_summary(scope, owner_id, cache_key, aggregates, regenerate=False):
    if not llm_api_key():
        return None
    query = AIInsightCache.query.filter_by(
        scope=scope, owner_id=owner_id, cache_key=cache_key
    ).order_by(AIInsightCache.created_at.desc())
    if not regenerate:
        cached = query.first()
        if cached:
            return cached.content
    summary = request_llm_summary(aggregates)
    if summary is None:
        return None
    db.session.add(AIInsightCache(
        scope=scope, owner_id=owner_id, cache_key=cache_key,
        content=summary, created_at=utcnow(),
    ))
    db.session.commit()
    return summary
