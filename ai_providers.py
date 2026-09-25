"""
The one place the app talks to a language model.

The call sites (`fir_extraction`, `ingestion`, `call_transcription`,
`ai_assistant`) pass a prompt and an optional schema. None of them imports a
vendor SDK, reads an environment variable or names a model, so CSV ingestion
works with no AI package installed at all.

The key is session-only. `set_credentials()` holds it in module state for the
life of the process and nothing writes it to disk, so it cannot leak through a
backup or an archive of `data/`. The provider's environment variable is still
read when set, so an exported `GEMINI_API_KEY` configures the app as before
and the dialog reports where the key came from. Provider and model choice are
persisted in `data/ai_settings.json`; neither is secret.

OpenAI and Anthropic are a single JSON POST each, so both go over `urllib`
from the standard library and need nothing installed. Their SDKs add
streaming, retries and typed responses, none of which this app uses. Gemini
keeps its SDK path when `google.genai` is importable, which is the path FIR
extraction has always used, and falls back to the REST implementation below
when the package is absent.

Callers pass a plain JSON-Schema dict rather than a vendor schema object, so
one schema serves every provider. Gemini enforces it (`response_schema`),
OpenAI is asked for JSON-object mode, and Anthropic has neither, so it relies
on the "Return ONLY the JSON object" instruction the prompts already carry.
The reply then goes through `parse_json_response()` in all three cases,
because a markdown fence around otherwise valid JSON is common enough that it
cannot be treated as a failure.
"""

import base64
import json
import os
import urllib.error
import urllib.request

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
# Adding a provider is one entry here plus, if its wire format differs from the
# three below, one `_call_*` function. `kind` selects that function, so an
# OpenAI-compatible endpoint (Groq, OpenRouter, a local Ollama) is a new entry
# with kind="openai" and a different base_url, with no new code.


class ProviderSpec:
    def __init__(self, key, label, kind, base_url, models, env_vars,
                 key_url="", supports_images=True, supports_pdf=True,
                 supports_audio=False, pip_hint=None, notes=""):
        self.key = key
        self.label = label
        self.kind = kind
        self.base_url = base_url
        self.models = tuple(models)
        self.env_vars = tuple(env_vars)
        self.key_url = key_url
        self.supports_images = supports_images
        self.supports_pdf = supports_pdf
        # Audio support is declared here rather than discovered at call time,
        # exactly like supports_pdf: Gemini takes an audio part in the same
        # request shape as an image, OpenAI needs a separate endpoint
        # (Whisper), and Anthropic accepts no audio. Declaring it lets
        # generate() refuse before sending a request the endpoint would
        # reject.
        self.supports_audio = supports_audio
        self.pip_hint = pip_hint
        self.notes = notes

    @property
    def default_model(self):
        return self.models[0]


# Model names churn faster than this file will be edited, so every list below
# is a starting point rather than a whitelist: the settings dialog's model box
# is editable and any string typed into it is sent through as-is. A model the
# key cannot reach fails at call time with the vendor's own message.
PROVIDERS = {
    "gemini": ProviderSpec(
        key="gemini",
        label="Google Gemini",
        kind="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        models=("gemini-3.6-flash", "gemini-2.5-flash"),
        env_vars=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        key_url="https://aistudio.google.com/apikey",
        supports_images=True,
        supports_pdf=True,
        supports_audio=True,
        notes="Reads PDFs and audio natively. Used by default; the FIR "
              "extraction and call-transcription prompts were written "
              "against it.",
    ),
    "openai": ProviderSpec(
        key="openai",
        label="OpenAI",
        kind="openai",
        base_url="https://api.openai.com/v1",
        models=("gpt-4.1", "gpt-4o", "gpt-4o-mini"),
        env_vars=("OPENAI_API_KEY",),
        key_url="https://platform.openai.com/api-keys",
        supports_images=True,
        supports_pdf=False,
        notes="Chat Completions cannot take a PDF directly — scan an FIR to "
              "an image, or use Gemini/Anthropic for PDF extraction.",
    ),
    "anthropic": ProviderSpec(
        key="anthropic",
        label="Anthropic Claude",
        kind="anthropic",
        base_url="https://api.anthropic.com/v1",
        models=("claude-sonnet-5", "claude-opus-5", "claude-haiku-4-5-20251001"),
        env_vars=("ANTHROPIC_API_KEY",),
        key_url="https://console.anthropic.com/settings/keys",
        supports_images=True,
        supports_pdf=True,
    ),
    "openai_compatible": ProviderSpec(
        key="openai_compatible",
        label="OpenAI-compatible endpoint",
        kind="openai",
        base_url="http://localhost:11434/v1",
        models=("llama3.1", "qwen2.5", "mistral"),
        env_vars=("OPENAI_COMPATIBLE_API_KEY",),
        supports_images=False,
        supports_pdf=False,
        notes="For Ollama, LM Studio, Groq or OpenRouter. Set the base URL to "
              "the server's /v1 root. Local servers usually ignore the key.",
    ),
}

