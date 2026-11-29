#!/usr/bin/env bash
# Turn an upstream clone into a task starting repo with no history to mine.
#
#   sanitize_repo.sh --src <clone> --rev <sha> --out <dir> --canary <guid>
#                    [--branch main] [--remove <glob>]... [--keyword <regex>]...
#                    [--overlay <dir>]
#
# - Exports the tracked files at <rev> (no .git, no untracked build output).
# - Deletes --remove globs (agent guides, CI caches, ...).
# - Copies --overlay files on top (repo docs the app repo doesn't have yet).
# - Writes .canary with the GUID (task files carry it too; source files stay
#   byte-identical so test-hash checks keep working).
# - Creates a single parentless commit with a fixed author/date on --branch:
#   no remotes, tags, reflog, stash or packed refs.
# - Reports --keyword hits for a human to review (answer leaks, e.g. "ksp").
# - Verifies the result and exits non-zero if any check fails.
set -euo pipefail

branch=main
removes=()
keywords=()
overlay=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --src) src=$2; shift 2 ;;
    --rev) rev=$2; shift 2 ;;
    --out) out=$2; shift 2 ;;
    --canary) canary=$2; shift 2 ;;
    --branch) branch=$2; shift 2 ;;
    --remove) removes+=("$2"); shift 2 ;;
    --keyword) keywords+=("$2"); shift 2 ;;
    --overlay) overlay=$2; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
: "${src:?--src required}" "${rev:?--rev required}" "${out:?--out required}" "${canary:?--canary required}"

if [[ -e "$out" ]]; then
  echo "refusing to overwrite existing $out" >&2
  exit 2
fi
mkdir -p "$out"
git -C "$src" archive --format=tar "$rev" | tar -x -C "$out"

for pattern in "${removes[@]+"${removes[@]}"}"; do
  # Globs are relative to the repo root; ** is supported via find -path.
  find "$out" -path "$out/$pattern" -prune -exec rm -rf {} +
done

[[ -n $overlay ]] && cp -R "$overlay/." "$out/"

printf '%s\n' "$canary" > "$out/.canary"

export GIT_AUTHOR_NAME=task-author GIT_AUTHOR_EMAIL=tasks@example.invalid
export GIT_COMMITTER_NAME=$GIT_AUTHOR_NAME GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL
export GIT_AUTHOR_DATE="2000-01-01T00:00:00Z" GIT_COMMITTER_DATE="2000-01-01T00:00:00Z"
git -C "$out" init -q -b "$branch"
git -C "$out" add -A
git -C "$out" -c commit.gpgsign=false commit -q -m "Initial commit"
git -C "$out" reflog expire --expire=now --all
git -C "$out" gc -q --prune=now

fail=0
check() { if ! eval "$2"; then echo "FAIL: $1" >&2; fail=1; fi; }
check "exactly one commit" '[[ $(git -C "$out" rev-list --all | wc -l) -eq 1 ]]'
check "commit has no parent" '[[ -z $(git -C "$out" rev-list --parents -n1 HEAD | cut -s -d" " -f2) ]]'
check "no remotes" '[[ -z $(git -C "$out" remote) ]]'
check "no tags" '[[ -z $(git -C "$out" tag) ]]'
check "single branch" '[[ $(git -C "$out" for-each-ref refs/heads | wc -l) -eq 1 ]]'
check "no stash" '! git -C "$out" rev-parse -q --verify refs/stash >/dev/null'
check "no upstream objects" '[[ $(git -C "$out" count-objects -v | awk "/^count:/{print \$2}") -eq 0 ]]'
check "canary committed" 'git -C "$out" cat-file -e HEAD:.canary'
for pattern in "${removes[@]+"${removes[@]}"}"; do
  check "removed $pattern" '[[ -z $(find "$out" -path "$out/$pattern" -print -quit) ]]'
done

if [[ ${#keywords[@]} -gt 0 ]]; then
  echo "--- keyword hits (review for answer leaks) ---"
  for kw in "${keywords[@]}"; do
    hits=$(git -C "$out" grep -I -l -i -E "$kw" -- . ':!.canary' | wc -l | tr -d ' ' || true)
    echo "$kw: $hits file(s)"
    git -C "$out" grep -I -n -i -E "$kw" -- . ':!.canary' | head -5 | sed 's/^/    /' || true
  done
fi

if [[ $fail -ne 0 ]]; then
  exit 1
fi
echo "OK: $out @ $(git -C "$out" rev-parse --short HEAD) (from $rev)"
