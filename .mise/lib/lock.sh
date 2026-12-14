lock_scripts() {
  local script
  while IFS= read -r script; do
    uv lock "$@" --script "$script"
  done < <(grep -lr '^# /// script' .mise/tasks)
}

lock_window() {
  grep -Eq "$2" "$1" 2> /dev/null || { echo "$1 does not match $2" >&2; return 1; }
}

lock_windows() {
  local script status=0
  lock_window pyproject.toml '^exclude-newer +=  *"3 days"$' || status=1
  lock_window .mise/bunfig.toml '^minimumReleaseAge +=  *259200$' || status=1
  lock_window .mise/config.toml '^minimum_release_age +=  *"3d"$' || status=1
  while IFS= read -r script; do
    lock_window "$script" '^# exclude-newer +=  *"3 days"$' || status=1
  done < <(grep -lr '^# /// script' .mise/tasks)
  return "$status"
}
