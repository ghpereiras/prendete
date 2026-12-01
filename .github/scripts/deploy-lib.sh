#!/usr/bin/env bash
# Helpers for .github/workflows/deploy.yml. Sourced, not executed.

# Prints the commit a deployed service reports (the "commit" field of the JSON at $1), or nothing if it
# cannot be read: unreachable, not JSON, or a version from before the field existed.
deployed_commit() {
  curl -fsS --max-time 20 "$1?t=$(date +%s)" 2>/dev/null | jq -r '.commit // empty' 2>/dev/null || true
}

# Waits until the service at $1 reports commit $2 ($3 is its name, for the log). Render builds and migrates
# first, so this takes minutes; it gives up after 15.
wait_for_commit() {
  local url="$1" sha="$2" name="$3" i
  for i in $(seq 1 60); do
    if [ "$(deployed_commit "$url")" = "$sha" ]; then
      echo "$name is running $sha"
      return 0
    fi
    sleep 15
  done
  echo "::error::$name did not report commit $sha within 15 minutes"
  return 1
}

# Prints "true" if anything under the paths ($3...) differs between commits $1 and $2, "false" if not.
# With no usable base commit ($1 empty, or not in this clone) it prints "true": when in doubt, deploy.
changed_since() {
  local base="$1" sha="$2"
  shift 2
  if [ -z "$base" ] || ! git cat-file -e "${base}^{commit}" 2>/dev/null; then
    echo true
  elif git diff --quiet "$base" "$sha" -- "$@"; then
    echo false
  else
    echo true
  fi
}

# Calls a Render deploy hook ($1) for commit $2. The URL carries a secret key: never print it.
trigger_deploy() {
  local hook="$1" sha="$2" sep="?"
  [[ "$hook" == *"?"* ]] && sep="&"
  curl -fsS --max-time 30 -X POST -o /dev/null "${hook}${sep}ref=${sha}"
}
