lock_scripts() {
  local script
  while IFS= read -r script; do
    uv lock "$@" --script "$script"
  done < <(grep -lr '^# /// script' .mise/tasks)
}

lock_window() {
  awk -v table="$2" -v window="$3" '
    FILENAME !~ /\.toml$/ { sub(/^# /, "") }
    /^\[/ { current = $0 }
    current == table && $0 ~ window { found = 1 }
    END { exit !found }
  ' "$1" 2> /dev/null || { echo "$1 does not match $3 under $2" >&2; return 1; }
}

lock_windows() {
  local script status=0
  lock_window pyproject.toml '[tool.uv]' '^exclude-newer +=  *"3 days"$' || status=1
  lock_window .mise/bunfig.toml '[install]' '^minimumReleaseAge +=  *259200$' || status=1
  lock_window .mise/config.toml '[settings]' '^minimum_release_age +=  *"3d"$' || status=1
  while IFS= read -r script; do
    lock_window "$script" '[tool.uv]' '^exclude-newer +=  *"3 days"$' || status=1
  done < <(grep -lr '^# /// script' .mise/tasks)
  return "$status"
}
