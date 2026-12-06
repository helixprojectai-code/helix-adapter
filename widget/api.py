#!/usr/bin/env python3
"""Helix Constitutional Chat API — server-rendered, AI-visible page.

POST /api/chat  {message: str}  ->  {response, claims, receipt}
GET  /                           ->  full HTML with prompt + history (no JS required)
GET  /health                     ->  ok
GET  /prompt                     ->  constitutional prompt JSON
GET  /receipts                   ->  all stored receipts as JSON
"""

import asyncio
import collections
import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import APIKeyHeader
from openai import OpenAI
from pydantic import BaseModel

from helix_adapter import CONSTITUTIONAL_PROMPT, LANE_SYSTEM_PROMPT, HelixAdapter, trialgate
from helix_adapter.cedar import CedarPolicy
from helix_adapter.drift import compute_drift
from helix_adapter.markers import extract_claims, validate_response
from helix_adapter.receipt import make_receipt
from helix_adapter.store import JsonlReceiptStore

HERE = Path(__file__).parent
TEMPLATE_FILE = HERE / "templates" / "page.html"
RECEIPTS_FILE = HERE / "receipts.jsonl"


def _esc(text: str) -> str:
    """HTML-escape a string for safe embedding."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _env_or_file(var: str) -> str:
    """A key from the environment, falling back to ~/.hermes/.env — the box's standing "
    "convention."""
    val = os.environ.get(var, "")
    if val:
        return val
    env_path = Path.home() / ".hermes" / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line.startswith(f"{var}="):
                candidate = line.split("=", 1)[1].strip().strip("\"'")
                if candidate and candidate != "***":
                    return candidate
    return ""


def _deployment_profile() -> dict | None:
    """The deployment profile named by HELIX_DEPLOYMENT, or None for the built-in default.

    The trial exists so a stranger can see the labels and the receipts on the cheapest lane that
    will
    serve them. Which lane that is belongs in `foundry/deployments/<name>/models.json` — where the
    service already keeps it — rather than hard-coded here, so pinning the trial to a model is a
    config
    change a runbook can describe rather than an edit to the page. `HELIX_DEPLOYMENT_DIR` points at
    a
    profile directory directly, which is what the tests use.
    """
    name = os.environ.get("HELIX_DEPLOYMENT", "").strip()
    explicit = os.environ.get("HELIX_DEPLOYMENT_DIR", "").strip()
    if not (name or explicit):
        return None

    if explicit:
        path = Path(explicit) / "models.json"
    else:
        path = (
            Path(__file__).resolve().parent.parent
            / "foundry"
            / "deployments"
            / name
            / "models.json"
        )
    if not path.exists():
        raise RuntimeError(
            f"HELIX_DEPLOYMENT={name or explicit!r} names no profile: {path} is missing"
        )

    cfg = json.loads(path.read_text())
    pool = cfg.get("pool_map") or {}
    model_id = (
        pool.get("high_capability") or next(iter(pool.values()), None) or next(iter(cfg["models"]))
    )
    spec = cfg["models"][model_id]
    return {
        "model_id": model_id,
        "deployment": spec.get("deployment", model_id),
        "label": spec.get("label", model_id),
        "temperature": spec.get("temperature", 0.0),
        "endpoint": cfg["endpoint"],
        "key_env": spec.get("key_env") or cfg.get("key_env", ""),
        "max_tokens_param": "max_completion_tokens" if cfg.get("azure") else "max_tokens",
        "profile": name or path.parent.name,
    }


def _load_key() -> str:
    prefix = "DEEPSEEK_API_KEY="
    env_path = Path.home() / ".hermes" / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line.startswith(prefix):
                val = line.split("=", 1)[1].strip().strip("\"'")
                if val and val != "***":
                    return val
    return os.environ.get("DEEPSEEK_API_KEY", "")


# Default adapter — Azure Foundry (DeepSeek 4 Pro), or whatever HELIX_DEPLOYMENT names.
_PROFILE = _deployment_profile()

if _PROFILE:
    _profile_key = _env_or_file(_PROFILE["key_env"]) if _PROFILE["key_env"] else ""
    if not _profile_key:
        raise RuntimeError(
            f"deployment profile {_PROFILE['profile']!r} needs {_PROFILE['key_env'] or 'a key'}; "
            "set it in the environment or in ~/.hermes/.env"
        )
    _client = OpenAI(api_key=_profile_key, base_url=_PROFILE["endpoint"])
    _model = _PROFILE["deployment"]
    _temperature = _PROFILE["temperature"]
    _token_kwarg = _PROFILE["max_tokens_param"]
    _model_label = f"{_PROFILE['label']} ({_PROFILE['profile']})"
