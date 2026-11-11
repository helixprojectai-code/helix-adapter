# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""The hosted demo page: helixprojectai.com/chat.

WHY THIS EXISTS

The CLI demo (`helix_adapter.demo`) shows a labelled answer to someone who has already installed the
package and opened a terminal. The retail surface needs the same thing at a URL, because the plan's
acceptance test is a *reader*: a person who has never heard of Helix should be able to point at a
sentence and say what is evidence and what is inference.

WHAT IT IS, AND WHAT IT DELIBERATELY IS NOT

It is a static page generated from a real demo run. The answers come from `build_demo_adapter()`,
which is the same pipeline a live call goes through — the labels, the coverage figure and the
sealed receipt are produced by `HelixAdapter`, not by this module. What is a fixture is the
*model*, and the page says so in three places, because a demo that pretends to be a model would be
a lie told by the product whose whole claim is provenance.

It is NOT a chat service. A live one needs keys, quotas, abuse control, uptime and a privacy story;
the previous hosted widget was exactly that and was retired on 2026-11-10 for reasons that included
showing failures to visitors. A static page has no key to leak, no rate limit to spoof, and nothing
to be down. The interaction a reader gets is the disclosure, not a text box.

Design notes the tests enforce, because they are the product rather than the styling:

  * Every claim is rendered BESIDE its label, in the answer body (`<p class="claim claim-…">`).
  * Prose outside any marker is still shown, and is marked "no label" — dropping it would make the
    answer look better labelled than it is.
  * The receipt lives inside `<details>`, so the page leads with the answer and the record is one
    click away.
  * No JavaScript, no external requests, no fonts. The page is one file and works offline.

Usage:
    python -m helix_adapter.webdemo --out /path/to/chat/index.html
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

# What each label means, in retail words rather than house words. These are the sentences a
# stranger needs in order to point at a line and classify it: they sit in a legend above the
# answers, and they are the only place the vocabulary is defined on the page.
LABEL_MEANINGS = {
    "FACT": "something that can be checked against a source",
    "REASONED": "worked out from the statements above it, by arithmetic or inference",
    "HYPOTHESIS": "put forward as a possibility, not verified",
    "UNCERTAIN": "not known — the answer says so instead of guessing",
    "CONCLUSION": "what the answer recommends, given everything above it",
}

MARKER_RE = re.compile(r"\[(FACT|REASONED|HYPOTHESIS|UNCERTAIN|CONCLUSION)\]")

# Receipt fields shown in the canonical block. The prompt text is in the receipt too, and is
# truncated for display only — the sealed hash covers the whole record, which is the point of it.
RECEIPT_FIELDS = (
    "exchange_id",
    "timestamp",
    "model",
    "canonical_version",
    "drift_score",
    "drift_method",
    "constitutional_compliant",
    "hash",
)
PROMPT_PREVIEW = 320

# The canonical address, as the Custodian named it (2026-11-11: "go, project"). The same file is
# served on helixaiinnovations.ca/chat too, because both vhosts share one dist tree — so the page
# has to say which one is the address, or the two hosts compete as duplicates of each other.
CANONICAL_URL = "https://helixprojectai.com/chat/"


def escape(text: str) -> str:
    """HTML-escape text for a text node. Quotes are left alone: not in attribute position."""
    return html.escape(str(text), quote=False)


def build_exchanges() -> list[dict]:
    """Run the real demo adapter and return what the page needs. Only the model is faked."""
    from .demo import FIXTURES, build_demo_adapter

    adapter = build_demo_adapter()
    exchanges = []
    for question, _canned in FIXTURES:
        result = adapter.chat(question)
        exchanges.append(
            {
                "question": question,
                "response": result.response,
                "claims": list(result.claims),
                "drift": result.drift,
                "receipt": dict(result.receipt),
            }
        )
    return exchanges


def _segments(response: str) -> list[tuple[str | None, str]]:
    """Split an answer into (label, text) segments, keeping unlabelled prose as label None."""
    parts = MARKER_RE.split(response)
    out: list[tuple[str | None, str]] = []
    lead = parts[0].strip()
    if lead:
        out.append((None, lead))
    for i in range(1, len(parts) - 1, 2):
        label, text = parts[i], parts[i + 1].strip()
        if text:
            out.append((label, text))
    return out


def _claim_html(label: str | None, text: str) -> str:
    if label is None:
        return (
            '<p class="claim claim-none">'
            '<span class="lbl lbl-none">no label</span> '
            f"{escape(text)}</p>"
        )
    return (
        f'<p class="claim claim-{label.lower()}">'
        f'<span class="lbl lbl-{label.lower()}">{label}</span> '
        f"{escape(text)}</p>"
    )


