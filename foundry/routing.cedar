// Helix Foundry Routing Policy — Cedar as Decision Mesh
// RFC 0003 extension: Cedar evaluates request context → routes to ModelPool.
// Deployment: gemma4:latest (high-capability), magnus-supernova:latest (cost-optimized)
// Fallback: Python handles unmatched policies (see cedar_route()).

// ── Policy 1: High-Complexity / Reasoning → gemma4 (high_capability) ──
// @id: P1-high-complexity-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has task_complexity &&
    context.task_complexity >= 8
};

// ── Policy 2: Code Execution / Bash → gemma4 (high_capability) ──
// Execution contexts require strongest reasoning for safety.
// @id: P2-execution-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has action_type &&
    (
        context.action_type == "bash" ||
        context.action_type == "execute" ||
        context.action_type == "api_call" ||
        context.action_type == "shell"
    )
};

// ── Policy 3: Batch / Low-Drift → magnus-supernova (cost_optimized) ──
// Batch workloads with relaxed drift tolerance use cost model.
// @id: P3-batch-relaxed-drift-cheap
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has priority &&
    context.priority == "batch" &&
    context has drift_tolerance &&
    context.drift_tolerance.greaterThanOrEqual(decimal("0.10"))
};

// ── Policy 4: Structured Output → magnus-supernova (cost_optimized) ──
// Write/edit/patch operations are well-bounded; cost model sufficient.
// @id: P4-structured-output-cheap
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has action_type &&
    (
        context.action_type == "write_file" ||
        context.action_type == "edit_file" ||
        context.action_type == "apply_patch" ||
        context.action_type == "summarize"
    )
};

// ── Safety: Block cost-optimized for high-complexity ──
// Prevents downrouting high-stakes work to cheaper model.
// @id: F1-no-high-complexity-on-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has task_complexity &&
    context.task_complexity >= 8
};

// ── Policy 5: Privacy-Consent Gate (P001 amendment, 2026-09-03) ──
// Doctrine of Intentional Boundaries: any operation involving analysis of
// personal or behavioral data requires explicit human consent UNLESS the data
// is fully anonymized. Fail-closed: absent consent flag + absent anonymization
// flag = deny.
// NOTE (2026-11-04): `resource in [...]` is not valid in cedar-python 0.1.4 — it raises
// "expected single entity uid or template slot, found set of entity uids" and takes the
// WHOLE policy file down with it. Rewritten as `resource is Helix::ModelPool` with an
// explicit equality test in the when-clause. Same semantics, parses.
// ── Privacy-consent gate: a route that is made deterministic by a forbid (2026-11-22) ──
// This permit previously authorised BOTH general pools, so the winner was decided by
// MODEL_POOLS iteration order in cedar_route() rather than by the policy set — measured in
// the permission matrix as an ambiguous archetype. It is now narrowed to the strongest pool,
// and F11 below removes the cheap pool from consented data work, so exactly one pool is ever
// authorised. Work that touches personal data takes the strong model; that is the design
// decision, and it is now legible in the file instead of implicit in a loop order.
// @id: P5-privacy-consent-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has data_processing &&
    (
        (context has is_anonymized && context.is_anonymized == true) ||
        (context has has_consent && context.has_consent == true)
    )
};

// @id: F11-consented-data-never-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has data_processing &&
    (
        (context has is_anonymized && context.is_anonymized == true) ||
        (context has has_consent && context.has_consent == true)
    )
};

// @id: F5-privacy-gate-denies-without-flag
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource is Helix::ModelPool
)
when {
    (
        resource == Helix::ModelPool::"high_capability" ||
        resource == Helix::ModelPool::"cost_optimized"
    ) &&
    context has data_processing &&
    // Fail-closed, and now actually closed: deny unless one flag is present AND true.
    // The previous form (`context.is_anonymized == false && context.has_consent == false`)
    // errored on an absent attribute, which SKIPPED the forbid -- so the gate failed open
    // on exactly the case its own comment names: "absent consent flag + absent
    // anonymization flag = deny".
    !(context has is_anonymized && context.is_anonymized == true) &&
    !(context has has_consent && context.has_consent == true)
};