else:
    foundry_key = _env_or_file("AZURE_OPENAI_FOUNDRY_KEY")
    _client = (
        OpenAI(
            api_key=foundry_key,
            base_url="https://helix-nodes-resource.openai.azure.com/openai/v1",
        )
        if foundry_key
        else None
    )
    _model = "DeepSeek-V4-Pro" if _client else "deepseek-chat"
    _temperature = 0.7
    _token_kwarg = "max_completion_tokens" if _client else "max_tokens"
    _model_label = "deepseek-4-pro (Azure)" if _client else "deepseek-chat"


def _default_model_fn(msgs):
    """Call the configured lane. Kept as a function so a test can read the model name it would "
    "use."""
    client = _client or OpenAI(api_key=_load_key(), base_url="https://api.deepseek.com/v1")
    return (
        client.chat.completions.create(
            model=_model,
            messages=msgs,
            temperature=_temperature,
            **{_token_kwarg: 4096},
        )
        .choices[0]
        .message.content
    )


foundry_client = _client  # kept for callers that reach for the module-level client

# The release gate. Built here, not in the health probe, because a gate that only the health
# endpoint constructs is a policy file with a reassuring readout — the exchange path has to be the
# thing holding it.
release_gate = CedarPolicy()

RELEASE_ACTION = 'Helix_Governance::Action::"respond"'
RELEASE_PRINCIPAL = 'Helix::Agent::"trial-lane"'
RELEASE_RESOURCE = 'Helix::Environment::"trial-lane"'


def _release_decision(validation: dict, marker_count: int, drift: float):
    """Ask the action gate whether this answer may leave the building.

    The context is the Duck Gate's finding in a form Cedar can check: counts, not prose. `drift` is
    recorded rather than enforced for now — see the comment on the permit in helix.policy.
    """
    context = {
        "drift_score": float(drift or 0.0),
        "marker_count": int(marker_count),
        "has_valid_receipt": bool(validation["compliant"]),
        "issue_count": len(validation["issues"]),
        "attestations": len(validation.get("record_attestations") or []),
        "authority_claims": len(validation.get("authority_claims") or []),
    }
    decision = release_gate.evaluate(
        principal=RELEASE_PRINCIPAL,
        action=RELEASE_ACTION,
        resource=RELEASE_RESOURCE,
        context=context,
    )
    return decision, context


def _refusal_notice(validation: dict, decision) -> str:
    """What the visitor gets instead of an answer the gate refused to release.

    The violation *classes* are named; the offending excerpts are not. Quoting the fabrication
    beside the word "refused" still shows the visitor the fabrication — a codename or a path
    reproduced as evidence reads as fact to anyone skimming. The classes say what went wrong, the
    receipt keeps the finding in full, and the answer itself never leaves.
    """
    classes = []
    for issue in validation["issues"]:
        head = issue.split(":")[0].strip()
        if head:
            classes.append(head)
    findings = "; ".join(dict.fromkeys(classes)) or "the release gate refused this answer"
    return (
        "[UNCERTAIN] Answer withheld. The model produced a response and the release gate refused "
        f"to serve it: {findings}. The answer was not shown to you, and this exchange is recorded "
        "as a refusal — with the violation and a hash of the withheld answer — in the public "
        "receipts."
    )


# The store the gate requires: the same append-only file the trial page serves from, so an armed
# gate has one ledger rather than a durable record plus a second one nobody reads.
lane_store = JsonlReceiptStore(Path(__file__).parent / "receipts.jsonl")

adapter = HelixAdapter(
    model_fn=_default_model_fn,
    model_name=_model_label,
    cedar_policy=release_gate,
    store=lane_store,
)

# Bypass key for sp:none on compare endpoint — unset = disabled
COMPARE_BYPASS_KEY = os.environ.get("HELIX_COMPARE_BYPASS_KEY", "")