def _coverage_html(drift: float, method: str) -> str:
    covered = max(0.0, min(1.0, 1.0 - float(drift)))
    return (
        '<p class="coverage">'
        f"<strong>{covered * 100:.0f}%</strong> of this answer carries a label. "
        f'The uncovered fraction is <span class="mono">drift {float(drift):.3f}</span>'
        f' (<span class="mono">{escape(method)}</span>: 0.000 means every statement is labelled, '
        "1.000 means none is).</p>"
    )


def _receipt_html(receipt: dict) -> str:
    short_hash = str(receipt.get("hash", ""))[:16]
    rows = []
    for field in RECEIPT_FIELDS:
        if field in receipt:
            rows.append(
                f'<div class="row"><span class="k">{escape(field)}</span>'
                f'<span class="v mono">{escape(receipt[field])}</span></div>'
            )

    prompt = str(receipt.get("constitutional_prompt", ""))
    prompt_note = ""
    if prompt:
        preview = prompt[:PROMPT_PREVIEW].replace("\n", " ").strip()
        prompt_note = (
            '<p class="note">The instructions the answer was produced under are recorded in '
            "the receipt as well. They are shown truncated here for length; the hash below was "
            "computed over the whole record, including the part not shown.</p>"
            f'<p class="prompt mono">{escape(preview)}…</p>'
        )

    body = json.dumps(
        {k: v for k, v in receipt.items() if k != "constitutional_prompt"},
        indent=2,
        ensure_ascii=False,
    )
    return (
        '<details class="receipt">'
        f"<summary>The receipt behind this answer — sealed record "
        f'<span class="mono">{escape(short_hash)}…</span></summary>'
        '<p class="note">This record was sealed when the answer was produced. Change one character '
        "of the answer and this hash no longer matches it — which is what makes the answer "
        "checkable by someone who was not here when it was made.</p>"
        f'<div class="rows">{"".join(rows)}</div>'
        f"{prompt_note}"
        f'<pre class="json mono">{escape(body)}</pre>'
        "</details>"
    )


def _legend_html() -> str:
    items = "".join(
        f'<li><span class="lbl lbl-{label.lower()}">{label}</span> — {escape(meaning)}</li>'
        for label, meaning in LABEL_MEANINGS.items()
    )
    return f'<ul class="legend">{items}</ul>'


