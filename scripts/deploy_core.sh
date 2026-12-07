#!/usr/bin/env bash
# Deploy the action plane to core, and leave a manifest the watchdog can check.
#
# The deployed extension is a *copy* — goose spawns `python3 ~/.local/bin/helix_action_mcp.py`
# — so it drifts from the repo the moment someone edits the repo and forgets this. That is not
# hypothetical: the copy on core was three revisions behind while every test passed locally, and
# the gate was armed in the source and absent in the thing actually running.
#
# The manifest is the answer to "is what runs what I tested": a hash of the package tree and of
# the extension, written next to the deployment, so the watchdog can compare it against the repo
# without needing to diff two machines every half hour.
#
# Usage: scripts/deploy_core.sh [--no-restart]
#   HELIX_TARGET   ssh target (default core)
#   HELIX_PYPATH   module root on the target (default /home/steve/helix/pkg)
#   HELIX_EXT      deployed extension path (default /home/steve/.local/bin/helix_action_mcp.py)
#   HELIX_REPO_EXT deployed read_repo path (default /home/steve/read_repo_mcp.py)
#   HELIX_UNITS    units to restart (default "goose-sidecar helix-inference-proxy helix-adapter-proxy")

set -euo pipefail

# Sorting must not depend on the locale: `sort` under a UTF-8 collation orders `_` and `.`
# differently from C, and two identical trees then hash differently and read as drift.
export LC_ALL=C

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
TARGET=${HELIX_TARGET:-core}
PYPATH=${HELIX_PYPATH:-/home/steve/helix/pkg}
EXT=${HELIX_EXT:-/home/steve/.local/bin/helix_action_mcp.py}
REPO_EXT=${HELIX_REPO_EXT:-/home/steve/read_repo_mcp.py}
# helix-adapter-proxy is the dsh lane's proxy and reads the SAME deployed tree via PYTHONPATH, so it is
# a consumer of this deployment rather than a second install. It was left out of this list once: a
# "successful" deploy updated the goose proxy and the watchdog reported no drift, while the dsh lane
# went on running the previous release. One tree, every consumer restarted.
UNITS=${HELIX_UNITS:-goose-sidecar helix-inference-proxy helix-adapter-proxy}
RESTART=1
[ "${1:-}" = "--no-restart" ] && RESTART=0

tree_hash() {
    # Paths are stripped before hashing: the two checkouts live in different places, and a
    # deployment that differs only by prefix is not drift.
    ( cd "$1" && find . -type f -name '*.py' -o -type f -name '*.cedar' -o -type f -name '*.schema' |
        grep -v __pycache__ | sort | xargs sha256sum 2>/dev/null |
        sed 's| \./| |' | sha256sum | cut -d' ' -f1 )
}

echo "== packaging $REPO/src/helix_adapter -> $TARGET:$PYPATH/helix_adapter"
rsync -az --delete "$REPO/src/helix_adapter/" "$TARGET:$PYPATH/helix_adapter/"

echo "== packaging $REPO/integrations/goose_mcp.py -> $TARGET:$EXT"
scp -q "$REPO/integrations/goose_mcp.py" "$TARGET:$EXT"

# read_repo is an extension too, and an undeployed edit is the failure this script exists to
# prevent — it was outside the manifest while it was outside the ledger. Both or neither.
echo "== packaging $REPO/integrations/read_repo_mcp.py -> $TARGET:$REPO_EXT"
scp -q "$REPO/integrations/read_repo_mcp.py" "$TARGET:$REPO_EXT"

LOCAL_TREE=$(tree_hash "$REPO/src/helix_adapter")
LOCAL_EXT=$(sha256sum "$REPO/integrations/goose_mcp.py" | cut -d' ' -f1)
LOCAL_REPO_EXT=$(sha256sum "$REPO/integrations/read_repo_mcp.py" | cut -d' ' -f1)
REMOTE_TREE=$(ssh "$TARGET" "cd $PYPATH/helix_adapter && find . -type f -name '*.py' -o -type f -name '*.cedar' -o -type f -name '*.schema' | grep -v __pycache__ | sort | xargs sha256sum 2>/dev/null | sed 's| \\./| |' | sha256sum | cut -d' ' -f1")
REMOTE_EXT=$(ssh "$TARGET" "sha256sum $EXT | cut -d' ' -f1")
REMOTE_REPO_EXT=$(ssh "$TARGET" "sha256sum $REPO_EXT | cut -d' ' -f1")

if [ "$LOCAL_TREE" != "$REMOTE_TREE" ] || [ "$LOCAL_EXT" != "$REMOTE_EXT" ] ||
    [ "$LOCAL_REPO_EXT" != "$REMOTE_REPO_EXT" ]; then
    echo "deploy verification FAILED" >&2
    echo "  package local=$LOCAL_TREE remote=$REMOTE_TREE" >&2
    echo "  extension local=$LOCAL_EXT remote=$REMOTE_EXT" >&2
    echo "  read_repo local=$LOCAL_REPO_EXT remote=$REMOTE_REPO_EXT" >&2
    exit 1
fi

ssh "$TARGET" "cat > $PYPATH/.deploy-manifest <<EOF
package_tree $LOCAL_TREE
extension $LOCAL_EXT
read_repo_tool $LOCAL_REPO_EXT
deployed_at $(date -u +%Y-%m-%dT%H:%M:%SZ)
by $(hostname)
EOF"

if [ "$RESTART" -eq 1 ]; then
    echo "== restarting $UNITS"
    # shellcheck disable=SC2086
    ssh "$TARGET" "sudo systemctl restart $UNITS && sleep 3 && systemctl is-active $UNITS"
fi

echo "== consumers of this tree (all restarted above)"
echo "   goose inference proxy  127.0.0.1:11436  PYTHONPATH=$PYPATH"
echo "   dsh lane proxy         127.0.0.1:11439  PYTHONPATH=$PYPATH"
echo "== deployed"
echo "   package   $LOCAL_TREE"
echo "   extension $LOCAL_EXT"
echo "   read_repo $LOCAL_REPO_EXT"
