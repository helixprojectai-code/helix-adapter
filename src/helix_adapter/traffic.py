"""Tunnel traffic — read what actually left the machine, and summarise it without judgement.

The adapter can gate an action and seal a receipt for it. It cannot tell you what the *harness*
shipped to a provider on the way in, which is the other half of the same question: a receipt
records what was decided, and this records what was said.

Input is the JSONL written by a decrypting tunnel (one object per request) with the shape:

    {"ts","client","method","host","path","tls","status","ms_total","ms_first_byte",
     "req": {"model","bytes","json_keys","sampling","messages","roles","tools","system_bytes",
             "system_sha16", "tool_names"},
     "resp_bytes", "usage": {...}, "auth": {"header","present","sha16"}}

Design rules:

  * **Bodies are never stored here and never served.** What a tunnel may optionally capture is
    prompts, and a viewer that serves prompts is a viewer that leaks them. This module works from
    the metadata lines only.
  * **Credentials are presence and a hash, never values.** `auth.sha16` is enough to correlate
    calls from one key without holding the key.
  * **Absence of a field is reported as absence.** A call with no `system_bytes` means the
    request carried no system message — which is different from a harness that never sends one,
    and the summary keeps those apart.
"""

from __future__ import annotations

import json
import pathlib
from collections import Counter
from typing import Any, Iterable


def read_calls(path: str | pathlib.Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Read the tunnel log, newest last. Malformed lines are skipped, not fatal."""
    log = pathlib.Path(path).expanduser()
    if not log.exists():
        return []
    out: list[dict[str, Any]] = []
    with log.open(errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    if limit is not None:
        return out[-limit:]
    return out


def summarise(calls: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate a list of call records into the numbers worth looking at first."""
    calls = list(calls)
    hosts = Counter(c.get("host") or "?" for c in calls if not c.get("decision"))
    models = Counter(
        (c.get("req") or {}).get("model") or "?" for c in calls if not c.get("decision")
    )
    denied = Counter(c.get("host") or "?" for c in calls if c.get("decision") == "deny")
    sampling: Counter = Counter()
    tools: Counter = Counter()
    prompt_tokens = 0
    completion_tokens = 0
    scaffold_bytes = 0
    with_system = 0
    without_system = 0
    for call in calls:
        if call.get("decision"):
            continue
        req = call.get("req") or {}
        for key, value in (req.get("sampling") or {}).items():
            sampling[f"{key}={value}"] += 1
        if req.get("tools") is not None:
            tools[str(req.get("tools"))] += 1
        if req.get("system_bytes"):
            with_system += 1
            scaffold_bytes += int(req["system_bytes"])
        elif req:
            without_system += 1
        usage = call.get("usage") or {}
        prompt_tokens += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        completion_tokens += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    total = prompt_tokens + completion_tokens
    return {
        "calls": sum(1 for c in calls if not c.get("decision")),
        "denials": sum(1 for c in calls if c.get("decision") == "deny"),
        "hosts": dict(hosts.most_common()),
        "models": dict(models.most_common()),
        "denied_hosts": dict(denied.most_common()),
        "sampling": dict(sampling.most_common(20)),
        "tools_declared": dict(tools.most_common(10)),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "prompt_share": round(prompt_tokens / total, 4) if total else None,
        "system_bytes_total": scaffold_bytes,
        "calls_with_system": with_system,
        "calls_without_system": without_system,
        "mean_system_bytes": round(scaffold_bytes / with_system) if with_system else None,
    }


def rows_for_table(calls: Iterable[dict[str, Any]], limit: int = 200) -> list[dict[str, Any]]:
    """One flat row per call, for rendering. Metadata only."""
    rows: list[dict[str, Any]] = []
    for call in list(calls)[-limit:]:
        if call.get("decision"):
            rows.append(
                {
                    "ts": call.get("ts", ""),
                    "host": call.get("host", ""),
                    "path": "-",
                    "status": "denied",
                    "ms": "-",
                    "model": "-",
                    "sampling": call.get("reason", ""),
                    "messages": "-",
                    "tokens": "-",
                }
            )
            continue
        req = call.get("req") or {}
        sampling = req.get("sampling") or {}
        usage = call.get("usage") or {}
        tokens = ""
        if usage:
            pin = usage.get("prompt_tokens", usage.get("input_tokens"))
            pout = usage.get("completion_tokens", usage.get("output_tokens"))
            tokens = f"{pin}/{pout}" if pin is not None or pout is not None else ""
        rows.append(
            {
                "ts": call.get("ts", ""),
                "host": call.get("host", ""),
                "path": (call.get("path") or "")[:60],
                "status": call.get("status", ""),
                "ms": call.get("ms_total", ""),
                "model": req.get("model", ""),
                "sampling": ", ".join(
                    f"{k}={(req.get('sampling') or {})[k]}" for k in sorted(sampling)
                ),
                "messages": req.get("messages", ""),
                "tokens": tokens,
            }
        )
    return rows


def render_html(rows: list[dict[str, Any]], summary: dict[str, Any]) -> str:
    """A plain table, no JavaScript, no external assets."""
    head = (
        "<h2>Tunnel traffic</h2>"
        "<p>Metadata only. Request bodies are never stored or served by this view.</p>"
    )
    keys = (
        "calls",
        "denials",
        "prompt_tokens",
        "completion_tokens",
        "prompt_share",
        "mean_system_bytes",
        "calls_with_system",
        "calls_without_system",
    )
    facts = "".join(f"<li><b>{k}</b>: {summary.get(k)}</li>" for k in keys)
    hosts = ", ".join(f"{k} ({v})" for k, v in (summary.get("hosts") or {}).items()) or "-"
    denied = ", ".join(f"{k} ({v})" for k, v in (summary.get("denied_hosts") or {}).items()) or "-"
    cols = ("ts", "host", "path", "status", "ms", "model", "sampling", "messages", "tokens")
    thead = "".join(f"<th>{c}</th>" for c in cols)
    body = "".join(
        "<tr>" + "".join(f"<td>{r.get(c, '')}</td>" for c in cols) + "</tr>" for r in rows
    )
    return f"""{head}
<ul>{facts}<li><b>hosts</b>: {hosts}</li><li><b>denied</b>: {denied}</li></ul>
<table border="1" cellpadding="4" cellspacing="0">
<thead><tr>{thead}</tr></thead><tbody>{body}</tbody></table>"""
