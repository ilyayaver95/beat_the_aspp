"""
llm_client.py
=============
LLM provider abstraction layer.

This module lets the system run with any of:
  - Anthropic Claude API  (--llm api)    — paid, highest accuracy
  - Groq API              (--llm groq)   — FREE cloud API, no download, near-GPT-4 quality
  - Local Ollama          (--llm ollama) — free, runs on your machine

DESIGN PATTERN — Duck Typing:
  All clients expose the same interface:
    client.messages.parse(system=..., messages=..., output_format=PydanticModel)
    client.messages.stream(system=..., messages=...)
    client.get_model_name()

  The agents and orchestrator don't need to know which backend is active —
  they just call the same methods and get the same data structures back.

GROQ API (best free option):
  - Sign up at https://console.groq.com/ (completely free)
  - Add GROQ_API_KEY to your .env file
  - Uses openai/gpt-oss-120b (open weights), blazing fast
  - Free tier: 14,400 requests/day — plenty for stock analysis
  - No installation, no local GPU, no downloads

HOW NON-ANTHROPIC STRUCTURED OUTPUT WORKS:
  Anthropic has native structured output (Pydantic via output_format=).
  Groq/Ollama don't. So we:
    1. Add the JSON schema to the system prompt as instructions
    2. Use JSON mode (Groq: response_format=json_object, Ollama: format=json)
    3. Parse the JSON string → Pydantic model ourselves

INSTALL OLLAMA (if using --llm ollama):
  1. Download: https://ollama.ai
  2. Pull a model: ollama pull llama3.2
  3. Run: ollama serve  (or it runs as a background service after install)
"""

import json
import os
import threading
import time
from collections import deque
from typing import Type

import requests

# ── Live progress callback (thread-local) ──────────────────────────────────
# The Streamlit app sets a callback so retry/error events surface in the UI
# immediately instead of being buried in stdout. Worker threads inherit it
# via ThreadPoolExecutor(initializer=...) — see orchestrator.run_analysis.
_progress_local = threading.local()


def set_progress_callback(cb) -> None:
    """Register a callback(level: str, message: str) for this thread."""
    _progress_local.cb = cb


def _emit_progress(level: str, message: str) -> None:
    """Fire the registered callback if any; always print to stdout too."""
    cb = getattr(_progress_local, "cb", None)
    if cb is not None:
        try:
            cb(level, message)
        except Exception:
            pass
    print(f"  [{level}] {message}")


# ── Shared helpers ─────────────────────────────────────────────────────────


class _ParseResult:
    """
    Wraps the output of parse() so both clients return
    result.parsed_output — same interface as Anthropic SDK.
    """
    def __init__(self, parsed_output):
        self.parsed_output = parsed_output


# ── Ollama helper utilities ────────────────────────────────────────────────


def _python_type_example(annotation) -> object:
    """Return a plausible JSON-serialisable example value for a Python type annotation."""
    import typing
    origin = getattr(annotation, "__origin__", None)
    args   = getattr(annotation, "__args__", ())

    # Optional[X] → X
    if origin is typing.Union:
        non_none = [a for a in args if a is not type(None)]
        if non_none:
            return _python_type_example(non_none[0])
        return None

    if origin is list:
        inner = args[0] if args else float
        return [_python_type_example(inner)]

    if annotation is float or annotation is int:
        return 0.0
    if annotation is str:
        return "string"
    if annotation is bool:
        return False

    # Nested Pydantic model
    try:
        if hasattr(annotation, "model_fields"):
            return _build_example_json(annotation)
    except Exception:
        pass

    return None


def _build_example_json(model_class) -> dict:
    """Build a flat example dict from a Pydantic model's field annotations.

    This is much simpler than model_json_schema() and avoids the $defs
    section that confuses smaller local models.  Where a field has metadata
    (ge/le/description) we embed a comment-style hint so the model knows
    the valid range.
    """
    example = {}
    for field_name, field_info in model_class.model_fields.items():
        annotation = field_info.annotation
        value      = _python_type_example(annotation)

        # For numeric fields with range constraints, replace 0 with midpoint
        # and add a description hint so the model stays in range.
        meta = field_info.metadata  # list of annotated constraints
        ge = le = None
        for m in meta:
            if hasattr(m, "ge"):
                ge = m.ge
            if hasattr(m, "le"):
                le = m.le
        if ge is not None and le is not None and isinstance(value, (int, float)):
            value = (ge + le) / 2

        example[field_name] = value
    return example