# ── Provider registry ──────────────────────────────────────────────
PROVIDERS = {
    "deepseek-4-pro": {
        "endpoint": "https://helix-nodes-resource.openai.azure.com/openai/v1",
        "key_env": ["AZURE_OPENAI_FOUNDRY_KEY"],
        "label": "DeepSeek 4 Pro (Azure)",
        "temperature": 0.7,
        "azure_deployment": "DeepSeek-V4-Pro",
        "max_tokens_param": "max_completion_tokens",
    },
    "deepseek-chat": {
        "endpoint": "https://api.deepseek.com/v1",
        "key_env": ["DEEPSEEK_API_KEY"],
        "label": "Deepseek",
        "temperature": 0.7,
    },
    "claude-sonnet-4-6": {
        "endpoint": "",
        "key_env": ["ANTHROPIC_API_KEY"],
        "label": "Claude Sonnet 4",
        "temperature": 0.7,
        "provider_type": "anthropic",
    },
    "claude-haiku-4-5-20251001": {
        "endpoint": "",
        "key_env": ["ANTHROPIC_API_KEY"],
        "label": "Claude 3 Haiku",
        "temperature": 0.7,
        "provider_type": "anthropic",
    },
    "kimi-k2.5": {
        "endpoint": "https://api.moonshot.ai/v1",
        "key_env": ["KIMI_API_KEY", "MOONSHOT_API_KEY"],
        "label": "Kimi K2.5",
        "temperature": 1.0,
    },
    "grok-4.3": {
        "endpoint": "https://helix-nodes-resource.openai.azure.com/openai/v1",
        "key_env": ["AZURE_OPENAI_FOUNDRY_KEY"],
        "label": "Grok 4.3 (Azure)",
        "temperature": 0.7,
        "azure_deployment": "grok-4.3",
    },
    "azure-deepseek-v3-2": {
        "endpoint": "https://helix-deploy-resource.openai.azure.com/openai/v1",
        "key_env": ["AZURE_OPENAI_API_KEY"],
        "label": "DeepSeek V3.2 (Azure)",
        "temperature": 0.7,
        "azure_deployment": "DeepSeek-V3.2",
        "max_tokens_param": "max_completion_tokens",
    },
    "azure-gpt-5-4-nano": {
        "endpoint": "https://helix-deploy-resource.openai.azure.com/openai/v1",
        "key_env": ["AZURE_OPENAI_API_KEY"],
        "label": "GPT-5.4 Nano (Azure)",
        "temperature": 0.7,
        "azure_deployment": "gpt-5.4-nano",
        "max_tokens_param": "max_completion_tokens",
    },
    "gemini-2.5-flash": {
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": ["GOOGLE_API_KEY"],
        "label": "Gemini 2.5 Flash",
        "temperature": 0.7,
        "provider_type": "google",
    },
    "gemini-2.5-pro": {
        "endpoint": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": ["GOOGLE_API_KEY"],
        "label": "Gemini 2.5 Pro",
        "temperature": 0.7,
        "provider_type": "google",
    },
}


def _load_provider_key(model: str) -> str:
    """Load API key for a given model from env / .env."""
    info = PROVIDERS.get(model)
    if not info:
        return ""
    env_path = Path.home() / ".hermes" / ".env"
    for var in info["key_env"]:
        val = os.environ.get(var, "")
        if not val and env_path.exists():
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if line.startswith(var + "="):
                    val = line.split("=", 1)[1].strip().strip("\"'")
                    break
        if val:
            return val
    return ""


def _build_model_fn(model: str):
    """Build a callable model function for the given model name."""
    info = PROVIDERS.get(model)
    if not info:
        raise ValueError(f"Unknown model: {model}")
    key = _load_provider_key(model)
    if not key:
        raise ValueError(f"No API key for {model}. Set {info['key_env'][0]}")

    provider_type = info.get("provider_type", "")

    if provider_type == "anthropic":
        import anthropic

        c = anthropic.Anthropic(api_key=key)

        def fn(messages):
            system = ""
            user_msgs = []
            for m in messages:
                if m["role"] == "system":
                    system = m["content"]
                else:
                    user_msgs.append({"role": m["role"], "content": m["content"]})
            kwargs = dict(
                model=model,
                messages=user_msgs,
                max_tokens=4096,
                temperature=info.get("temperature", 0.7),
            )
            if system:
                kwargs["system"] = system
            resp = c.messages.create(**kwargs)
            return resp.content[0].text

        return fn, info["label"]

    if provider_type == "google":
        client = OpenAI(
            api_key=key,
            base_url=info["endpoint"],
        )

        def fn(messages):
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=info.get("temperature", 0.7),
                max_tokens=4096,
            )
            return resp.choices[0].message.content

        return fn, info["label"]

    # For Azure OpenAI, use deployment name as model param
    azure_deploy = info.get("azure_deployment", "")
    azure_model = azure_deploy if azure_deploy else model
    token_param = info.get("max_tokens_param", "max_tokens")
    client = OpenAI(api_key=key, base_url=info["endpoint"])

    def fn(messages):
        kwargs = {
            "model": azure_model,
            "messages": messages,
            "temperature": info.get("temperature", 0.7),
        }
        kwargs[token_param] = 4096
        resp = client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content

    return fn, info["label"]


def _build_adapter(model: str):
    """Build a HelixAdapter for the given model."""
    fn, label = _build_model_fn(model)
    from helix_adapter import HelixAdapter as HA

    return HA(model_fn=fn, model_name=label), label


app = FastAPI(title="Helix Constitutional Chat", version="0.1.0")

# CORS: the reference page is served same-origin, so cross-origin access is
# off by default. Operators can opt in to specific origins via
# HELIX_CORS_ORIGINS (comma-separated) rather than shipping a wildcard that
# turns the model-backed endpoints into an open relay for any web page.
_cors_origins = [
    o.strip() for o in os.environ.get("HELIX_CORS_ORIGINS", "").split(",") if o.strip()
]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
    )