PROVIDER_ORDER = ("gemini", "openai", "anthropic", "openai_compatible")

ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_TIMEOUT = 90
VISION_TIMEOUT = 180
# A call recording is minutes of audio rather than one page: the model is
# slower to first token and the transcript itself is long.
AUDIO_TIMEOUT = 600

SETTINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "ai_settings.json"
)


# ---------------------------------------------------------------------------
# Session state: the key lives here and only here
# ---------------------------------------------------------------------------

_state = {
    "provider": "gemini",
    "model": PROVIDERS["gemini"].default_model,
    "base_url": None,      # overrides the spec's, for openai_compatible
    "key": None,           # session only, never written to disk
    "key_source": None,    # "session" | "environment" | None
}


def spec(provider_key=None):
    return PROVIDERS.get(provider_key or _state["provider"], PROVIDERS["gemini"])


def env_key_for(provider_key):
    """The key this provider would pick up from the environment, if any."""
    for name in spec(provider_key).env_vars:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip(), name
    return None, None


def set_credentials(provider_key, model, api_key=None, base_url=None):
    """Point the app at a provider for the rest of this session.

    `api_key=None` falls back to the environment, so an exported
    GEMINI_API_KEY configures the app without the settings dialog being
    opened.
    """
    if provider_key not in PROVIDERS:
        raise ValueError(f"Unknown provider: {provider_key}")
    _state["provider"] = provider_key
    _state["model"] = (model or "").strip() or PROVIDERS[provider_key].default_model
    _state["base_url"] = (base_url or "").strip() or None

    key = (api_key or "").strip()
    if key:
        _state["key"], _state["key_source"] = key, "session"
    else:
        env_value, _name = env_key_for(provider_key)
        _state["key"] = env_value
        _state["key_source"] = "environment" if env_value else None


def clear_key():
    """Forget the key without changing the provider: the 'lock' action."""
    env_value, _name = env_key_for(_state["provider"])
    _state["key"] = env_value
    _state["key_source"] = "environment" if env_value else None


def active():
    """A snapshot for the UI. Never includes the key itself."""
    current = spec()
    env_value, env_name = env_key_for(_state["provider"])
    return {
        "provider": _state["provider"],
        "label": current.label,
        "model": _state["model"],
        "base_url": _state["base_url"] or current.base_url,
        "configured": bool(_state["key"]) or current.key == "openai_compatible",
        "key_source": _state["key_source"],
        "env_var": env_name or (current.env_vars[0] if current.env_vars else ""),
        "env_present": bool(env_value),
        "supports_pdf": current.supports_pdf,
        "supports_images": current.supports_images,
        "supports_audio": current.supports_audio,
    }


def status_text():
    """One short line for the status bar."""
    info = active()
    if not info["configured"]:
        return "AI not configured"
    suffix = " (env)" if info["key_source"] == "environment" else ""
    return f"{info['label']} · {info['model']}{suffix}"


def is_ready():
    info = active()
    return bool(info["configured"])


def require_ready():
    """Raise an error naming the dialog that fixes it.

    Every AI entry point calls this first, so a missing key reports the dialog
    to open rather than a traceback about an unset environment variable.
    """
    if is_ready():
        return
    current = spec()
    raise RuntimeError(
        f"No API key set for {current.label}.\n\n"
        f"Open Tools -> AI Provider and Key (Ctrl+Shift+K) and paste a key, or "
        f"set {current.env_vars[0]} before launching.\n"
        f"The key is held for this session only and is never written to disk."
    )


def mask(text):
    """Strip the key out of anything on its way to a message box or a log.

    A failed request can echo its own URL or headers, which is the one
    remaining route by which a session-only key reaches the screen, so every
    error string raised by this module passes through here first.
    """
    text = str(text)
    key = _state.get("key")
    if key and len(key) > 8:
        text = text.replace(key, key[:4] + "…" + key[-2:])
    elif key:
        text = text.replace(key, "…")
    return text


# ---------------------------------------------------------------------------
# Preferences: provider and model only. Never the key.
# ---------------------------------------------------------------------------

def load_preferences():
    """Restore the provider/model choice and pick up any environment key."""
    data = {}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        pass

    provider = data.get("provider") if data.get("provider") in PROVIDERS else "gemini"
    set_credentials(
        provider,
        data.get("model") or PROVIDERS[provider].default_model,
        api_key=None,                       # environment or nothing
        base_url=data.get("base_url"),
    )
    return active()