def _clean_ollama_response(data: dict, model_class) -> dict:
    """Remove schema-metadata keys that smaller models echo back verbatim.

    Keeps only keys that are actual fields of the Pydantic model, then
    filters None values out of list[float] / list[int] fields.
    """
    import typing
    valid_fields = set(model_class.model_fields.keys())

    # Drop top-level keys that aren't model fields (e.g. "$defs", "$schema")
    cleaned = {k: v for k, v in data.items() if k in valid_fields}

    # For list fields, filter out None elements so Pydantic doesn't choke
    for field_name, field_info in model_class.model_fields.items():
        if field_name not in cleaned:
            continue
        annotation = field_info.annotation
        origin = getattr(annotation, "__origin__", None)
        args   = getattr(annotation, "__args__", ())

        # Unwrap Optional[list[...]]
        if origin is typing.Union:
            non_none = [a for a in args if a is not type(None)]
            if non_none:
                annotation = non_none[0]
                origin = getattr(annotation, "__origin__", None)
                args   = getattr(annotation, "__args__", ())

        if origin is list and isinstance(cleaned[field_name], list):
            cleaned[field_name] = [x for x in cleaned[field_name] if x is not None]
            continue

        # Coerce float → int when the field expects int (model often returns 234.1)
        eff_annotation = annotation
        eff_origin = origin
        eff_args   = args
        # Unwrap Optional[int]
        if eff_origin is typing.Union:
            non_none = [a for a in eff_args if a is not type(None)]
            if non_none:
                eff_annotation = non_none[0]
        if eff_annotation is int:
            val = cleaned.get(field_name)
            if isinstance(val, float):
                cleaned[field_name] = int(round(val))

        # Clamp numeric scalars to their ge/le bounds so validation passes
        # even when the model returns e.g. 60 for a 0-10 score field.
        meta = field_info.metadata or []
        ge = le = None
        for m in meta:
            if hasattr(m, "ge"):
                ge = m.ge
            if hasattr(m, "le"):
                le = m.le
        val = cleaned.get(field_name)
        if isinstance(val, (int, float)):
            if ge is not None:
                val = max(val, ge)
            if le is not None:
                val = min(val, le)
            cleaned[field_name] = val

    return cleaned


# ── Outbound request pacing ────────────────────────────────────────────────


class _RateLimiter:
    """
    A process-wide sliding-window limiter on outbound requests.

    Retrying after a 429 is reactive: the request is already spent and the
    quota window is already tripped. This paces requests BEFORE they are
    sent, so a scan stays under the ceiling instead of discovering it.

    A sliding window rather than a fixed one: a provider that allows N per
    minute means any 60-second span, so resetting a counter on the minute
    boundary would let 2N through across the seam.

    Buckets are keyed per provider, since the quota is per API key and
    Groq's ceiling has nothing to do with Gemini's.

    SCOPE: one process. Local runs and a warm Vercel instance share a
    bucket; separate instances do not, so this reduces 429s rather than
    making them impossible — the retry path stays as the backstop.
    """

    def __init__(self) -> None:
        self._buckets: dict[str, deque] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str, rpm: int) -> float:
        """
        Block until sending is within budget. Returns seconds waited.

        rpm <= 0 disables the limiter, which is how every provider without
        a per-minute ceiling opts out.
        """
        if rpm <= 0:
            return 0.0

        waited = 0.0
        while True:
            with self._lock:
                bucket = self._buckets.setdefault(key, deque())
                now = time.monotonic()
                while bucket and now - bucket[0] >= 60.0:
                    bucket.popleft()
                if len(bucket) < rpm:
                    bucket.append(now)
                    return waited
                # Sending now would exceed the window; the budget frees up
                # when the oldest request ages out of it.
                sleep_for = 60.0 - (now - bucket[0]) + 0.05
            # Sleep OUTSIDE the lock, or every other thread blocks behind
            # this one instead of proceeding when its own budget allows.
            if waited == 0.0:
                _emit_progress(
                    "info",
                    f"Pacing {key} to {rpm} requests/min — "
                    f"waiting {sleep_for:.0f}s to stay under the free-tier limit",
                )
            time.sleep(sleep_for)
            waited += sleep_for


_RATE_LIMITER = _RateLimiter()


# ── Ollama implementation ───────────────────────────────────────────────────


class _OllamaTextDelta:
    def __init__(self, text: str):
        self.type = "text_delta"
        self.text = text


class _OllamaStreamEvent:
    """
    Mimics Anthropic's content_block_delta event so the orchestrator's
    existing streaming loop works without modification.

    The orchestrator checks:
        event.type == "content_block_delta"
        event.delta.type == "text_delta"
        event.delta.text  → the text chunk
    """
    def __init__(self, text: str):
        self.type = "content_block_delta"
        self.delta = _OllamaTextDelta(text)


class _OllamaStream:
    """
    Context manager that streams from Ollama's /api/chat endpoint
    and yields events compatible with the Anthropic streaming format.
    """
    def __init__(self, model: str, base_url: str, system: str, messages: list, max_tokens: int):
        self.model = model
        self.base_url = base_url
        self.system = system
        self.messages = messages
        self.max_tokens = max_tokens
        self._full_text = ""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __iter__(self):
        msgs = []
        if self.system:
            msgs.append({"role": "system", "content": self.system})
        if self.messages:
            msgs.extend(self.messages)

        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": msgs,
                    "stream": True,
                    "options": {"num_predict": self.max_tokens},
                },
                stream=True,
                timeout=300,
            )
            resp.raise_for_status()
        except requests.exceptions.ConnectionError:
            raise ConnectionError(
                "Lost connection to Ollama during streaming. "
                "Make sure Ollama is running: ollama serve"
            )

        for line in resp.iter_lines():
            if not line:
                continue
            try:
                data = json.loads(line)
                chunk = data.get("message", {}).get("content", "")
                if chunk:
                    self._full_text += chunk
                    yield _OllamaStreamEvent(chunk)
            except json.JSONDecodeError:
                continue


