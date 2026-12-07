# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""helix-adapter: Portable constitutional wrapper for any AI model.

Wraps any inference backend with Helix epistemic markers, structured
receipts, and drift detection. Model-agnostic — swap Deepseek for
GPT-4o, Claude, or a local Llama without changing a line.
"""

from .adapter import DEFAULT_TEMPERATURE, HelixAdapter, ToolRefused
from .drift import compute_drift
from .journal import SessionJournal, leaf_hash, verify_merkle
from .markers import detect_nonstandard_markers, extract_claims, validate_response
from .merkle import MerkleTree
from .prompt import CONSTITUTIONAL_PROMPT, LANE_SYSTEM_PROMPT, MARKERS
from .receipt import canonicalize, make_receipt, receipt_hash_bytes, verify_receipt
from .session import DriftThreshold, HelixSession, JointReceipt
from .store import InMemoryReceiptStore, SQLiteReceiptStore

__all__ = [
    "ToolRefused",
    "HelixAdapter",
    "HelixSession",
    "MerkleTree",
    "SessionJournal",
    "leaf_hash",
    "verify_merkle",
    "JointReceipt",
    "DriftThreshold",
    "InMemoryReceiptStore",
    "SQLiteReceiptStore",
    "CONSTITUTIONAL_PROMPT",
    "DEFAULT_TEMPERATURE",
    "LANE_SYSTEM_PROMPT",
    "MARKERS",
    "extract_claims",
    "validate_response",
    "detect_nonstandard_markers",
    "make_receipt",
    "compute_drift",
    "canonicalize",
    "receipt_hash_bytes",
    "verify_receipt",
]
