"""Tunnel traffic view — metadata only, and the numbers that matter first.

These tests exist mostly to hold three promises: bodies are never served, credentials appear only
as a hash prefix, and "no system message" is not confused with "no data".
"""

from __future__ import annotations

import json

from helix_adapter import traffic


def _write(tmp_path, rows):
    path = tmp_path / "calls.jsonl"
    with path.open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return path


CALL_WITH_SYSTEM = {
    "ts": "2026-12-06T14:55:21.000+00:00",
    "client": "127.0.0.1",
    "method": "POST",
    "host": "api.deepseek.com",
    "path": "/v1/chat/completions",
    "tls": True,
    "status": 200,
    "ms_total": 900,
    "ms_first_byte": 500,
    "req": {
        "model": "deepseek-flash",
        "bytes": 78000,
        "json": True,
        "json_keys": ["messages", "model", "stream"],
        "sampling": {"max_tokens": 4096, "temperature": 0.0},
        "messages": 3,
        "roles": ["system", "user", "assistant"],
        "tools": 12,
        "system_bytes": 70000,
        "system_sha16": "abcdef0123456789",
    },
    "resp_bytes": 512,
    "usage": {"prompt_tokens": 19527, "completion_tokens": 2},
    "auth": {"header": "authorization", "present": True, "sha16": "b5fb92363112a5a1"},
}

CALL_NO_SYSTEM = {
    "ts": "2026-12-06T14:56:00.000+00:00",
    "host": "api.deepseek.com",
    "path": "/v1/models",
    "status": 200,
    "ms_total": 120,
    "req": {
        "model": "deepseek-flash",
        "bytes": 94,
        "json": True,
        "messages": 1,
        "sampling": {"max_tokens": 16},
    },
    "usage": {"prompt_tokens": 31, "completion_tokens": 16},
}

DENIED = {
    "ts": "2026-12-06T14:55:11.000+00:00",
    "decision": "deny",
    "reason": "host not allowlisted",
    "host": "api.github.com",
}


def test_read_calls_skips_malformed_lines(tmp_path):
    path = _write(tmp_path, [CALL_WITH_SYSTEM])
    with path.open("a") as fh:
        fh.write("not json at all\n")
        fh.write(json.dumps(CALL_NO_SYSTEM) + "\n")
    calls = traffic.read_calls(path)
    assert len(calls) == 2


def test_read_calls_missing_file_is_empty_not_an_error(tmp_path):
    assert traffic.read_calls(tmp_path / "nope.jsonl") == []


def test_summary_counts_denials_separately(tmp_path):
    path = _write(tmp_path, [CALL_WITH_SYSTEM, CALL_NO_SYSTEM, DENIED])
    summary = traffic.summarise(traffic.read_calls(path))
    assert summary["calls"] == 2
    assert summary["denials"] == 1
    assert summary["denied_hosts"] == {"api.github.com": 1}
    assert summary["models"] == {"deepseek-flash": 2}


def test_system_presence_is_not_confused_with_absence(tmp_path):
    path = _write(tmp_path, [CALL_WITH_SYSTEM, CALL_NO_SYSTEM])
    summary = traffic.summarise(traffic.read_calls(path))
    assert summary["calls_with_system"] == 1
    assert summary["calls_without_system"] == 1
    assert summary["mean_system_bytes"] == 70000


def test_prompt_share_exposes_the_scaffolding_ratio(tmp_path):
    path = _write(tmp_path, [CALL_WITH_SYSTEM])
    summary = traffic.summarise(traffic.read_calls(path))
    assert summary["prompt_tokens"] == 19527
    assert summary["completion_tokens"] == 2
    assert summary["prompt_share"] > 0.999


def test_rows_never_include_a_body_or_a_credential():
    rows = traffic.rows_for_table([CALL_WITH_SYSTEM, DENIED])
    blob = json.dumps(rows)
    assert "messages" in blob  # the count is present
    assert '"system_bytes"' not in blob  # the raw record is not copied through
    assert "b5fb92363112a5a1" not in blob  # no credential hash in the table either
    assert "not allowlisted" in blob  # the denial reason is reported


def test_html_renders_without_script_tags():
    html = traffic.render_html(
        traffic.rows_for_table([CALL_WITH_SYSTEM]), traffic.summarise([CALL_WITH_SYSTEM])
    )
    assert "<table" in html
    assert "<script" not in html.lower()
    assert "api.deepseek.com" in html
    assert "19,527" not in html  # no thousands separators invented
    assert "19527" in html


def test_empty_log_renders_summary_of_zeroes(tmp_path):
    path = _write(tmp_path, [])
    summary = traffic.summarise(traffic.read_calls(path))
    assert summary["calls"] == 0
    assert summary["prompt_share"] is None
    assert "<table" in traffic.render_html([], summary)