class _OllamaMessages:
    """
    Mimics the anthropic.Anthropic().messages interface for Ollama.
    Provides .parse() and .stream() that the agents and orchestrator call.
    """

    def __init__(self, model: str, base_url: str):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def parse(self, model=None, max_tokens=4096, system=None,
              messages=None, output_format=None, **kwargs):
        """
        Call Ollama and parse the JSON response into a Pydantic model.

        The model= kwarg from agents contains "claude-opus-5-5" — we ignore it
        and always use the Ollama model configured at startup.

        Extra kwargs (thinking, output_config) are silently ignored —
        they're Anthropic-specific and don't apply to Ollama.
        """
        msgs = []

        # Build system prompt, injecting a flat example instead of the raw schema.
        # Smaller models (e.g. llama3.1:8b) echo the $defs structure back when
        # given the full model_json_schema(), producing unusable output.
        system_content = system or ""
        if output_format:
            example = _build_example_json(output_format)
            example_str = json.dumps(example, indent=2)
            system_content += (
                f"\n\n===CRITICAL OUTPUT REQUIREMENT===\n"
                f"You MUST respond with ONLY valid JSON. No markdown code blocks, "
                f"no explanations, no text before or after. "
                f"Your entire response must be a single JSON object with EXACTLY these fields "
                f"(fill in real values — do NOT copy this example verbatim):\n"
                f"{example_str}"
            )

        if system_content:
            msgs.append({"role": "system", "content": system_content})
        if messages:
            msgs.extend(messages)

        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": msgs,
                    "stream": False,
                    "format": "json",          # forces JSON output mode
                    "options": {"num_predict": max_tokens},
                },
                timeout=180,
            )
            resp.raise_for_status()
        except requests.exceptions.ConnectionError:
            raise ConnectionError(
                "Cannot connect to Ollama. Make sure it is running: ollama serve"
            )

        content = resp.json()["message"]["content"]

        if output_format:
            try:
                # Strip markdown code fences if model added them anyway
                text = content.strip()
                if text.startswith("```"):
                    text = text.split("```", 2)[1]
                    if text.startswith("json"):
                        text = text[4:]
                    text = text.strip()
                if text.endswith("```"):
                    text = text[:-3].strip()

                data = json.loads(text)
                # Smaller Ollama models sometimes echo schema $defs as top-level
                # keys. Strip any non-field metadata before validating.
                data = _clean_ollama_response(data, output_format)
                parsed = output_format.model_validate(data)
                return _ParseResult(parsed)
            except Exception as e:
                raise ValueError(
                    f"Ollama response could not be parsed as {output_format.__name__}: {e}\n"
                    f"Raw response (first 300 chars): {content[:300]}"
                )

        return _ParseResult(content)

    def stream(self, model=None, max_tokens=8192, system=None,
               messages=None, **kwargs):
        """
        Return an _OllamaStream context manager.
        Extra kwargs (thinking, output_config) are silently ignored.
        """
        return _OllamaStream(
            model=self.model,
            base_url=self.base_url,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
        )


# ── Groq implementation ────────────────────────────────────────────────────