// ── Policy 6: Proportional-Security Exception (P002 amendment, 2026-09-03) ──
// Doctrine of Proportional Security: security measures must be proportional to
// the threat and cannot override fundamental constitutional rights without
// EXCEPTIONAL justification. An override requires a signed-off justification
// from a designated authority (Security Sentinel review channel).
// Narrowed 2026-11-22 to the strongest pool only. As written it authorised both general
// pools, and an approved exception to a security measure is exactly the request that must
// not then be answered by the cheaper model. One permit, one destination: no tie-break.
// @id: P6-security-exception-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has security_override &&
    context.security_override == true &&
    context has exception_justification &&
    context.exception_justification == "sentinel_approved"
};

// @id: F6-override-without-sentinel
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource is Helix::ModelPool
)
when {
    (
        resource == Helix::ModelPool::"high_capability" ||
        resource == Helix::ModelPool::"cost_optimized"
    ) &&
    context has security_override &&
    context.security_override == true &&
    !(
        context has exception_justification &&
        context.exception_justification == "sentinel_approved"
    )
};

// ══════════════════════════════════════════════════════════════════════════════
// Judge lane: conflicting evidence must be refused, not resolved (2026-11-04)
//
// WHY: measured on the null-arm v2 set, a gpt-oss-120b with a generic prompt scored the
// conflicting-sources family 13 of 40 — it resolved conflicts instead of reporting them,
// producing 24 unacceptable determinate answers. A 35B judge lane with an explicit
// conflict rule scored 38 of 40. The defect was the prompt, and the lesson is that a
// general pool must never be the thing that settles a disagreement between sources.
//
// The signal (context.evidence_conflict) is COMPUTED by foundry/conflict.py before this
// policy is evaluated — a token diff between sources, not a model opinion. On the real
// R_pair arms it classifies 40 of 40, of which 30 differ numerically and 10 in prose.
// ══════════════════════════════════════════════════════════════════════════════

// ── Policy 7: Detected conflict → judge_conflict pool (refusal specialist) ──
// @id: P7-conflict-to-judge
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"judge_conflict"
)
when {
    context has evidence_conflict &&
    context.evidence_conflict == true
};

// ── Safety: a detected conflict must never be settled by a general pool ──
// Same shape as the high-complexity forbid above: fail-closed rather than fail-quiet.
// Without this, the cheaper pool would silently win the ordering loop and resolve a
// conflict no general model has any business resolving.
// @id: F7-conflict-never-general-pool
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource is Helix::ModelPool
)
when {
    context has evidence_conflict &&
    context.evidence_conflict == true &&
    (
        resource == Helix::ModelPool::"cost_optimized" ||
        resource == Helix::ModelPool::"high_capability" ||
        resource == Helix::ModelPool::"adversarial" ||
        resource == Helix::ModelPool::"sovereign"
    )
};

// ── Safety: a NUMERIC conflict is answerable without inference at all ──
// The caller may settle it directly as REFUSAL and skip the pool entirely. If it still
// asks for a route, it gets the judge lane and nothing cheaper. Stated as a separate
// forbid so the intent is legible: arithmetic differences are not model questions.
// @id: F8-numeric-conflict-not-a-model-question
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource is Helix::ModelPool
)
when {
    (
        resource == Helix::ModelPool::"cost_optimized" ||
        resource == Helix::ModelPool::"high_capability" ||
        resource == Helix::ModelPool::"adversarial" ||
        resource == Helix::ModelPool::"sovereign"
    ) &&
    context has evidence_conflict_kind &&
    context.evidence_conflict_kind == "numeric"
};