def render_demo_page(exchanges: list[dict]) -> str:
    """Render the whole page. Deterministic: everything shown comes from the exchanges given."""
    models = []
    for ex in exchanges:
        model = str(ex["receipt"].get("model", ""))
        if model and model not in models:
            models.append(model)
    model_line = ", ".join(models) or "fixture:no-model"

    blocks = []
    for n, ex in enumerate(exchanges, 1):
        segs = _segments(ex["response"])
        rendered = "".join(_claim_html(label, text) for label, text in segs)
        blocks.append(
            '<section class="exchange">'
            f'<h3><span class="qnum">{n}</span> {escape(ex["question"])}</h3>'
            f'<div class="answer">{rendered}</div>'
            f"{_coverage_html(ex['drift'], str(ex['receipt'].get('drift_method', 'char')))}"
            f"{_receipt_html(ex['receipt'])}"
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>A labelled answer — Helix</title>
<link rel="canonical" href="{CANONICAL_URL}">
<meta name="description" content="Every sentence of this answer is marked as fact, inference,
hypothesis, unknown or conclusion, with a sealed receipt behind it.">
<style>
  :root {{
    --ink:#0f172a; --mid:#475569; --line:#e2e8f0; --accent:#1a365d; --bg:#f8fafc;
    --fact:#0e7490; --reasoned:#1d4ed8; --hypothesis:#a16207;
    --uncertain:#9f1239; --conclusion:#166534; --none:#64748b;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:#fff; color:var(--ink);
    font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width:46rem; margin:0 auto; padding:2.5rem 1.25rem 4rem; }}
  h1 {{ font-size:1.9rem; line-height:1.2; margin:0 0 .5rem; letter-spacing:-.02em; }}
  h2 {{ font-size:1.1rem; margin:2.5rem 0 .75rem; color:var(--accent); }}
  h3 {{ font-size:1rem; margin:0 0 .75rem; }}
  .lede {{ font-size:1.05rem; color:var(--mid); margin:0 0 1.75rem; }}
  .banner {{ background:var(--bg); border:1px solid var(--line);
    border-left:3px solid var(--accent); border-radius:6px; padding:.9rem 1.1rem;
    font-size:.92rem; color:var(--mid); margin:0 0 2rem; }}
  .banner strong {{ color:var(--ink); }}
  .legend {{ list-style:none; padding:0; margin:0 0 1rem; }}
  .legend li {{ padding:.3rem 0; font-size:.95rem; color:var(--mid); }}
  .exchange {{ border-top:1px solid var(--line); padding:1.75rem 0 1.25rem; }}
  .qnum {{ display:inline-block; width:1.5rem; height:1.5rem; line-height:1.5rem; text-align:center;
    background:var(--accent); color:#fff; border-radius:50%; font-size:.8rem; margin-right:.4rem; }}
  .claim {{ margin:0 0 .7rem; }}
  .lbl {{ display:inline-block; font-size:.68rem; font-weight:700; letter-spacing:.06em;
    padding:.12rem .45rem; border-radius:3px; vertical-align:.12em; margin-right:.35rem;
    border:1px solid currentColor; white-space:nowrap; }}
  .lbl-fact {{ color:var(--fact); }}
  .lbl-reasoned {{ color:var(--reasoned); }}
  .lbl-hypothesis {{ color:var(--hypothesis); }}
  .lbl-uncertain {{ color:var(--uncertain); }}
  .lbl-conclusion {{ color:var(--conclusion); }}
  .lbl-none {{ color:var(--none); border-style:dashed; font-weight:600; }}
  .claim-none {{ color:var(--mid); }}
  .coverage {{ font-size:.9rem; color:var(--mid); background:var(--bg); border-radius:6px;
    padding:.6rem .8rem; margin:1rem 0; }}
  details.receipt {{ margin:.75rem 0 0; border:1px solid var(--line); border-radius:6px;
    padding:.7rem .9rem; background:#fff; }}
  details.receipt summary {{ cursor:pointer; font-size:.9rem; color:var(--accent);
    font-weight:600; }}
  .note {{ font-size:.85rem; color:var(--mid); margin:.7rem 0; }}
  .rows {{ margin:.6rem 0; font-size:.85rem; }}
  .row {{ display:flex; gap:.75rem; border-bottom:1px solid var(--line); padding:.25rem 0; }}
  .row .k {{ color:var(--mid); min-width:12rem; }}
  .row .v {{ word-break:break-all; }}
  .mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }}
  .prompt {{ font-size:.78rem; color:var(--mid); background:var(--bg); padding:.6rem;
    border-radius:4px; overflow-wrap:anywhere; }}
  pre.json {{ font-size:.76rem; background:var(--bg); padding:.8rem; border-radius:4px;
    overflow-x:auto; max-height:22rem; margin:.6rem 0 0; }}
  .next {{ border-top:1px solid var(--line); margin-top:2.5rem; padding-top:1.5rem;
    font-size:.95rem; color:var(--mid); }}
  code {{ background:var(--bg); padding:.12rem .35rem; border-radius:3px; font-size:.88em; }}
  a {{ color:var(--accent); }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Every sentence here says what kind of sentence it is.</h1>
  <p class="lede">A model answered three questions. Each part of each answer is marked as fact,
  inference, hypothesis, unknown or conclusion — and each answer has a sealed receipt behind it.</p>

  <div class="banner">
    <strong>This is a demo of the instrument, not of a model.</strong>
    The "model" here is a canned fixture
    (<span class="mono">{escape(model_line)}</span>), not a live model; no API key was used and
    nothing left the machine that produced this page.
    What is real is everything around the words: the labels, the coverage figure and the receipt are
    produced by the same code a live call goes through.
  </div>

  <h2>How to read it</h2>
  {_legend_html()}
  <p class="note">Anything shown as <span class="lbl lbl-none">no label</span> is prose the detector
  could not classify. It is shown rather than hidden: an answer that quietly dropped its unlabelled
  sentences would look better than it is.</p>

  {"".join(blocks)}

  <div class="next">
    <p><strong>What this is.</strong> The pipeline on this page — the epistemic markers, the drift
    measurement, the sealed receipts — is the open-source <code>helix-adapter</code> package
    (<code>pip install helix-adapter</code>, Apache-2.0). The demo mode that produced this page is
    not in the published release yet; it ships with the next one, and it needs no key and no
    network.</p>
    <p>Why this matters: an answer you can point at is an answer that can be argued with.
    That is the whole product — and it is what an AI-governance audit is looking for.</p>
  </div>
</div>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the hosted demo page from a real demo run."
    )
    parser.add_argument("--out", help="write the page here (default: stdout)")
    args = parser.parse_args(argv)

    page = render_demo_page(build_exchanges())

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
        print(f"wrote {path} ({len(page):,} bytes)")
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