class _GroqMessages:
    """
    Mimics the anthropic.Anthropic().messages interface for Groq API.
    Provides .parse() and .stream() that the agents and orchestrator call.

    Groq is OpenAI-API-compatible. We use json_object response_format
    (same pattern as Ollama) — inject schema in system prompt, parse manually.

    ERROR HANDLING:
      Groq raises typed exceptions (groq.RateLimitError, groq.AuthenticationError,
      groq.APIError, etc.). We catch them explicitly and either retry (rate limit)
      or re-raise with a clear user-facing message (auth, server errors).

    TOKEN CAP:
      Groq free tier: 6,000 output tokens/minute across all calls.
      3 parallel agents × large max_tokens would blow past that instantly.
      We cap at GROQ_MAX_OUTPUT_TOKENS (2048) so all three agents fit
      within the per-minute budget. The responses are already short by design.
    """

    GROQ_MAX_OUTPUT_TOKENS = 2048   # hard cap for Groq free tier
    GROQ_MAX_RETRIES = 3
    GROQ_RETRY_WAIT = 20            # seconds between rate-limit retries
    # Stock analysis needs structured, consistent numeric output (scores, verdicts).
    # Groq defaults to temperature=1.0 which produces wildly different values per run.
    GROQ_TEMPERATURE = 0.1
    GROQ_SEED = 42                  # reproducibility — same input gives same output
    # Gemini's OpenAI-compatible layer rejects `seed`; subclasses turn it off.
    SUPPORTS_SEED = True
    PROVIDER_LABEL = "Groq"
    # Requests per minute to hold this provider to before sending. 0
    # disables pacing, which is right for anything without a per-minute
    # ceiling. Groq meters output TOKENS per minute, not requests, and is
    # already capped by GROQ_MAX_OUTPUT_TOKENS, so it opts out here.
    MAX_RPM = 0
    RPM_ENV_VAR = ""

    def _rpm(self) -> int:
        """
        Effective requests-per-minute budget.

        The environment variable wins so a paid tier is not throttled to
        free-tier speed, and so the ceiling can be corrected without a
        code change when the provider revises it.
        """
        raw = os.environ.get(self.RPM_ENV_VAR, "") if self.RPM_ENV_VAR else ""
        if raw.strip():
            try:
                return int(raw)
            except ValueError:
                pass
        return self.MAX_RPM

    def _pace(self) -> None:
        """Block until sending is within this provider's request budget."""
        _RATE_LIMITER.acquire(self.PROVIDER_LABEL, self._rpm())

    def __init__(self, client, model: str):
        self._client = client
        self.model = model

    @staticmethod
    def _wrap_groq_error(exc: Exception) -> Exception:
        """Convert a Groq SDK exception into a clear, user-facing message."""
        name = type(exc).__name__
        msg  = str(exc)
        if "AuthenticationError" in name or "401" in msg:
            return ValueError(
                "Groq rejected the API key (401 Unauthorized).\n"
                "The key was found in .env but Groq says it's invalid or revoked.\n"
                "→ Double-check the key at https://console.groq.com/keys\n"
                "→ Make sure you copied the full key (starts with 'gsk_')\n"
                "→ Restart Streamlit after editing .env so the new key is loaded"
            )
        if "RateLimitError" in name or "429" in msg:
            return ConnectionError(
                "Groq free-tier rate limit reached (6,000 output tokens/min).\n"
                "Wait 60 seconds, then try again — or switch to Anthropic API for no rate limits."
            )
        if "NotFoundError" in name or "404" in msg:
            return ValueError(
                f"Groq model not found. Check the model name in the dropdown.\n"
                f"Error: {msg}"
            )
        if "APIConnectionError" in name or "APITimeoutError" in name:
            return ConnectionError(f"Cannot reach Groq API: {msg}")
        return exc  # any other error, pass through as-is

    MIN_OUTPUT_TOKENS = 0   # reasoning models need headroom; see _LocalMessages

    def _response_format(self, output_format) -> dict | None:
        """
        The response_format this backend understands.

        Overridable because the "OpenAI-compatible" dialect is not
        uniform: Groq takes json_object, LM Studio rejects it and
        requires json_schema or text.
        """
        return {"type": "json_object"}

    # A 429 that carries no hint waits this long at most, so a scan
    # cannot stall indefinitely on a daily-quota error it cannot clear.
    MAX_RETRY_WAIT = 65

    @staticmethod
    def _suggested_wait(exc: Exception) -> int | None:
        """
        The retry delay the provider asked for, in seconds.

        Gemini returns `retry_delay { seconds: N }` and Groq a
        `try again in Xs` phrase. Both are authoritative about a quota
        window we can only guess at from outside.
        """
        import re
        msg = str(exc)
        for pattern in (r"retry_?[dD]elay[^0-9]{0,20}(\d+)",
                        r"try again in ([0-9.]+)s"):
            m = re.search(pattern, msg)
            if m:
                try:
                    return max(1, int(float(m.group(1))) + 1)
                except ValueError:
                    pass
        return None

    def _call_with_retry(self, msgs: list, max_tokens: int, use_json_mode: bool,
                         output_format=None) -> object:
        """Call the API with automatic retry on rate-limit errors."""
        import time
        effective_tokens = max(
            min(max_tokens, self.GROQ_MAX_OUTPUT_TOKENS), self.MIN_OUTPUT_TOKENS
        )
        kwargs = dict(
            model=self.model,
            messages=msgs,
            max_tokens=effective_tokens,
            temperature=self.GROQ_TEMPERATURE,
        )
        if self.SUPPORTS_SEED:
            kwargs["seed"] = self.GROQ_SEED
        if use_json_mode:
            rf = self._response_format(output_format)
            if rf is not None:
                kwargs["response_format"] = rf

        last_exc = None
        for attempt in range(self.GROQ_MAX_RETRIES):
            try:
                self._pace()
                return self._client.chat.completions.create(**kwargs)
            except Exception as exc:
                last_exc = exc
                name = type(exc).__name__
                is_rate_limit = "RateLimitError" in name or "429" in str(exc)
                if is_rate_limit and attempt < self.GROQ_MAX_RETRIES - 1:
                    wait = min(
                        self._suggested_wait(exc) or self.GROQ_RETRY_WAIT * (attempt + 1),
                        self.MAX_RETRY_WAIT,
                    )
                    _emit_progress(
                        "rate_limit",
                        f"{self.PROVIDER_LABEL} rate limit — waiting {wait}s "
                        f"before retry ({attempt + 1}/{self.GROQ_MAX_RETRIES})",
                    )
                    time.sleep(wait)
                    continue
                # Out of retries or non-rate-limit error
                wrapped = self._wrap_groq_error(exc)
                _emit_progress(
                    "rate_limit" if is_rate_limit else "error",
                    f"{self.PROVIDER_LABEL} call failed: {wrapped}",
                )
                raise wrapped from exc
        raise self._wrap_groq_error(last_exc) from last_exc

    def parse(self, model=None, max_tokens=4096, system=None,
              messages=None, output_format=None, **kwargs):
        """
        Call Groq and parse the JSON response into a Pydantic model.

        model= from agents is a Claude model name — ignored, we use self.model.
        Anthropic-specific kwargs (thinking, output_config) are silently ignored.
        """
        msgs = []

        system_content = system or ""
        if isinstance(system_content, list):
            # Unwrap cache_control blocks (passed by TrackedMessages for Anthropic)
            system_content = " ".join(
                b.get("text", "") if isinstance(b, dict) else str(b)
                for b in system_content
            )

        if output_format:
            example = _build_example_json(output_format)
            example_str = json.dumps(example, indent=2)
            system_content += (
                f"\n\n===CRITICAL OUTPUT REQUIREMENT===\n"
                f"You MUST respond with ONLY valid JSON. No markdown code blocks, "
                f"no explanations, no text before or after. "
                f"Your entire response must be a single JSON object with EXACTLY these fields "
                f"(fill in real values — do NOT copy this example verbatim):\n"
                f"{example_str}"
            )

        if system_content:
            msgs.append({"role": "system", "content": system_content})
        if messages:
            msgs.extend(messages)

        response = self._call_with_retry(
            msgs=msgs,
            max_tokens=max_tokens,
            use_json_mode=(output_format is not None),
            output_format=output_format,
        )
        message = response.choices[0].message
        content = message.content or ""

        # Reasoning models put their chain of thought in reasoning_content
        # and, when truncated, leave content empty. The answer is often
        # still in there, so look before giving up.
        if not content.strip():
            reasoning = (
                getattr(message, "reasoning_content", None)
                or getattr(message, "reasoning", None)
                or ""
            )
            if reasoning and "{" in reasoning:
                content = reasoning[reasoning.index("{"):]

        if output_format:
            try:
                text = content.strip()
                if text.startswith("```"):
                    text = text.split("```", 2)[1]
                    if text.startswith("json"):
                        text = text[4:]
                    text = text.strip()
                if text.endswith("```"):
                    text = text[:-3].strip()
                data = json.loads(text)
                data = _clean_ollama_response(data, output_format)
                parsed = output_format.model_validate(data)
                return _ParseResult(parsed)
            except (json.JSONDecodeError, Exception) as e:
                raise ValueError(
                    f"Groq response could not be parsed as {output_format.__name__}: {e}\n"
                    f"Raw response (first 400 chars): {content[:400]}"
                ) from e

        return _ParseResult(content)

    def stream(self, model=None, max_tokens=8192, system=None,
               messages=None, **kwargs):
        """
        Return a _GroqStream context manager.
        Anthropic-specific kwargs (thinking, output_config) are silently ignored.
        """
        return _GroqStream(
            client=self._client,
            model=self.model,
            system=system,
            messages=messages,
            max_tokens=min(max_tokens, self.GROQ_MAX_OUTPUT_TOKENS),
            owner=self,
        )