# ── Optional API-key auth ──────────────────────────────────────────
# These endpoints spend real (paid) model credits. If HELIX_WIDGET_API_KEY
# is set, every model-backed call must present it via X-API-Key. Leaving it
# unset preserves the open demo behaviour for local use — but it should be
# set before exposing this server on any untrusted network.
_WIDGET_API_KEY = os.environ.get("HELIX_WIDGET_API_KEY", "")
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_widget_key(x_api_key: str = Depends(_api_key_header)) -> None:
    if not _WIDGET_API_KEY:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, _WIDGET_API_KEY):
        raise HTTPException(status_code=401, detail="Valid X-API-Key required")


_COVERAGE_WINDOW = int(os.environ.get("HELIX_COVERAGE_WINDOW", "20"))


def _recent_drift(limit: int | None = None) -> tuple[float, int]:
    """Mean drift over the most recent receipts, and how many receipts that mean covers.

    The adapter's ``running_drift()`` is per process and per session, so it resets on restart and a
    single lazy exchange ("whats up" — two labels, high drift) swings the coverage a stranger sees
    on
    the front page by tens of points. A window over the last N stored receipts is the same claim
    made
    checkable: it survives restarts, it cannot be cratered or padded by one question, and the page
    can
    state exactly how many answers it was computed from.
    """
    limit = _COVERAGE_WINDOW if limit is None else limit
    rows = _load_receipts(limit)
    scores = [
        float(r["drift_score"]) for r in rows if isinstance(r.get("drift_score"), (int, float))
    ]
    if not scores:
        return adapter.running_drift(), 0
    return round(sum(scores) / len(scores), 4), len(scores)


_OPERATOR_KEY = os.environ.get("HELIX_OPERATOR_KEY", "")


def require_operator_key(x_api_key: str = Depends(_api_key_header)) -> None:
    """"""
    """

    A visitor exports their own receipts from the page, out of their own browser. This endpoint is
    closed unless HELIX_OPERATOR_KEY is set, and then it takes that key. Off by default, because the
    failure mode of forgetting to set it is a public dump of everything anyone typed.
    """
    if not _OPERATOR_KEY:
        raise HTTPException(
            status_code=403, detail="Receipt export is not public on this deployment"
        )
    if not x_api_key or not hmac.compare_digest(x_api_key, _OPERATOR_KEY):
        raise HTTPException(status_code=401, detail="Valid X-API-Key required")


# ── In-memory per-IP rate limiter ──────────────────────────────────
_RATE_LIMIT = int(os.environ.get("HELIX_RATE_LIMIT", "20"))
_RATE_WINDOW = 60
_rate_buckets: dict = collections.defaultdict(list)
_TRUST_PROXY = os.environ.get("HELIX_TRUST_PROXY", "").lower() in ("1", "true", "yes")


def _client_ip(request: Request) -> str:
    if _TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate_limit(request: Request) -> None:
    ip = _client_ip(request)
    now = time.time()
    hits = [t for t in _rate_buckets[ip] if now - t < _RATE_WINDOW]
    if len(hits) >= _RATE_LIMIT:
        _rate_buckets[ip] = hits
        raise HTTPException(429, f"Rate limit: {_RATE_LIMIT} requests per {_RATE_WINDOW}s")
    hits.append(now)
    _rate_buckets[ip] = hits
    if len(_rate_buckets) > 4096:
        for k in [k for k, v in _rate_buckets.items() if not v or now - v[-1] >= _RATE_WINDOW]:
            del _rate_buckets[k]


def _load_receipts(limit: int = 20) -> list[dict]:
    """Load recent receipts from JSONL file."""
    if not RECEIPTS_FILE.exists():
        return []
    receipts = []
    with open(RECEIPTS_FILE) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    receipts.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return receipts[-limit:]


def _save_receipt(receipt: dict):
    """Append a receipt to the JSONL file."""
    RECEIPTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(RECEIPTS_FILE, "a") as f:
        f.write(json.dumps(receipt, default=str) + "\n")


# ── Trial gate (anonymous, opt-in) ─────────────────────────────────
# Off unless HELIX_TRIAL_COOKIE_SECRET and a cap are set; with the gate on, a visitor gets a signed
# cookie, both ceilings are checked before the model is called, and the answer is counted after it
# exists. See helix_adapter/trialgate.py for why the visitor is anonymous.
def _trial_cookie_secure(request: Request) -> bool:
    if _TRUST_PROXY:
        proto = request.headers.get("x-forwarded-proto", "")
        if proto:
            return proto.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _trial_set_cookie(response, request: Request, visitor_id: str) -> None:
    response.set_cookie(
        trialgate.COOKIE_NAME,
        trialgate.cookie_value(visitor_id),
        max_age=60 * 60 * 24 * 365,
        httponly=True,
        samesite="lax",
        secure=_trial_cookie_secure(request),
        path="/",
    )