def save_preferences():
    """Atomic write, matching persistence.py. Contains no secret."""
    payload = {
        "provider": _state["provider"],
        "model": _state["model"],
        "base_url": _state["base_url"],
    }
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        tmp_path = SETTINGS_FILE + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, SETTINGS_FILE)
    except OSError:
        pass  # an unwritable settings file must not fail a call


# ---------------------------------------------------------------------------
# The call
# ---------------------------------------------------------------------------

def generate(prompt, json_schema=None, temperature=0.2, attachment=None,
             max_tokens=8192):
    """Send one prompt and return the model's text.

    `attachment` is `(bytes, mime_type)` for the FIR-document path.
    `json_schema` is a plain JSON-Schema dict; how strictly it is enforced
    depends on the provider (see the module docstring).
    """
    require_ready()
    current = spec()

    if attachment is not None:
        _data, mime = attachment
        if mime.startswith("audio/") and not current.supports_audio:
            raise RuntimeError(
                f"{current.label} cannot take an audio recording. "
                f"Switch to Gemini (Tools -> AI Provider and Key) to "
                f"transcribe call recordings."
            )
        if mime == "application/pdf" and not current.supports_pdf:
            raise RuntimeError(
                f"{current.label} cannot read PDF files directly. "
                f"Convert the FIR to an image (.png/.jpg), or switch to a "
                f"provider that reads PDFs (Gemini, Anthropic)."
            )
        if not mime.startswith("audio/") and not current.supports_images:
            raise RuntimeError(
                f"{current.label} is configured without document support. "
                f"Use Gemini or Anthropic for FIR extraction."
            )

    handler = {
        "gemini": _call_gemini,
        "openai": _call_openai,
        "anthropic": _call_anthropic,
    }[current.kind]

    try:
        return handler(prompt, json_schema, temperature, attachment, max_tokens)
    except RuntimeError:
        raise
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8", "replace"))
            detail = body.get("error", {}).get("message") or json.dumps(body)[:300]
        except Exception:
            pass
        raise RuntimeError(mask(
            f"{current.label} rejected the request (HTTP {exc.code}). {detail}"
        )) from None
    except urllib.error.URLError as exc:
        raise RuntimeError(mask(
            f"Could not reach {current.label}: {exc.reason}. "
            f"Check the network connection, or the base URL if this is a local server."
        )) from None
    except Exception as exc:
        raise RuntimeError(mask(f"{current.label} call failed: {exc}")) from None


def generate_json(prompt, json_schema=None, temperature=0.1, attachment=None,
                  max_tokens=8192):
    """`generate()` followed by the defensive parse below."""
    raw = generate(prompt, json_schema, temperature, attachment, max_tokens)
    return parse_json_response(raw)


def parse_json_response(raw):
    """Strip a markdown fence if the model added one, then parse.

    Models instructed to return bare JSON still fence it often enough that a
    fence cannot be treated as a parse failure without making extraction
    flakier than the model itself is.
    """
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    if not text:
        raise RuntimeError("The model returned an empty response.")
    return json.loads(text)


def test_connection():
    """A one-token round trip, for the dialog's Test button.

    Without it the first sign of a bad key is a failed FIR extraction several
    clicks later.
    """
    reply = generate(
        "Reply with the single word: ready", temperature=0.0, max_tokens=32
    )
    info = active()
    return f"{info['label']} responded via {info['model']}: {reply.strip()[:60]}"


# ---------------------------------------------------------------------------
# Wire formats
# ---------------------------------------------------------------------------

def _request(url, payload, headers, timeout):
    body = json.dumps(payload).encode("utf-8")
    headers = dict(headers)
    headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8", "replace"))


def _timeout_for(attachment):
    if attachment is None:
        return DEFAULT_TIMEOUT
    _data, mime = attachment
    return AUDIO_TIMEOUT if str(mime).startswith("audio/") else VISION_TIMEOUT


def _b64(data):
    return base64.b64encode(data).decode("ascii")


# --- Gemini ----------------------------------------------------------------

def _call_gemini(prompt, json_schema, temperature, attachment, max_tokens):
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return _call_gemini_http(prompt, json_schema, temperature, attachment, max_tokens)

    client = genai.Client(api_key=_state["key"])
    contents = []
    if attachment is not None:
        data, mime = attachment
        contents.append(types.Part.from_bytes(data=data, mime_type=mime))
    contents.append(prompt)

    config_args = {"temperature": temperature}
    if json_schema is not None:
        config_args["response_mime_type"] = "application/json"
        converted = _to_gemini_schema(json_schema, types)
        if converted is not None:
            config_args["response_schema"] = converted

    response = client.models.generate_content(
        model=_state["model"],
        contents=contents,
        config=types.GenerateContentConfig(**config_args),
    )
    return response.text or ""