class _GroqStream:
    """
    Context manager that streams from Groq's chat completions endpoint
    and yields events compatible with the Anthropic streaming format.
    Includes proper error wrapping so Groq SDK exceptions surface cleanly.
    """

    def __init__(self, client, model: str, system, messages: list, max_tokens: int,
                 owner=None):
        self._client = client
        self.model = model
        self.system = system
        self.messages = messages
        self.max_tokens = max_tokens
        self._full_text = ""
        # The adapter that opened this stream. Its settings — seed support,
        # request budget, error wording — differ per provider, and this
        # class used to read them off _GroqMessages directly, so a Gemini
        # synthesis stream was sent Groq's `seed` (which Gemini's
        # compatibility layer rejects) and reported Groq's error text.
        self._owner = owner or _GroqMessages

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __iter__(self):
        msgs = []
        # Handle system as string or list (cache_control blocks from Anthropic path)
        if self.system:
            if isinstance(self.system, list):
                system_text = " ".join(
                    b.get("text", "") if isinstance(b, dict) else str(b)
                    for b in self.system
                )
            else:
                system_text = self.system
            if system_text:
                msgs.append({"role": "system", "content": system_text})
        if self.messages:
            msgs.extend(self.messages)

        owner = self._owner
        kwargs = dict(
            model=self.model,
            messages=msgs,
            max_tokens=self.max_tokens,
            temperature=owner.GROQ_TEMPERATURE,
            stream=True,
        )
        if owner.SUPPORTS_SEED:
            kwargs["seed"] = owner.GROQ_SEED

        try:
            # Synthesis streams instead of going through _call_with_retry,
            # so it spends from the same request budget or it slips the
            # limiter — it is a fourth request per ticker.
            if hasattr(owner, "_pace"):
                owner._pace()
            stream = self._client.chat.completions.create(**kwargs)
            for chunk in stream:
                delta = chunk.choices[0].delta
                content = (delta.content or "") if delta else ""
                if content:
                    self._full_text += content
                    yield _OllamaStreamEvent(content)
        except Exception as exc:
            raise owner._wrap_groq_error(exc) from exc


