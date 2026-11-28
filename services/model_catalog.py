"""
services/model_catalog.py
=========================
Which models each provider offers, and whether each one can actually be
used right now — the coloured dots next to every model picker.

One list for both front ends. app.py and the web API used to carry their
own hard-coded lists, which is how the Streamlit app kept offering
llama-3.1-8b-instant months after Groq shut it down.

A status is worked out from three things, cheapest first:

  1. Is there a key at all (the user's own, or the server's)?
  2. Is the model on our lifecycle list as deprecated or retired?
  3. Does the provider still list it? One GET to the provider's models
     endpoint — free, no tokens spent — cached for ten minutes so a page
     load does not turn into three network calls every time.

Statuses:
  available    green   key works and the provider lists the model
  deprecated   yellow  still answers, but has a shut-down date
  unavailable  red     retired, not offered, or the key was rejected
  unknown      grey    could not ask the provider (network, timeout)
  nokey        grey    no key — nothing to check with
"""

from __future__ import annotations

import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import requests
from cachetools import TTLCache

# What each picker offers, best default first. The first entry is what
# "Default model" means for that provider in llm_client.get_llm_client.
PROVIDER_MODELS: dict[str, list[str]] = {
    "groq": [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "qwen/qwen3.8-27b",
    ],
    "gemini": [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.5-pro",
    ],
    # The Claude pipeline always uses both: Sonnet for the three agents
    # and the JSON parse, Opus for the synthesis.
    "api": [
        "claude-opus-5-5",
        "claude-sonnet-5-5",
    ],
}

# Known shut-downs. Kept even after a model leaves PROVIDER_MODELS so an
# id that is still saved somewhere gets an explanation, not just "red".
# (state, replacement, date the provider stops serving it)
LIFECYCLE: dict[str, tuple[str, str, str]] = {
    "llama-3.3-70b-versatile": ("retired", "openai/gpt-oss-120b", "2026-08-16"),
    "llama-3.1-8b-instant":    ("retired", "openai/gpt-oss-20b",  "2026-08-16"),
    "gemini-2.5-flash":        ("deprecated", "gemini-3.8-flash", "2026-12-01"),
    "claude-opus-4-6":         ("deprecated", "claude-opus-5-5", ""),
    "claude-sonnet-4-6":       ("deprecated", "claude-sonnet-5-5", ""),
}

PROBE_TIMEOUT = 3.0
_CACHE: TTLCache = TTLCache(maxsize=64, ttl=600)
_LOCK = threading.Lock()


class KeyRejected(Exception):
    """The provider answered, and said no to this key."""


def _list_groq(key: str) -> set[str]:
    r = requests.get(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=PROBE_TIMEOUT,
    )
    if r.status_code in (401, 403):
        raise KeyRejected("Groq rejected this key.")
    r.raise_for_status()
    return {m["id"] for m in r.json().get("data", []) if m.get("id")}


def _list_gemini(key: str) -> set[str]:
    r = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        # Header, not ?key= — a key in the URL ends up in access logs.
        headers={"x-goog-api-key": key},
        params={"pageSize": 1000},
        timeout=PROBE_TIMEOUT,
    )
    if r.status_code in (400, 401, 403):
        # Google answers a bad key with 400 API_KEY_INVALID.
        raise KeyRejected("Google rejected this Gemini key.")
    r.raise_for_status()
    return {
        m["name"].removeprefix("models/")
        for m in r.json().get("models", [])
        if m.get("name")
    }


def _list_anthropic(key: str) -> set[str]:
    import anthropic

    client = anthropic.Anthropic(api_key=key, timeout=PROBE_TIMEOUT, max_retries=0)
    try:
        return {m.id for m in client.models.list(limit=1000)}
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        raise KeyRejected("Anthropic rejected this key.")


_LISTERS = {"groq": _list_groq, "gemini": _list_gemini, "api": _list_anthropic}


def live_models(provider: str, key: str) -> tuple[set[str] | None, str]:
    """
    Model ids the provider lists for this key.

    Returns (ids, error). ids is None when the provider could not be
    asked; error then says why, and is "rejected: ..." when the key
    itself was refused — callers treat that as red, not grey.
    """
    lister = _LISTERS.get(provider)
    if not lister or not key:
        return None, ""
    # The key is hashed for the cache key so it never sits in memory twice.
    ck = (provider, hashlib.sha256(key.encode()).hexdigest()[:16])
    with _LOCK:
        hit = _CACHE.get(ck)
    if hit is not None:
        return hit
    try:
        result: tuple[set[str] | None, str] = (lister(key), "")
    except KeyRejected as e:
        result = (None, f"rejected: {e}")
    except Exception as e:  # network, timeout, 5xx — try again next time
        return None, f"Could not reach the provider ({type(e).__name__})."
    with _LOCK:
        _CACHE[ck] = result
    return result


def forget(provider: str, key: str) -> None:
    """Drop a cached answer — after a key is saved or replaced."""
    ck = (provider, hashlib.sha256(key.encode()).hexdigest()[:16])
    with _LOCK:
        _CACHE.pop(ck, None)


def model_status(
    model: str, has_key: bool, live: set[str] | None, error: str = ""
) -> dict:
    """One model's dot: {id, status, detail, replacement}."""
    out = {"id": model, "status": "available", "detail": "", "replacement": None}

    life = LIFECYCLE.get(model)
    if life:
        state, repl, when = life
        out["replacement"] = repl
        past = bool(when) and date.fromisoformat(when) <= date.today()
        if state == "retired" or (state == "deprecated" and past):
            out.update(status="unavailable",
                       detail=f"Retired{' ' + when if when else ''} — use {repl}")
            return out
        out.update(status="deprecated",
                   detail=f"Deprecated{', shuts down ' + when if when else ''} — {repl} replaces it")

    if not has_key:
        out.update(status="nokey", detail="Add a key to use this")
        return out
    if error.startswith("rejected:"):
        out.update(status="unavailable", detail=error.removeprefix("rejected: "))
        return out
    if live is None:
        if out["status"] == "available":
            out.update(status="unknown", detail=error or "Not checked")
        return out
    if model not in live:
        out.update(status="unavailable",
                   detail="The provider no longer offers this model to your key")
        return out
    if out["status"] == "available":
        out["detail"] = "Ready"
    return out


def statuses_for(providers: dict[str, str]) -> dict[str, dict]:
    """
    Status of every catalogued model, for several providers at once.

    providers maps provider id -> the key that would be used ("" for
    none). The providers are asked in parallel, so the slowest one sets
    the wait, not their sum.
    """
    with ThreadPoolExecutor(max_workers=max(1, len(providers))) as pool:
        futures = {p: pool.submit(live_models, p, k) for p, k in providers.items()}
    out = {}
    for p, key in providers.items():
        live, err = futures[p].result()
        models = [model_status(m, bool(key), live, err) for m in PROVIDER_MODELS.get(p, [])]
        if err.startswith("rejected:"):
            key_state = "rejected"
        elif not key:
            key_state = "missing"
        elif live is None:
            key_state = "unchecked"
        else:
            key_state = "ok"
        out[p] = {"models": models, "key_state": key_state, "error": err}
    return out


DOT = {
    "available": "🟢",
    "deprecated": "🟡",
    "unavailable": "🔴",
    "unknown": "⚪",
    "nokey": "⚪",
}
