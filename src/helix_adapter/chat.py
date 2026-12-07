# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""helix-chat: interactive constitutional chat from the terminal.

Reads ~/.helix/config.json and starts a chat session.
Usage:
    helix-chat --demo            # no key, no network: the adapter over a canned fixture
    helix-chat                   # interactive, against the configured backend
    helix-chat "one-shot question"
"""

import json
import os
import sys
from pathlib import Path

from helix_adapter import HelixAdapter
from helix_adapter.adapter import DEFAULT_TEMPERATURE
from helix_adapter.drift import describe_coverage

HELIX_DIR = Path.home() / ".helix"
CONFIG_PATH = HELIX_DIR / "config.json"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        print("No config found.")
        print("  To see the adapter work right now, with no key and no network:  helix-chat --demo")
        print("  To point it at a real backend:                                  helix-setup")
        sys.exit(1)
    return json.loads(CONFIG_PATH.read_text())


def _client(endpoint: str, api_key: str):
    """Built lazily so `--demo` needs nothing beyond this package installed."""
    try:
        from openai import OpenAI
    except ModuleNotFoundError as exc:  # pragma: no cover - environment dependent
        print(
            "helix-chat needs the OpenAI client, which a normal install provides.\n"
            f"  missing module: {exc.name}\n"
            "  fix: pip install --upgrade helix-adapter    (or: pip install openai)\n"
            "  or see it work without any of it: helix-chat --demo"
        )
        sys.exit(1)
    return OpenAI(api_key=api_key, base_url=endpoint)


def main():
    if "--demo" in sys.argv[1:]:
        from .demo import run_demo

        return run_demo()

    config = load_config()
    endpoint = config.get("endpoint", "https://api.deepseek.com/v1")
    model = config.get("model", "deepseek-chat")
    api_key = config.get("api_key", "") or os.environ.get("DEEPSEEK_API_KEY", "")

    if not api_key:
        print("No API key found. Set DEEPSEEK_API_KEY or run: helix-setup")
        print("  …or see the adapter work with no key at all:  helix-chat --demo")
        sys.exit(1)

    client = _client(endpoint, api_key)

    def call_model(messages):
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=DEFAULT_TEMPERATURE,
            max_tokens=4096,
        )
        return resp.choices[0].message.content

    adapter = HelixAdapter(model_fn=call_model, model_name=model)

    # One-shot mode
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        result = adapter.chat(query)
        print(result.response)
        print()
        labels = ", ".join(f"{c['label']}" for c in result.claims)
        print(f"  [{labels}]  γ {result.drift:.3f}")
        return

    # Interactive mode
    import os as _os

    _os.system("")  # enable ANSI on Windows
    print(f"  ⚕ Helix Constitutional Chat  |  {model}")
    print("  " + "─" * 42)
    print("  Type /quit to exit. /json to see last receipt.\n")

    while True:
        try:
            msg = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if msg in ("/quit", "/exit", ""):
            break
        if msg == "/json":
            if adapter.history:
                print(json.dumps(adapter.history[-1], indent=2))
            else:
                print("  No messages yet.")
            continue

        result = adapter.chat(msg)
        print("\n" + result.response + "\n")

        # Epistemic marker summary
        counts = {}
        for c in result.claims:
            counts[c["label"]] = counts.get(c["label"], 0) + 1
        summary = " · ".join(f"{k} ×{v}" for k, v in sorted(counts.items()))
        print(f"  [{summary}]  {describe_coverage(result.drift)}")

        # Marker coverage visual
        d = result.drift
        if d < 0.10:
            gauge = "🟢"
        elif d < 0.17:
            gauge = "🟡"
        else:
            gauge = "🔴"
        print(f"  Marker coverage gauge: {gauge} {d:.3f}\n")


if __name__ == "__main__":
    main()