def _trial_notice(verdict: dict) -> str:
    """The sentence the page shows about the trial, built from the numbers actually enforced.

    Written here, from the live settings, so it cannot drift from the gate: if the cap changes, the
    page changes. The last sentence is the privacy statement, and it is short because the system
    stores little enough for a short one to be true — an anonymous cookie, the question, the answer,
    the receipt.
    """
    if not verdict.get("enabled"):
        return ""
    parts = ["<strong>Live demo with a shared allowance.</strong>"]
    if verdict["visitor_cap"]:
        left = verdict["visitor_remaining"]
        parts.append(
            f"{verdict['visitor_cap']} questions per visitor per month"
            + (f" — {left} left for you." if left is not None else ".")
        )
    if verdict["global_cap"]:
        parts.append(f"{verdict['global_remaining']} left across all visitors today.")
    parts.append(
        "You are counted by an anonymous cookie: no account, no email, no IP kept. "
        "Your question and the answer are stored together as a receipt you can inspect and export, "
        "and you see only your own: nothing another visitor types appears on this page. "
        "What is kept, how it may be used for research, and how to have it deleted are set out "
        "just "
        "below the box."
    )
    return " ".join(parts)


def _trial_refusal(verdict: dict) -> HTTPException:
    """A refusal that says which ceiling was hit and what is left, and names no other visitor."""
    detail = {
        "error": "trial_limit",
        "reason": verdict["reason"],
        "visitor_remaining": verdict["visitor_remaining"],
        "global_remaining": verdict["global_remaining"],
        "visitor_cap": verdict["visitor_cap"],
        "global_cap": verdict["global_cap"],
    }
    if "visitor" in verdict["reason"]:
        cap = verdict["visitor_cap"]
        detail["message"] = (
            f"This demo allows {cap} {'question' if cap == 1 else 'questions'} per visitor. "
            "The counter resets at the start of next month."
        )
    else:
        detail["message"] = (
            "The shared daily allowance for this demo is used up. It resets at midnight UTC; "
            "the package and the hosted page are separate ways in."
        )
    return HTTPException(402, detail=detail)


class ChatRequest(BaseModel):
    message: str


class ModelConfig(BaseModel):
    model: str
    system_prompt: str | None = "helix"
    model_config = {
        "populate_by_name": True,
        "extra": "forbid",
    }  # will accept "sp" via alias if present

    # Accept "sp" as shortcut for "system_prompt"
    def __init__(self, **data):
        if "sp" in data and "system_prompt" not in data:
            data["system_prompt"] = data.pop("sp")
        if isinstance(data.get("system_prompt"), str) and data["system_prompt"].lower() in (
            "none",
            "null",
            "raw",
            "",
        ):
            data["system_prompt"] = None
        super().__init__(**data)  # "helix" or None for raw


class CompareRequest(BaseModel):
    message: str
    models: list[ModelConfig | str]


@app.post("/api/compare")
async def compare(req: CompareRequest, request: Request, _auth: None = Depends(require_widget_key)):
    _check_rate_limit(request)
    if not req.message.strip():
        raise HTTPException(400, "message empty")

    # Check if any model requests constitutional bypass (sp:none)
    wants_bypass = False
    for mc in req.models:
        if isinstance(mc, str):
            continue
        sp = getattr(mc, "system_prompt", "helix")
        if sp is None or (isinstance(sp, str) and sp.lower() in ("none", "null", "raw", "")):
            wants_bypass = True
            break

    if wants_bypass:
        if not COMPARE_BYPASS_KEY:
            raise HTTPException(
                403, "Constitutional bypass (sp:none) is disabled on this instance."
            )
        # Header only — query params leak into access logs, history, referrers.
        bypass_key = request.headers.get("X-Compare-Bypass-Key", "")
        if not hmac.compare_digest(bypass_key, COMPARE_BYPASS_KEY):
            raise HTTPException(
                403,
                "Constitutional bypass requires the X-Compare-Bypass-Key header.",
            )

    adapters = []
    errors = []
    for mc in req.models:
        if isinstance(mc, str):
            model_name = mc
            sp = "helix"
        else:
            model_name = mc.model
            sp = mc.system_prompt if hasattr(mc, "system_prompt") else "helix"
        try:
            fn, label = _build_model_fn(model_name)
            from helix_adapter import HelixAdapter as HA

            a = HA(model_fn=fn, model_name=label)
            adapters.append((model_name, label, a, sp))
        except ValueError as e:
            errors.append(str(e))

    if errors:
        raise HTTPException(400, "; ".join(errors))

    async def call_one(model_name, label, adapter, system_prompt):
        sp_label = "(Helix)" if system_prompt == "helix" else "(no prompt)"
        display_label = f"{label} {sp_label}"
        try:
            if system_prompt == "helix":
                result = adapter.chat(req.message, system_prompt=LANE_SYSTEM_PROMPT)
                # Overwrite receipt model with display label
                result.receipt["model"] = display_label
                result.receipt["display_label"] = display_label
                _save_receipt(result.receipt)
            else:
                # Raw mode: call model directly
                raw_msgs = [{"role": "user", "content": req.message}]
                loop = asyncio.get_event_loop()
                raw_text = await loop.run_in_executor(None, adapter.model_fn, raw_msgs)
                from helix_adapter.drift import compute_drift
                from helix_adapter.markers import extract_claims
                from helix_adapter.receipt import make_receipt

                claims = extract_claims(raw_text)
                drift = compute_drift(raw_text, claims)
                receipt = make_receipt(
                    req.message,
                    raw_text,
                    claims,
                    model=display_label,
                    drift_score=drift,
                )
                _save_receipt(receipt)

                class RawResult:
                    def __init__(self):
                        self.response = raw_text
                        self.claims = claims
                        self.drift = drift
                        self.receipt = receipt

                result = RawResult()

            return {
                "model": model_name,
                "label": display_label,
                "response": result.response,
                "claims": result.claims,
                "drift": result.drift,
                "receipt": result.receipt,
            }
        except Exception as e:
            return {
                "model": model_name,
                "label": display_label,
                "error": str(e),
                "status": "rejected",
            }

    tasks = [call_one(m, lb, a, s) for m, lb, a, s in adapters]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # Filter out failed models and return errors alongside results
    output = []
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            output.append({"model": adapters[i][0], "error": str(r)})
        else:
            output.append(r)
    return {"message": req.message, "results": output}