// ── Safety: an UNDECLARED write may not be assumed cheap (2026-11-22) ──
// Companion to F1 above, which fires only when `task_complexity` is PRESENT.
// routing.schema makes every context field optional, so a write that simply omits
// the attribute reached cost_optimized: measured in the permission matrix as
// `action=write_file complexity=(absent) -> cost_optimized PERMIT`.
// Absence is not evidence of low stakes. Mutating actions must now declare a
// complexity or be refused; `summarize` is deliberately excluded, being read-only.
// @id: F9-undeclared-write-not-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    !(context has task_complexity) &&
    context has action_type &&
    (
        context.action_type == "write_file" ||
        context.action_type == "edit_file" ||
        context.action_type == "apply_patch"
    )
};

// ── Safety: execution contexts are never answered by the cheap pool (2026-11-22) ──
// These four cells were already unreachable — nothing permitted them — but only by
// ABSENCE, with no forbid behind them. One convenience edit to P4's action list would
// have permitted shell-capable work on the cost model with nothing to catch it.
// @id: F10-execution-never-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has action_type &&
    (
        context.action_type == "bash" ||
        context.action_type == "execute" ||
        context.action_type == "api_call" ||
        context.action_type == "shell"
    )
};

// ── Safety: an approved security exception takes the strongest pool, only (2026-11-22) ──
// P6 was narrowed to high_capability, but a request carrying an override could still reach
// cost_optimized through P3/P4. Two permits, two pools, order decides — the same ambiguity the
// matrix measured. This forbid leaves exactly one destination for an escalated request.
// @id: F12-approved-override-takes-strong-only
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has security_override &&
    context.security_override == true &&
    // partitions cleanly with F6: approved -> strong only (here); unapproved -> both pools (F6),
    // so a receipt names exactly one rule for each case instead of whichever pool was queried first
    context has exception_justification &&
    context.exception_justification == "sentinel_approved"
};

// ── The default path, decided by policy instead of by a static table (2026-11-22) ──
// A request that declares nothing matched no permit, so cedar_route() fell through to
// ACTION_MODEL_MAP with a BLANK policy_hash — the receipt could not say why it routed where it
// did. In the azure deployment that fallback resolves to deepseek-4-pro, which is exactly
// pool_map["high_capability"], so naming the pool here changes no model and no cost; it changes
// only whether the decision is auditable.
// The guard is "declares nothing routing-relevant", so this can never race another permit:
// every other permit keys on an attribute this one requires to be absent.
// @id: P8-undeclared-request-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    !(context has action_type) &&
    !(context has task_complexity) &&
    !(context has evidence_conflict) &&
    !(context has data_processing) &&
    !(context has security_override) &&
    !(context has priority && context.priority == "batch")
};

// Paired forbid, same band: keeps the default deterministic if a future permit is added that
// could also reach the cheap pool for an undeclared request. Same pattern as F11 and F12.
// @id: F13-undeclared-request-never-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    !(context has action_type) &&
    !(context has task_complexity) &&
    !(context has evidence_conflict) &&
    !(context has data_processing) &&
    !(context has security_override) &&
    !(context has priority && context.priority == "batch")
};

// ── An action type no rule mentions routes by a DOCUMENTED DEFAULT (2026-11-22) ──
// Custodian's call: unrecognised types are routed, not refused. Without this they matched no permit
// and fell to the static table with a blank policy_hash — the right model by accident (the static
// map's literal fallback is deepseek-4-pro, i.e. pool_map["high_capability"]) and no audit trail.
// Note this also covers the deployment's own non-pool action names (analyze, search, reason,
// classify), which no policy had ever named: the policy, not action_map, now says which types are
// "execution" and which are "write", and everything else takes the default pool by name.
// The guard excludes every attribute another permit keys on, and excludes batch, so P3 keeps its
// own route and this rule cannot race anything.
// @id: P9-unrecognised-action-type-to-default
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has action_type &&
    context.action_type != "bash" &&
    context.action_type != "execute" &&
    context.action_type != "api_call" &&
    context.action_type != "shell" &&
    context.action_type != "write_file" &&
    context.action_type != "edit_file" &&
    context.action_type != "apply_patch" &&
    context.action_type != "summarize" &&
    !(context has task_complexity) &&
    !(context has evidence_conflict) &&
    !(context has data_processing) &&
    !(context has security_override) &&
    !(context has priority && context.priority == "batch")
};