def _to_gemini_schema(schema, types):
    """Plain JSON Schema -> `types.Schema`.

    Callers carry portable dicts so one schema can be handed to any provider;
    only Gemini needs it as objects. Anything this cannot express returns
    None, and the call falls back to JSON mode plus the prompt's own "return
    only JSON" instruction rather than failing.
    """
    try:
        kind = (schema.get("type") or "").lower()
        if kind == "object":
            return types.Schema(
                type=types.Type.OBJECT,
                properties={
                    name: _to_gemini_schema(value, types)
                    for name, value in (schema.get("properties") or {}).items()
                },
                required=list(schema.get("required") or []),
            )
        if kind == "array":
            return types.Schema(
                type=types.Type.ARRAY,
                items=_to_gemini_schema(schema.get("items") or {}, types),
            )
        if kind == "string":
            if schema.get("enum"):
                return types.Schema(type=types.Type.STRING, enum=list(schema["enum"]))
            return types.Schema(type=types.Type.STRING)
        if kind in ("number", "integer"):
            return types.Schema(type=types.Type.NUMBER)
        if kind == "boolean":
            return types.Schema(type=types.Type.BOOLEAN)
    except Exception:
        return None
    return None


def _call_gemini_http(prompt, json_schema, temperature, attachment, max_tokens):
    current = spec()
    base = _state["base_url"] or current.base_url
    url = f"{base}/models/{_state['model']}:generateContent"

    parts = []
    if attachment is not None:
        data, mime = attachment
        parts.append({"inline_data": {"mime_type": mime, "data": _b64(data)}})
    parts.append({"text": prompt})

    generation_config = {"temperature": temperature, "maxOutputTokens": max_tokens}
    if json_schema is not None:
        generation_config["responseMimeType"] = "application/json"
        generation_config["responseSchema"] = json_schema

    payload = {"contents": [{"parts": parts}], "generationConfig": generation_config}
    result = _request(url, payload, {"x-goog-api-key": _state["key"]},
                      _timeout_for(attachment))

    candidates = result.get("candidates") or []
    if not candidates:
        blocked = (result.get("promptFeedback") or {}).get("blockReason")
        raise RuntimeError(
            f"Gemini returned no candidates{f' (blocked: {blocked})' if blocked else ''}."
        )
    chunks = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(chunk.get("text", "") for chunk in chunks)


# --- OpenAI (and anything speaking its dialect) ----------------------------

def _call_openai(prompt, json_schema, temperature, attachment, max_tokens):
    current = spec()
    base = (_state["base_url"] or current.base_url).rstrip("/")
    url = f"{base}/chat/completions"

    if attachment is not None:
        data, mime = attachment
        content = [
            {"type": "image_url",
             "image_url": {"url": f"data:{mime};base64,{_b64(data)}"}},
            {"type": "text", "text": prompt},
        ]
    else:
        content = prompt

    payload = {
        "model": _state["model"],
        "messages": [{"role": "user", "content": content}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_schema is not None:
        # Not the strict json_schema mode: that requires every property to be
        # required with additionalProperties false, which these schemas are not
        # written for. Object mode plus the prompt's own instruction is enough,
        # and parse_json_response() catches the rest.
        payload["response_format"] = {"type": "json_object"}

    headers = {"Authorization": f"Bearer {_state['key'] or 'not-needed'}"}
    result = _request(url, payload, headers, _timeout_for(attachment))
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError("The endpoint returned no choices.")
    return (choices[0].get("message") or {}).get("content") or ""


# --- Anthropic -------------------------------------------------------------

def _call_anthropic(prompt, json_schema, temperature, attachment, max_tokens):
    current = spec()
    base = (_state["base_url"] or current.base_url).rstrip("/")
    url = f"{base}/messages"

    blocks = []
    if attachment is not None:
        data, mime = attachment
        block_type = "document" if mime == "application/pdf" else "image"
        blocks.append({
            "type": block_type,
            "source": {"type": "base64", "media_type": mime, "data": _b64(data)},
        })
    text = prompt
    if json_schema is not None:
        # No JSON mode on this API, so the instruction has to be in the prompt.
        text = prompt + "\n\nReturn ONLY the JSON object. No commentary, no markdown fences."
    blocks.append({"type": "text", "text": text})

    payload = {
        "model": _state["model"],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": blocks}],
    }
    headers = {
        "x-api-key": _state["key"] or "",
        "anthropic-version": ANTHROPIC_VERSION,
    }
    result = _request(url, payload, headers, _timeout_for(attachment))
    chunks = result.get("content") or []
    return "".join(chunk.get("text", "") for chunk in chunks if chunk.get("type") == "text")


# Pick up whatever the environment already provides, so an app launched with
# GEMINI_API_KEY exported is configured before the first call.
load_preferences()
