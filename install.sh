#!/usr/bin/env bash
# Install the staff agents for Claude Code, OpenCode, or both.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
backend="${1:-both}"
bin_dir="$HOME/.local/bin"

if [ "$#" -gt 1 ]; then
  echo "Usage: ./install.sh [both|claude|opencode]" >&2
  exit 1
fi

case "$backend" in
  both|claude|opencode) ;;
  -h|--help)
    echo "Usage: ./install.sh [both|claude|opencode]"
    exit 0
    ;;
  *)
    echo "Unknown backend: $backend" >&2
    exit 1
    ;;
esac

if [ "$backend" != claude ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "OpenCode support needs python3. Use ./install.sh claude for Claude Code only." >&2
    exit 1
  fi
  python3 "$here/scripts/generate-opencode.py"
fi

mkdir -p "$bin_dir"

link() {
  local src="$1" dst="$2"
  if [ -L "$dst" ]; then
    if [ "$(readlink "$dst")" = "$src" ]; then
      echo "linked: $dst"
    else
      echo "skip: $dst points to another target"
    fi
    return
  fi
  if [ -e "$dst" ]; then
    echo "skip: $dst already exists"
    return
  fi
  ln -s "$src" "$dst"
  echo "link: $dst"
}

if [ "$backend" != opencode ]; then
  agents_dir="$HOME/.claude/agents"
  mkdir -p "$agents_dir"
  for f in "$here"/agents/*.md; do
    link "$f" "$agents_dir/$(basename "$f")"
  done
fi

if [ "$backend" != claude ]; then
  agents_dir="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/agents"
  mkdir -p "$agents_dir"
  for f in "$here"/.generated/opencode/agents/*.md; do
    link "$f" "$agents_dir/$(basename "$f")"
  done
  chmod +x "$here/bin/cos-opencode"
  link "$here/bin/cos-opencode" "$bin_dir/cos-opencode"
  if command -v opencode >/dev/null 2>&1 && opencode service status >/dev/null 2>&1; then
    opencode reload >/dev/null 2>&1 || true
  fi
fi

chmod +x "$here/bin/cos"
link "$here/bin/cos" "$bin_dir/cos"
