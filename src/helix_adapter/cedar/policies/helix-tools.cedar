// Helix action-plane policy — the two tools goose can call.
//
// Fail-closed: Cedar denies unless something explicit permits, so every command not named here
// is refused by the policy rather than by a list inside the tool. That ordering is the point of
// this file — the tool's own allowlist stays as defence in depth, but the authority is here, and
// the ledger records this file's hash on every row it seals.
//
// Each binary is written as `== "b" || like "b *"`: argv is split and executed without a shell,
// so a space is what separates a binary from its arguments. `like "date *"` cannot match `datex`,
// and there is no shell to smuggle a second command through.

// ── Read-only commands ────────────────────────────────────────────────────

// @id: TOOLS-01-allow-readonly-command
permit(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when {
    context.command == "basename" || context.command like "basename *"
    || context.command == "cat" || context.command like "cat *"
    || context.command == "cut" || context.command like "cut *"
    || context.command == "date" || context.command like "date *"
    || context.command == "df" || context.command like "df *"
    || context.command == "dirname" || context.command like "dirname *"
    || context.command == "du" || context.command like "du *"
    || context.command == "echo" || context.command like "echo *"
    || context.command == "file" || context.command like "file *"
    || context.command == "find" || context.command like "find *"
    || context.command == "free" || context.command like "free *"
    || context.command == "git" || context.command like "git *"
    || context.command == "grep" || context.command like "grep *"
    || context.command == "head" || context.command like "head *"
    || context.command == "hostname" || context.command like "hostname *"
    || context.command == "id" || context.command like "id *"
    || context.command == "ls" || context.command like "ls *"
    || context.command == "nproc" || context.command like "nproc *"
    || context.command == "pwd" || context.command like "pwd *"
    || context.command == "sha256sum" || context.command like "sha256sum *"
    || context.command == "sort" || context.command like "sort *"
    || context.command == "stat" || context.command like "stat *"
    || context.command == "tail" || context.command like "tail *"
    || context.command == "tr" || context.command like "tr *"
    || context.command == "uname" || context.command like "uname *"
    || context.command == "uptime" || context.command like "uptime *"
    || context.command == "wc" || context.command like "wc *"
    || context.command == "whoami" || context.command like "whoami *"
};

// ── Mutating git is refused although `git` itself is permitted ───────────
//
// Forbid wins over permit in Cedar, which is what makes this work: `git log` may run, nothing
// that changes a repository or talks to a remote may.

// @id: TOOLS-02-refuse-git-mutating
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when {
    context.command like "git add*"
    || context.command like "git am*"
    || context.command like "git apply*"
    || context.command like "git branch*"
    || context.command like "git checkout*"
    || context.command like "git clean*"
    || context.command like "git commit*"
    || context.command like "git config*"
    || context.command like "git init*"
    || context.command like "git merge*"
    || context.command like "git mv*"
    || context.command like "git push*"
    || context.command like "git rebase*"
    || context.command like "git remote*"
    || context.command like "git reset*"
    || context.command like "git restore*"
    || context.command like "git rm*"
    || context.command like "git switch*"
    || context.command like "git tag*"
};

// ── Reading credentials is not "read-only" in any useful sense ───────────
//
// The binary allowlist says `cat` is safe; it says nothing about the argument. Keys and private
// material are refused by path, because a read is how they leave.

// @id: TOOLS-03-refuse-ssh-and-shadow
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when {
    context.command like "*/.ssh/*"
    || context.command like "*etc/shadow*"
    || context.command like "*etc/sudoers*"
    || context.command like "*/.aws/*"
    || context.command like "*/.gnupg/*"
    || context.command like "*/.config/helix/*"
    || context.command like "*.env"
    || context.command like "*helix-sidecar.env*"
};

// ── A read that walks the filesystem is not the read the allowlist imagined ──
//
// `find` reaches a file without naming its directory, so the credential rule above never sees the
// path: `find ~ -name core_key* -exec cat {} +` printed a private key while matching no pattern in
// this file. Belt to the executor's braces, since the executor is where the argv is known.

// @id: TOOLS-04-refuse-find-exec-and-delete
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when {
    context.command like "*-exec*"
    || context.command like "*-delete*"
    || context.command like "*-fprint*"
    || context.command like "*-fls*"
    || context.command like "*-ok *"
};

// Key material by name, so a key outside a credential directory is still refused.

// @id: TOOLS-05-refuse-private-key-material-in-command
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_run_command",
    resource is Helix::Environment
)
when {
    context.command like "*id_rsa*"
    || context.command like "*id_ed25519*"
    || context.command like "*id_ecdsa*"
    || context.command like "*id_dsa*"
    || context.command like "*authorized_keys*"
    || context.command like "*.pem*"
    || context.command like "*.ssh*"
    || context.command like "*.aws*"
    || context.command like "*.gnupg*"
};

// ── Repo reads, sealed like everything else ──────────────────────────────
//
// read_repo_file arrived before this policy existed and minted no receipt. It reads now through the
// same gate, so the permit is explicit rather than implied by absence. Confinement to the repo root
// is enforced in code with realpath — Cedar cannot compare one context string against another — and
// only a path that already passed that check reaches this decision, which is why the permit does not
// restate the root here.

// @id: TOOLS-06-read-repo-file
permit(
    principal is Helix::Agent,
    action == Helix::Action::"read_repo_file",
    resource is Helix::Environment
);

// @id: TOOLS-07-refuse-private-key-paths-on-read
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"read_repo_file",
    resource is Helix::Environment
)
when {
    context.path like "*/.ssh/*"
    || context.path like "*/id_rsa*"
    || context.path like "*/id_ed25519*"
    || context.path like "*.pem"
    || context.path like "*/.aws/*"
    || context.path like "*/.gnupg/*"
};

// ── File writes, confined to the sandbox ─────────────────────────────────

// @id: TOOLS-08-write-into-helix-sandbox
permit(
    principal is Helix::Agent,
    action == Helix::Action::"helix_write_file",
    resource is Helix::Environment
)
when {
    context.path like "*/.helix/sandbox/*"
};

// These are refused wherever the sandbox is: if it is ever moved into one of these trees, the
// forbid still wins.

// @id: TOOLS-09-refuse-writes-outside-sandbox
forbid(
    principal is Helix::Agent,
    action == Helix::Action::"helix_write_file",
    resource is Helix::Environment
)
when {
    context.path like "*/.ssh/*"
    || context.path like "/etc/*"
    || context.path like "/root/*"
    || context.path like "*/.hermes/*"
    || context.path like "*/.config/goose/*"
    || context.path like "*/.config/helix/*"
};