# ── Client classes ─────────────────────────────────────────────────────────


class _GeminiMessages(_GroqMessages):
    """
    Gemini through its OpenAI-compatible endpoint.

    The call shape is identical to Groq's — chat.completions.create with
    JSON mode — so the Groq adapter is reused rather than duplicated.
    Only the limits and the error wording differ:

      - No `seed`: Gemini's compatibility layer rejects the parameter.
      - A much higher output cap: the 2048 ceiling exists for Groq's
        6k-tokens/minute free tier, which does not apply here.
    """

    GROQ_MAX_OUTPUT_TOKENS = 8192
    GROQ_RETRY_WAIT = 10
    SUPPORTS_SEED = False
    PROVIDER_LABEL = "Gemini"

    # Free-tier requests per minute, per model. An analysis spends FOUR
    # requests per ticker (3 agents + synthesis), so a 23-ticker scan is
    # ~92 requests — far past any of these without pacing.
    #
    # These are the documented free-tier ceilings, which Google revises;
    # GEMINI_MAX_RPM overrides them without a code change, and a paid tier
    # should set it high or to 0 to disable pacing entirely.
    _MODEL_RPM = {
        "gemini-3.8-flash": 10,
        "gemini-3.5-flash-lite": 15,
        "gemini-2.5-pro": 5,
        "gemini-2.5-flash": 10,
    }
    # An unrecognised model gets the most conservative ceiling rather than
    # none: being slower than necessary is recoverable, being rate-limited
    # halfway through a scan is what this exists to prevent.
    MAX_RPM = 5
    RPM_ENV_VAR = "GEMINI_MAX_RPM"

    def _rpm(self) -> int:
        raw = os.environ.get(self.RPM_ENV_VAR, "")
        if raw.strip():
            try:
                return int(raw)
            except ValueError:
                pass
        model = (self.model or "").lower()
        # Longest prefix first, so "gemini-2.5-flash-lite" cannot match a
        # shorter, more permissive entry by accident.
        for name in sorted(self._MODEL_RPM, key=len, reverse=True):
            if model.startswith(name):
                return self._MODEL_RPM[name]
        return self.MAX_RPM

    @staticmethod
    def _wrap_groq_error(exc: Exception) -> Exception:
        name = type(exc).__name__
        msg = str(exc)
        if "AuthenticationError" in name or "401" in msg or "API_KEY_INVALID" in msg:
            return ValueError(
                "Google rejected the Gemini API key.\n"
                "→ Check it at https://aistudio.google.com/apikey\n"
                "→ Make sure the Generative Language API is enabled for that project"
            )
        if "RateLimitError" in name or "429" in msg:
            return ConnectionError(
                "Gemini rate limit reached. Wait a minute and try again, "
                "or switch provider."
            )
        if "NotFoundError" in name or "404" in msg:
            return ValueError(f"Gemini model not found — check the model name.\n{msg}")
        if "APIConnectionError" in name or "APITimeoutError" in name:
            return ConnectionError(f"Cannot reach the Gemini API: {msg}")
        return exc


class _LocalMessages(_GeminiMessages):
    """
    A self-hosted OpenAI-compatible server (Bionic, LM Studio,
    llama.cpp, vLLM, Ollama's /v1 endpoint).

    Inherits the Gemini adapter because the constraints match: no seed,
    and JSON mode via response_format. Retries are short — a local
    server that is down fails immediately rather than being rate-limited,
    so waiting is pointless.
    """

    # Reasoning models (Qwen 3.5, DeepSeek-R1 and friends) emit their
    # chain of thought into the token budget BEFORE answering. With the
    # 4096 that suits a non-reasoning model, Qwen 3.5 spent every token
    # thinking, returned finish_reason="length" and an EMPTY content
    # field. The floor guarantees room to think and still answer.
    GROQ_MAX_OUTPUT_TOKENS = 16384
    MIN_OUTPUT_TOKENS = 6000
    GROQ_MAX_RETRIES = 2
    GROQ_RETRY_WAIT = 3
    # Your own machine has no per-minute quota — pacing it would only make
    # local runs slower for no reason.
    MAX_RPM = 0
    RPM_ENV_VAR = "LOCAL_MAX_RPM"
    PROVIDER_LABEL = "Local"

    def _response_format(self, output_format) -> dict | None:
        """
        LM Studio rejects json_object outright — it wants json_schema or
        text. json_schema is the better option anyway: it constrains
        generation to the shape instead of merely asking for JSON, which
        matters far more for a 9B model than for a frontier one.

        Falls back to plain text when no schema is available; parse()
        already injects the shape into the system prompt and extracts the
        JSON itself, so that path still works.
        """
        if output_format is None:
            return {"type": "text"}
        try:
            schema = output_format.model_json_schema()
        except Exception:
            return {"type": "text"}
        return {
            "type": "json_schema",
            "json_schema": {
                "name": getattr(output_format, "__name__", "response"),
                "strict": True,
                "schema": schema,
            },
        }

    @staticmethod
    def _wrap_groq_error(exc: Exception) -> Exception:
        name = type(exc).__name__
        msg = str(exc)
        if "APIConnectionError" in name or "APITimeoutError" in name or "Connection" in name:
            return ConnectionError(
                "Could not reach the local model server.\n"
                "→ Is the app running and its server switched on?\n"
                "→ Check the base URL on the Account page\n"
                "→ A server on your own device is NOT reachable from the "
                "deployed app — run Streamlit locally, or expose it with a "
                "tunnel and use that public URL"
            )
        if "NotFoundError" in name or "404" in msg:
            return ValueError(
                f"The server did not recognise that model name.\n{msg}"
            )
        if "AuthenticationError" in name or "401" in msg:
            return ValueError("The local server rejected the API key.")
        return exc


