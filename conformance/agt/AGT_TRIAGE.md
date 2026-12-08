# AGT AUDIT-COMPLIANCE-1.0 — which clauses can actually be executed

Source: `microsoft/agent-governance-toolkit`, `docs/specs/AUDIT-COMPLIANCE-1.0.md` (1.0-DRAFT).
**241 normative clauses** in 105 sections. Classification is per section; every clause in a
section inherits its class. Of the clauses:

- **29 executable** today (12 sections)
- **210 need harness work** (91 sections)
- **2 declarative** (2 sections)

| § | section | binding | clauses | class | evidence |
|---|---|---|---|---|---|
| 3.1 | System Context | pure | 7 | **X** | receipts + hash chain + merkle root |
| 3.4 | Threading Model | pure | 5 | **X** | journal lock + concurrency tests |
| 3.5 | Failure Semantics | pure | 4 | **X** | fail-closed evaluation tests |
| 4.1 | Agent OS Audit Entry | pure | 1 | **X** | receipt canonical schema |
| 4.2 | Default Implementation -- Agent OS `AuditEntry` | default | 1 | **X** | make_receipt |
| 4.3.1 | Additive Tamper-Evidence Fields | pure | 2 | **X** | receipt_hash_bytes excludes integrity fields |
| 4.4 | Entry Hash Computation | pure | 2 | **X** | canonicalize() + receipt_hash_bytes() |
| 4.5 | Environment Auto-Population | default | 1 | **D** | — |
| 5.1 | Backend Protocol | pure | 1 | **H** | — |
| 5.2 | Backend Requirements | pure | 4 | **H** | — |
| 5.3 | JSONL File Backend | default | 5 | **H** | — |
| 5.4 | In-Memory Backend | default | 2 | **H** | — |
| 5.5 | Logging Backend | default | 2 | **H** | — |
| 5.6 | Multi-Backend Fan-Out | pure | 5 | **H** | — |
| 6.1 | Schema Version | pure | 1 | **H** | — |
| 6.2 | Governance Event Kind Enumeration | pure | 1 | **H** | — |
| 6.3 | Governance Event Schema | pure | 1 | **H** | — |
| 6.4 | Event Immutability | pure | 1 | **X** | receipt immutability drill |
| 6.5 | Event Identity | pure | 2 | **H** | — |
| 7.1 | Sink Protocol | pure | 1 | **H** | — |
| 7.3 | Sink Behavioral Requirements | pure | 5 | **H** | — |
| 7.5 | Legacy Bridge -- AuditBackendSinkAdapter | default | 2 | **H** | — |
| 8.1 | Processing Model | pure | 1 | **H** | — |
| 8.2 | Configuration | pure | 1 | **H** | — |
| 8.3 | Backpressure Policy | pure | 4 | **H** | — |
| 8.4 | Circuit Breaker | pure | 4 | **H** | — |
| 8.5 | Worker Thread | default | 4 | **H** | — |
| 9.1 | Purpose | pure | 1 | **H** | — |
| 9.2 | Chain Structure | pure | 1 | **X** | receipt fields hash + chain_hash |
| 9.3 | Merkle Tree Construction | pure | 2 | **X** | MerkleTree.from receipts |
| 9.5 | Proof Generation | pure | 1 | **H** | — |
| 9.7 | Chain Verification | pure | 1 | **X** | verify_chain() |
| 10.1 | Supported Frameworks | pure | 1 | **H** | — |
| 10.2 | Compliance Control Schema | pure | 1 | **H** | — |
| 10.6 | Compliance Violation | pure | 1 | **H** | — |
| 10.7 | Compliance Report | pure | 1 | **H** | — |
| 10.8 | Score Calculation | pure | 1 | **H** | — |
| 10.9 | Compliance Check | pure | 1 | **H** | — |
| 10.10 | Violation Remediation | pure | 2 | **H** | — |
| 11.2 | Data Source Protocols | pure | 1 | **H** | — |
| 11.3 | BOM Field Categories | pure | 1 | **H** | — |
| 11.5 | Required BOM Fields | pure | 1 | **H** | — |
| 11.6 | Optional BOM Fields | pure | 1 | **H** | — |
| 11.8 | Reconstruction Algorithm | pure | 1 | **H** | — |
| 11.9 | Batch Reconstruction | pure | 2 | **H** | — |
| 12.1 | Purpose | pure | 1 | **H** | — |
| 12.2 | Event Types | pure | 1 | **H** | — |
| 12.4 | Event Immutability | pure | 1 | **H** | — |
| 12.5 | Event Bus Capacity | pure | 4 | **H** | — |
| 12.6 | Subscription Model | pure | 4 | **H** | — |
| 12.7 | Query Interface | pure | 1 | **H** | — |
| 13.2 | VFS Change Record | pure | 1 | **H** | — |
| 13.4 | Delta Hash Computation | pure | 1 | **H** | — |
| 13.5 | Chain Integrity | pure | 4 | **H** | — |
| 13.6 | Turn Counter | pure | 3 | **H** | — |
| 14.3.2 | verify(session_id, delta_engine) | pure | 1 | **H** | — |
| 14.4 | External Anchoring | pure | 2 | **H** | — |
| 15.3.1 | POST /api/v1/audit/log | pure | 4 | **H** | — |
| 15.3.2 | POST /api/v1/audit/batch | pure | 3 | **H** | — |
| 15.4 | Authentication and Authorization | pure | 4 | **H** | — |
| 15.5 | Rate Limiting | pure | 3 | **H** | — |
| 16.1 | Purpose | pure | 1 | **H** | — |
| 16.2 | OTel Logs Backend | pure | 1 | **H** | — |
| 16.3 | Attribute Namespace | pure | 1 | **H** | — |
| 16.4 | Event Domain and Name | pure | 1 | **H** | — |
| 16.6 | Metadata Promotion | pure | 1 | **H** | — |
| 16.7 | Conditional Import | default | 3 | **H** | — |
| 17.1 | Purpose | pure | 1 | **H** | — |
| 17.2 | JSON Log Format | pure | 1 | **H** | — |
| 17.3 | Governance Extension Fields | pure | 1 | **H** | — |
| 17.4 | Governance Logger Methods | pure | 1 | **H** | — |
| 17.5 | Logger Factory | pure | 3 | **H** | — |
| 18.3 | Flight Recorder Emitter | pure | 1 | **H** | — |
| 18.5 | Attribute Namespace | pure | 1 | **H** | — |
| 19.1 | Purpose | pure | 1 | **H** | — |
| 19.3 | Violation Handling | pure | 5 | **H** | — |
| 19.4 | Gym-Compatible Interface | pure | 1 | **H** | — |
| 19.5 | Metrics Collection | pure | 1 | **H** | — |
| 19.6 | Violation Record Schema | pure | 1 | **H** | — |
| 20.1 | Purpose | pure | 1 | **H** | — |
| 20.3.1 | Trace-Based Correlation | pure | 3 | **H** | — |
| 20.3.2 | Session-Based Correlation | pure | 3 | **H** | — |
| 20.3.3 | Agent-Based Correlation | pure | 3 | **H** | — |
| 20.3.4 | Causal Correlation | pure | 3 | **H** | — |
| 20.4 | CloudEvents Mapping | pure | 1 | **H** | — |
| 21.1 | Audit System Security Properties | pure | 6 | **H** | — |
| 21.2.4 | Timing Attacks on Verification | pure | 2 | **X** | hmac.compare_digest in verify_receipt |
| 21.3 | Cryptographic Requirements | pure | 4 | **H** | — |
| 21.4 | Access Control | pure | 4 | **H** | — |
| 21.5 | Data Protection | pure | 3 | **H** | — |
| 22.1.1 | Embedded (Single-Process) | pure | 1 | **H** | — |
| 22.1.2 | Sidecar | pure | 1 | **H** | — |
| 22.1.3 | Centralized | pure | 1 | **H** | — |
| 22.2 | Storage Backends | pure | 1 | **H** | — |
| 22.3 | Retention Management | pure | 5 | **H** | — |
| 22.4 | Monitoring | pure | 1 | **H** | — |
| 22.5 | High Availability | pure | 4 | **H** | — |
| 22.6 | Performance Requirements | pure | 4 | **H** | — |
| 22.7 | Disaster Recovery | pure | 2 | **H** | — |
| 23.1.1 | Level 1 -- Basic Audit | pure | 1 | **H** | — |
| 23.1.2 | Level 2 -- Governance Events | pure | 1 | **H** | — |
| 23.1.3 | Level 3 -- Full Compliance | pure | 1 | **H** | — |
| 23.2 | Conformance Declaration | pure | 1 | **D** | — |
| 23.3 | Extension Guidelines | pure | 4 | **H** | — |
| 24 | Appendices | pure | 25 | **H** | — |