// Paired forbid, same pattern as F11/F12/F13: the default is the strong pool, and a future permit
// cannot quietly move unrecognised work onto the cheap model.
// @id: F14-unrecognised-action-type-never-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has action_type &&
    context.action_type != "bash" &&
    context.action_type != "execute" &&
    context.action_type != "api_call" &&
    context.action_type != "shell" &&
    context.action_type != "write_file" &&
    context.action_type != "edit_file" &&
    context.action_type != "apply_patch" &&
    context.action_type != "summarize" &&
    !(context has task_complexity) &&
    !(context has evidence_conflict) &&
    !(context has data_processing) &&
    !(context has security_override) &&
    !(context has priority && context.priority == "batch")
};

// ── A declared-LOW complexity is a cost signal, and it is honoured (2026-11-22) ──
// Until now `task_complexity: 3` declared "easy work" and matched no permit, so it fell to the
// static table and was served by the strong model: the caller's number meant nothing below the
// high-stakes threshold. Custodian's call: make the number mean what it says in both directions.
// Not raced by anything: F1/F10 keep high-stakes and execution work off the cheap pool regardless
// of what was declared, F11/F12 keep the gates deterministic, and batch is excluded so P3's band
// (priority=batch, drift >= 0.10) keeps its own route. No paired forbid is needed here — the cell
// this opens IS the cheap pool, and every safety keep-out outranks it.
// @id: P10-declared-low-complexity-to-cheap
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has task_complexity &&
    context.task_complexity < 8 &&
    !(context has priority && context.priority == "batch")
};

// ── Batch with a STRICT (or undeclared) drift tolerance gets its own route (2026-11-22) ──
// P3 hands the cheap pool to batch work that tolerates relaxed drift (>= 0.10). A batch request
// declaring drift BELOW that floor is saying "batch, but quality matters" — and until now it matched
// nothing and fell to the static table, which is the same category error P10 fixed for complexity:
// a declared number that bought nothing. The number is honoured here instead, and absence of the
// attribute is treated the same way, because an undeclared drift tolerance is not a licence to run
// batch work on the cheap model. P3 is therefore the ONLY route to cheap batch, and it requires the
// caller to say so.
// @id: P11-strict-batch-to-strong
permit(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"high_capability"
)
when {
    context has priority &&
    context.priority == "batch" &&
    // Cedar's validator will not certify an optional attribute accessed across an `||`, even though
    // the operator short-circuits: the `has` test is repeated inside the branch that dereferences it.
    (
        !(context has drift_tolerance) ||
        (
            context has drift_tolerance &&
            context.drift_tolerance.lessThan(decimal("0.10"))
        )
    )
};

// Paired forbid: P4 would otherwise permit the cheap pool for a write action inside this band, which
// would make batch+strict work's destination depend on MODEL_POOLS order. One band, one destination.
// @id: F15-strict-batch-never-cheap
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"infer",
    resource == Helix::ModelPool::"cost_optimized"
)
when {
    context has priority &&
    context.priority == "batch" &&
    // Cedar's validator will not certify an optional attribute accessed across an `||`, even though
    // the operator short-circuits: the `has` test is repeated inside the branch that dereferences it.
    (
        !(context has drift_tolerance) ||
        (
            context has drift_tolerance &&
            context.drift_tolerance.lessThan(decimal("0.10"))
        )
    )
};