class LocalLLMClient:
    """
    Any OpenAI-compatible endpoint you host yourself.

    Deliberately generic rather than named for one app: Bionic, LM
    Studio, llama.cpp's server, vLLM and Ollama all speak the same
    /v1/chat/completions dialect, so one client covers them.

    base_url should include /v1 — e.g. http://localhost:1234/v1
    """

    def __init__(
        self,
        model: str = "qwen3.5",
        base_url: str | None = None,
        api_key: str | None = None,
    ):
        from openai import OpenAI

        base_url = (base_url or os.environ.get("LOCAL_LLM_BASE_URL") or "").strip()
        if not base_url:
            raise ValueError(
                "No local model endpoint configured.\n"
                "Set it on the Account page, e.g. http://localhost:1234/v1"
            )
        if not base_url.rstrip("/").endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"

        self.model = model
        self._base_url = base_url
        # Most local servers ignore the key but the SDK requires one.
        self._client = OpenAI(
            api_key=api_key or "not-needed",
            base_url=base_url,
            timeout=120.0,
        )
        self.messages = _LocalMessages(self._client, model)

    def get_model_name(self) -> str:
        return f"Local / {self.model}"


class GeminiLLMClient:
    """
    Google Gemini via the OpenAI-compatible endpoint.

    Uses that endpoint rather than google-genai so the existing
    OpenAI-shaped adapter works unchanged — one code path to maintain
    instead of a second bespoke translation layer.
    """

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

    def __init__(self, model: str = "gemini-3.8-flash", api_key: str | None = None):
        from openai import OpenAI

        api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get(
            "GOOGLE_API_KEY"
        )
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is not set.\n"
                "Get a free key at https://aistudio.google.com/apikey, then add it "
                "on the Account page or to .env as GEMINI_API_KEY=..."
            )
        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=self.BASE_URL)
        self.messages = _GeminiMessages(self._client, model)

    def get_model_name(self) -> str:
        return f"Gemini / {self.model}"


class GroqLLMClient:
    """
    FREE cloud LLM client backed by Groq API.

    WHY GROQ?
      - Completely free tier (14,400 requests/day)
      - No installation, no downloads, no local GPU required
      - Uses openai/gpt-oss-120b (open weights) by default
      - Blazing fast inference (custom LPU hardware)
      - OpenAI-compatible API

    SETUP (one-time, 2 minutes):
      1. Sign up at https://console.groq.com/ (free, no credit card)
      2. Create an API key in the console
      3. Add to .env:  GROQ_API_KEY=your-key-here

    Good Groq models for financial analysis:
      openai/gpt-oss-120b   — best quality (default)
      openai/gpt-oss-20b    — faster, lower quality
    """

    def __init__(self, model: str = "openai/gpt-oss-120b", api_key: str | None = None):
        from groq import Groq
        api_key = api_key or os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is not set in .env.\n"
                "Get a free key at: https://console.groq.com/keys\n"
                "Add this line to your .env file:  GROQ_API_KEY=gsk_your-key-here\n"
                "Then restart Streamlit."
            )
        self.model = model
        self._client = Groq(api_key=api_key)
        self.messages = _GroqMessages(self._client, model)

    def get_model_name(self) -> str:
        return f"Groq / {self.model}"


class OllamaLLMClient:
    """
    Free, local LLM client backed by Ollama.

    Requirements:
      - Ollama installed (https://ollama.ai)
      - A model pulled: ollama pull llama3.2
      - Ollama running: ollama serve  (or auto-started)

    Good free models to try:
      llama3.2        — recommended (3.8B, fast, good quality)
      llama3.1:8b     — larger, better reasoning
      mistral         — good at structured JSON output
      qwen2.5:7b      — strong on financial text
    """

    def __init__(self, model: str = "llama3.2", base_url: str = "http://localhost:11434"):
        self.model = model
        self._base_url = base_url
        self.messages = _OllamaMessages(model, base_url)

    def get_model_name(self) -> str:
        return f"Ollama / {self.model}"


class AnthropicLLMClient:
    """
    Paid Claude API client backed by Anthropic.
    Wraps .messages with TrackedMessages so every parse() / stream() call
    is automatically recorded in cost_tracker.tracker.
    """

    def __init__(self, api_key: str | None = None):
        import anthropic
        from cost_tracker import TrackedMessages, tracker as _tracker
        # An explicit key beats the environment. Vercel runs several
        # invocations inside one process, so mutating os.environ per
        # request would let one user's key leak into another's run.
        self._client = (
            anthropic.Anthropic(api_key=api_key) if api_key
            else anthropic.Anthropic()
        )
        # Wrap the real messages interface with cost tracking
        self.messages = TrackedMessages(self._client.messages, _tracker)

    def get_model_name(self) -> str:
        return "claude-opus-5-5"