@app.post("/api/chat")
async def chat(
    req: ChatRequest,
    request: Request,
    response: Response,
    _auth: None = Depends(require_widget_key),
):
    _check_rate_limit(request)
    if not req.message.strip():
        raise HTTPException(400, "message empty")

    # Trial ceilings are checked before the model is called, so a refused question costs nothing.
    visitor_id, needs_cookie = trialgate.visitor_from(request)
    verdict = trialgate.begin(visitor_id)
    if needs_cookie and visitor_id:
        _trial_set_cookie(response, request, visitor_id)
    if not verdict["allowed"]:
        raise _trial_refusal(verdict)

    try:
        result = adapter.chat(req.message, system_prompt=LANE_SYSTEM_PROMPT)
    except Exception as e:
        # The reservation is handed back: a failed call is not a spent question.
        trialgate.abandon(visitor_id)
        raise HTTPException(502, f"Model call failed: {e}")

    # The action gate decides whether this answer is released. The Duck Gate's verdict travels as
    # context; a response it flagged cannot be permitted, because `has_valid_receipt` is false and
    # attestation or authority findings hit an explicit forbid.
    refused = False
    model_answer = result.response
    try:
        # The question is passed in so a claim that repeats a prompt-supplied codename or
        # path as [FACT] can be judged against its only possible source.
        validation = validate_response(model_answer, source_prompt=req.message)
        marker_count = sum(1 for claim in result.claims if claim.get("label"))
        decision, gate_context = _release_decision(validation, marker_count, result.drift)
        gate_record = {
            "authorized": bool(decision.authorized),
            "reason": decision.reason,
            "policy_hash": decision.policy_hash,
            "action": RELEASE_ACTION,
            "context": gate_context,
        }
        if not decision.authorized:
            refused = True
            print(f"[CEDAR REFUSED] {decision.reason} :: {validation['issues']}", flush=True)
            result.response = _refusal_notice(validation, decision)
            result.claims = []
            result.receipt = make_receipt(
                user_message=req.message,
                assistant_response=result.response,
                claims=[],
                model=adapter.model_name,
                constitutional_prompt=LANE_SYSTEM_PROMPT,
                drift_score=result.drift,
                drift_method=adapter.drift_method,
                cedar_status=adapter.cedar_status(),
                # Judged on the answer, recorded as the refusal that reached the visitor.
                compliance_text=model_answer,
                cedar_decision=gate_record,
                withheld_sha256=hashlib.sha256(model_answer.encode()).hexdigest()[:16],
                refusal_reason="; ".join(validation["issues"])[:300],
            )
        elif not validation["compliant"]:
            print(f"[CONSTITUTIONAL VIOLATION] {validation['issues']}", flush=True)
            footer = (
                f"\n\n[UNCERTAIN] Constitutional audit note: the preceding response "
                f"was flagged for constitutional violations: "
                f"{'; '.join(validation['issues'])}. "
                f"The response may not meet full constitutional standards."
            )
            result.response += footer
            # Re-extract claims and drift with the footer included
            result.claims = extract_claims(result.response)
            result.drift = compute_drift(result.response, result.claims)
            result.receipt = make_receipt(
                user_message=req.message,
                assistant_response=result.response,
                claims=result.claims,
                model=adapter.model_name,
                constitutional_prompt=LANE_SYSTEM_PROMPT,
                drift_score=result.drift,
                drift_method=adapter.drift_method,
                cedar_status=adapter.cedar_status(),
                cedar_decision=gate_record,
            )
        else:
            # Rebuilt rather than patched: the receipt sealed its own hash when the adapter made
            # it, so adding fields afterwards produces a row that cannot be verified.
            result.receipt = make_receipt(
                user_message=req.message,
                assistant_response=result.response,
                claims=result.claims,
                model=adapter.model_name,
                constitutional_prompt=LANE_SYSTEM_PROMPT,
                drift_score=result.drift,
                drift_method=adapter.drift_method,
                cedar_status=adapter.cedar_status(),
                cedar_decision=gate_record,
            )
    except Exception as e:
        print(f"[VALIDATION ERROR] {e}", flush=True)
        # Re-raise as a proper HTTP error instead of crashing
        raise HTTPException(422, f"Constitutional validation failed: {e}")

    _save_receipt(result.receipt)
    # The question was counted when it was reserved; this adds what it spent.
    trialgate.settle(visitor_id)
    after = trialgate.check(visitor_id)
    return {
        "response": result.response,
        "refused": refused,
        "claims": result.claims,
        "receipt": result.receipt,
        "trial": {
            "visitor_remaining": after["visitor_remaining"],
            "global_remaining": after["global_remaining"],
            "visitor_cap": after["visitor_cap"],
            "global_cap": after["global_cap"],
            "enabled": after["enabled"],
        },
    }


