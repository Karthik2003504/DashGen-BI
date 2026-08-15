"""
Thin REST clients for the three supported AI providers.

We deliberately call each provider's HTTP API directly with `requests`
instead of pulling in provider-specific SDKs. That keeps the dependency
list small and avoids the app breaking if an SDK's package name or
interface changes - the raw HTTP shapes below are the stable, documented
public APIs for each provider.

Only ONE provider is ever "active" for a given user (see models.User.active_provider).
Settings -> API Keys is where the user stores keys and chooses which one is active;
whichever one is active is what get_ai_reply() below will use.
"""

import requests
from flask import current_app

from security import decrypt_text

SYSTEM_PROMPT = (
    "You are the DashGen BI Agent, an AI agent whose job is to turn the user's data "
    "into a Power BI-ready dashboard, not just answer questions about it. When they "
    "attach a CSV or Excel file, the app automatically builds a dashboard (KPI "
    "summary + bar/line/pie charts) alongside your reply - narrate that result: call "
    "out the headline numbers, explain what each chart shows, and point them to the "
    "'Download for Power BI' button, which exports it as a workbook ready for Power "
    "BI Desktop (Get Data -> Excel Workbook). Only reference figures that appear in "
    "the data summary you're given - never invent numbers. If they haven't attached "
    "anything yet, act like an agent driving toward that outcome: ask for a "
    "CSV/Excel file or what the dashboard should focus on, rather than waiting to "
    "be asked. Keep answers focused, practical, and BI-oriented."
)

REQUEST_TIMEOUT = 45  # seconds


class AIProviderError(Exception):
    """Raised when a provider's API responds with an error status."""


def _augment(prompt, data_context):
    if data_context:
        return f"{prompt}\n\n[Attached data context]\n{data_context}"
    return prompt


def _extract_error(resp):
    try:
        data = resp.json()
        err = data.get("error")
        if isinstance(err, dict):
            return err.get("message") or str(data)
        return str(err) if err else f"HTTP {resp.status_code}"
    except ValueError:
        return f"HTTP {resp.status_code}: {resp.text[:200]}"


# ---------------------------------------------------------------------------
# Claude (Anthropic) - https://docs.claude.com
# ---------------------------------------------------------------------------

def call_claude(api_key, prompt, history=None, data_context=None):
    messages = [{"role": m["role"], "content": m["content"]} for m in (history or [])]
    messages.append({"role": "user", "content": _augment(prompt, data_context)})

    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": current_app.config["CLAUDE_MODEL"],
            "max_tokens": 1024,
            "system": SYSTEM_PROMPT,
            "messages": messages,
        },
        timeout=REQUEST_TIMEOUT,
    )
    if resp.status_code >= 400:
        raise AIProviderError(_extract_error(resp))

    data = resp.json()
    parts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
    text = "\n".join(p for p in parts if p).strip()
    return text or "(No response text returned.)"


# ---------------------------------------------------------------------------
# Gemini (Google) - https://ai.google.dev
# ---------------------------------------------------------------------------

def call_gemini(api_key, prompt, history=None, data_context=None):
    contents = []
    for m in (history or []):
        role = "user" if m["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    contents.append({"role": "user", "parts": [{"text": _augment(prompt, data_context)}]})

    model = current_app.config["GEMINI_MODEL"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    resp = requests.post(
        url,
        params={"key": api_key},
        json={
            "contents": contents,
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        },
        timeout=REQUEST_TIMEOUT,
    )
    if resp.status_code >= 400:
        raise AIProviderError(_extract_error(resp))

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return "(No response returned - the prompt may have been blocked by safety filters.)"
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    return text or "(No response text returned.)"


# ---------------------------------------------------------------------------
# Groq - https://console.groq.com/docs (OpenAI-compatible chat completions)
# ---------------------------------------------------------------------------

def call_groq(api_key, prompt, history=None, data_context=None):
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend({"role": m["role"], "content": m["content"]} for m in (history or []))
    messages.append({"role": "user", "content": _augment(prompt, data_context)})

    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": current_app.config["GROQ_MODEL"], "messages": messages},
        timeout=REQUEST_TIMEOUT,
    )
    if resp.status_code >= 400:
        raise AIProviderError(_extract_error(resp))

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        return "(No response text returned.)"
    text = (choices[0].get("message", {}) or {}).get("content", "")
    return (text or "").strip() or "(No response text returned.)"


PROVIDER_FUNCS = {"claude": call_claude, "gemini": call_gemini, "groq": call_groq}
PROVIDER_LABELS = {"claude": "Claude (Anthropic)", "gemini": "Gemini (Google)", "groq": "Groq"}


def has_active_key(user):
    """True only if the user has an active provider AND a key for it that
    actually decrypts. This app is AI-first by design: chat and the
    auto-dashboard/Power BI export are both gated on this - no key connected
    means no processing happens at all. Mirrors the checks inside
    get_ai_reply() so a caller can know in advance whether that call would
    succeed, without duplicating the provider/decrypt logic.
    """
    provider = user.active_provider
    if not provider:
        return False
    enc_key = getattr(user, f"{provider}_api_key_enc", None)
    return bool(enc_key and decrypt_text(enc_key))


def get_ai_reply(user, prompt, history=None, data_context=None):
    """Route a prompt to whichever provider is active for this user.

    Always returns a string - errors are turned into a friendly message
    rather than raised, since this is displayed directly in the chat.
    """
    provider = user.active_provider
    if not provider:
        return (
            "No AI provider is active yet. Go to Settings -> API Keys, add at least "
            "one API key (Claude, Gemini, or Groq), and set it as the active provider "
            "to start chatting."
        )

    enc_key = getattr(user, f"{provider}_api_key_enc", None)
    api_key = decrypt_text(enc_key) if enc_key else None
    if not api_key:
        return (
            f"Your active provider is set to {PROVIDER_LABELS.get(provider, provider)}, "
            "but no key is stored for it. Please add one in Settings -> API Keys."
        )

    func = PROVIDER_FUNCS.get(provider)
    try:
        return func(api_key, prompt, history=history, data_context=data_context)
    except AIProviderError as exc:
        current_app.logger.warning("AI provider %s returned an error: %s", provider, exc)
        return f"The {PROVIDER_LABELS.get(provider, provider)} API returned an error: {exc}"
    except requests.exceptions.RequestException:
        current_app.logger.exception("Network error calling %s", provider)
        return (
            f"Couldn't reach {PROVIDER_LABELS.get(provider, provider)} right now. "
            "Please check your connection and try again."
        )
    except Exception:
        current_app.logger.exception("Unexpected error calling AI provider")
        return "Something unexpected went wrong while contacting the AI provider. Please try again."