# ── Factory ────────────────────────────────────────────────────────────────


def probe_local_models(
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 4.0,
) -> tuple[list[str], str]:
    """
    Ask a self-hosted server which models it currently serves.

    Every OpenAI-compatible app — Bionic, LM Studio, llama.cpp's server,
    vLLM, Ollama's /v1 — implements GET /v1/models, so one request covers
    all of them. That beats asking the user to type an id that has to
    match the server's spelling exactly.

    Returns (models, error). The error is a message fit to show, not a
    stack trace, and is empty on success — a reachable server with
    nothing loaded returns ([], "") rather than a fabricated failure.
    """
    url = (base_url or os.environ.get("LOCAL_LLM_BASE_URL") or "").strip().rstrip("/")
    if not url:
        return [], "No local model endpoint configured."
    if not url.endswith("/v1"):
        url += "/v1"

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        resp = requests.get(f"{url}/models", timeout=timeout, headers=headers)
        resp.raise_for_status()
        data = resp.json().get("data", [])
    except requests.exceptions.ConnectionError:
        return [], f"Could not reach {url} — is the app running with its server on?"
    except requests.exceptions.Timeout:
        return [], f"{url} did not answer within {timeout:g}s."
    except Exception as e:
        return [], f"{url} returned an unusable response: {e}"

    ids = sorted({
        str(m.get("id", "")).strip()
        for m in data
        if isinstance(m, dict) and str(m.get("id", "")).strip()
    })
    # Embedding and reranking models sit in the same list but cannot do
    # chat completions, so offering them only produces a puzzling failure
    # at analysis time.
    return [i for i in ids if "embed" not in i.lower() and "rerank" not in i.lower()], ""


def get_available_local_models(
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: float = 4.0,
) -> list[str]:
    """Model ids the self-hosted endpoint offers; [] if it cannot be read."""
    return probe_local_models(base_url, api_key, timeout)[0]


def get_available_ollama_models(base_url: str = "http://localhost:11434") -> list[str]:
    """
    Return a list of model names currently pulled in Ollama.
    Returns an empty list if Ollama is not reachable.
    """
    try:
        resp = requests.get(f"{base_url}/api/tags", timeout=5)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        return [m["name"] for m in models]
    except Exception:
        return []


def create_llm_client(
    provider: str,
    model: str = None,
    api_key: str | None = None,
    base_url: str | None = None,
):
    """
    Create the appropriate LLM client.

    Args:
        provider:  "api"    → Anthropic Claude (requires ANTHROPIC_API_KEY, paid)
                   "groq"   → Groq cloud API   (requires GROQ_API_KEY, FREE)
                   "gemini" → Google Gemini    (requires GEMINI_API_KEY, free tier)
                   "local"  → any OpenAI-compatible server you host
                              (Bionic, LM Studio, llama.cpp, vLLM)
                   "ollama" → Local Ollama     (requires Ollama running, FREE)
        model:     Override model name for Ollama or Groq
                   Ollama default: "llama3.2"
                   Groq default:   "openai/gpt-oss-120b"
        api_key:   Use this key instead of the environment's. Passed
                   explicitly rather than via os.environ because several
                   requests share one process on Vercel, and a global
                   mutation would leak keys between users.

    Returns:
        A client object with .messages.parse(), .messages.stream(), .get_model_name()
    """
    if provider == "api":
        return AnthropicLLMClient(api_key=api_key)

    if provider == "groq":
        groq_model = model or "openai/gpt-oss-120b"
        return GroqLLMClient(model=groq_model, api_key=api_key)

    if provider == "gemini":
        return GeminiLLMClient(model=model or "gemini-3.8-flash", api_key=api_key)

    if provider == "local":
        return LocalLLMClient(
            model=model or "qwen3.5", base_url=base_url, api_key=api_key
        )

    if provider == "ollama":
        ollama_model = model or "llama3.2"

        # ── Connectivity check ──────────────────────────────────────
        try:
            requests.get("http://localhost:11434/api/version", timeout=5).raise_for_status()
        except requests.exceptions.ConnectionError:
            raise ConnectionError(
                "Ollama is not running. Start it with: ollama serve"
            )
        except Exception as e:
            raise ConnectionError(f"Ollama connectivity check failed: {e}")

        # ── Model availability check — show actual list on failure ──
        available = get_available_ollama_models()
        if available and ollama_model not in available:
            available_str = ", ".join(available)
            raise ValueError(
                f"Ollama model '{ollama_model}' is not pulled.\n"
                f"Available models: {available_str}\n"
                f"To pull it run: ollama pull {ollama_model}"
            )

        return OllamaLLMClient(model=ollama_model)

    raise ValueError(f"Unknown LLM provider: '{provider}'. Use 'api', 'groq', or 'ollama'.")