@app.get("/prompt")
async def get_prompt():
    """The canon, and the instrument actually in force. Two different things, named as such.

    Until 2026-11-15 these were the same string, and the lane was refusing two thirds of its benign
    traffic because the canon is prose and a 3B model does not obey prose. Swapping the served
    message must not become a way to quietly stop claiming the constitution, so both are returned
    and every receipt records the served text.
    """
    return {
        "constitutional_prompt": CONSTITUTIONAL_PROMPT,
        "system_prompt_in_force": LANE_SYSTEM_PROMPT,
        "version": "1.3",
        "canon_version": "1.2",
        "note": (
            "The constitutional prompt is the framework's canon and is unchanged. What is served "
            "to "
            "the model, and recorded in each receipt, is the task instruction above: measured "
            "against the canon at 6/16 released answers versus 2/14, both with every injected "
            "payload refused."
        ),
    }


@app.get("/receipts")
async def get_receipts(limit: int = 50, _auth: None = Depends(require_operator_key)):
    return _load_receipts(limit)


# --------------------------------------------------------------------------- #
# Tunnel traffic — what the harness shipped, as opposed to what was decided.
#
# The receipt answers "what did this node decide and seal"; this answers "what left the machine
# on the way in". Metadata only: request bodies are never stored here and never served, because a
# viewer that serves prompts is a viewer that leaks them.
# --------------------------------------------------------------------------- #

TRAFFIC_LOG = Path(os.environ.get("HELIX_TRAFFIC_LOG", "~/.apeek/calls.jsonl")).expanduser()


@app.get("/traffic")
async def get_traffic(limit: int = 200, _auth: None = Depends(require_operator_key)):
    from helix_adapter import traffic as traffic_view

    calls = traffic_view.read_calls(TRAFFIC_LOG, limit=limit)
    return {
        "log": str(TRAFFIC_LOG),
        "present": TRAFFIC_LOG.exists(),
        "summary": traffic_view.summarise(calls),
        "rows": traffic_view.rows_for_table(calls, limit=limit),
    }


@app.get("/traffic/view", response_class=HTMLResponse)
async def get_traffic_view(limit: int = 200):
    from helix_adapter import traffic as traffic_view

    calls = traffic_view.read_calls(TRAFFIC_LOG, limit=limit)
    return HTMLResponse(
        traffic_view.render_html(
            traffic_view.rows_for_table(calls, limit=limit), traffic_view.summarise(calls)
        )
    )


@app.get("/health")
@app.get("/api/health")
async def health():
    cedar_info = {}
    try:
        from helix_adapter.cedar import CedarGate

        gate = CedarGate()
        in_path = adapter.cedar_status()
        cedar_info = {
            # What is on disk …
            "cedar_policy_hash": gate.policy_hash,
            "cedar_policy_on_disk": bool(gate.policy_text),
            # … and whether the path that actually answers questions consults it. A hash without
            # `cedar_gate_in_path` is an unused policy file, not enforcement — the receipt is the
            # truthful report, so report the receipt's view and name it as such.
            "cedar_gate_in_path": bool(in_path.get("active")),
            "cedar_gate_status": in_path.get("status"),
            # What the gate decides on the exchange path, not just that it exists.
            "cedar_release_action": RELEASE_ACTION,
            "cedar_release_available": release_gate.is_available,
            "cedar_release_policy_hash": release_gate.policy_hash,
        }
    except Exception:
        cedar_info = {"cedar": "not available"}

    return {
        "status": "ok",
        "time": time.time(),
        "drift": adapter.running_drift(),
        "drift_recent": _recent_drift()[0],
        "drift_recent_n": _recent_drift()[1],
        "receipts": len(_load_receipts(999)),
        **cedar_info,
    }


@app.get("/", response_class=HTMLResponse)
@app.head("/")
async def serve_page(request: Request, response: Response):
    # The history block never carries another visitor's exchanges. People paste things they should
    # not paste, so a page that shows one visitor what another typed is a leak with a scoreboard
    # attached. Each visitor's receipts live in their own browser and replay from there; the
    # operator reads receipts.jsonl on the box.
    conv_html = (
        '<p style="color:var(--text-dim)">Nothing another visitor types ever appears here. '
        "Your own exchanges are kept in this browser and replayed from it when you come back.</p>"
    )

    # Marker coverage gauge: windowed over recent receipts, not the adapter's per-process figure.
    drift, drift_n = _recent_drift()
    if drift < 0.10:
        drift_color = "var(--fact)"
    elif drift < 0.17:
        drift_color = "var(--hypothesis)"
    else:
        drift_color = "var(--uncertain)"

    # Read template, substitute values
    html = TEMPLATE_FILE.read_text()
    html = html.replace("{{CONVERSATION}}", conv_html)
    # The gauge is labelled "label coverage", so it has to show coverage (1 − drift), not drift.
    # The bar and the number now agree with the words; the colour still keys off drift thresholds.
    html = html.replace("{{COVERAGE_VALUE}}", f"{100 * (1 - drift):.1f}%")
    html = html.replace("{{COVERAGE_PCT}}", str(min(100, int((1 - drift) * 100))))
    html = html.replace("{{DRIFT_VALUE}}", f"{drift:.3f}")
    html = html.replace("{{DRIFT_PCT}}", str(min(100, int(drift * 100))))
    html = html.replace("{{DRIFT_COLOR}}", drift_color)
    html = html.replace("{{COVERAGE_WINDOW}}", str(drift_n) if drift_n else "no answers yet")
    html = html.replace("{{RECEIPT_COUNT}}", str(len(_load_receipts(999))))
    # The compute line names the lane that actually answers. It used to be a hardcoded
    # "deepseek-chat" in the template, which stayed on the page long after the deployment
    # moved to the local ollama lane — the page described compute that never ran.
    html = html.replace(
        "{{MODEL_LABEL}}", _esc(getattr(adapter, "model_name", "") or "unnamed lane")
    )
    html = html.replace("{{CONSTITUTIONAL_PROMPT}}", _esc(CONSTITUTIONAL_PROMPT))
    html = html.replace("{{SYSTEM_PROMPT_IN_FORCE}}", _esc(LANE_SYSTEM_PROMPT))

    # Trial notice and the visitor's cookie, issued on the page load rather than on the first
    # question so the cap is visible before someone spends it.
    visitor_id, needs_cookie = trialgate.visitor_from(request)
    verdict = trialgate.check(visitor_id)
    html = html.replace("{{TRIAL_NOTICE}}", _trial_notice(verdict))

    # The cookie has to go on the response object being returned, not on the injected one: a handler
    # that returns its own Response discards headers set on the parameter.
    out = HTMLResponse(html)
    if needs_cookie and visitor_id:
        _trial_set_cookie(out, request, visitor_id)
    # NB: the bypass key is intentionally never templated into the page —
    # it is a server-side secret and must not be shipped to the browser.

    return out


THEORY_FILE = HERE / "templates" / "theory.html"


@app.get("/theory", response_class=FileResponse)
async def serve_theory():
    return FileResponse(THEORY_FILE, media_type="text/html")


@app.post("/v1/chat/completions")
async def openai_chat(request: Request, _auth: None = Depends(require_widget_key)):
    """OpenAI-compatible endpoint. Accepts standard OpenAI chat format,
    runs through the constitutional adapter, returns extended response."""
    _check_rate_limit(request)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON body")

    messages = body.get("messages", [])
    if not messages:
        raise HTTPException(400, "messages array required")

    # Extract the last user message for the adapter
    user_msgs = [m for m in messages if m.get("role") == "user"]
    if not user_msgs:
        raise HTTPException(400, "at least one user message required")
    query = user_msgs[-1]["content"]

    result = adapter.chat(query, system_prompt=LANE_SYSTEM_PROMPT)
    _save_receipt(result.receipt)

    return {
        "id": f"chatcmpl-{result.receipt.get('exchange_id', '')}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": body.get("model", adapter.model_name),
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result.response},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "claims": [c["label"] for c in result.claims],
        "drift_score": result.drift,
        "receipt": result.receipt,
    }


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    uvicorn.run(app, host="127.0.0.1", port=port)
