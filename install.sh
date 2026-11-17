#!/usr/bin/env bash
# Link the staff agents into ~/.claude/agents and the cos launcher into ~/.local/bin.
# The script skips a target that exists and is not a link, so it never overwrites your files.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
agents_dir="$HOME/.claude/agents"
bin_dir="$HOME/.local/bin"

mkdir -p "$agents_dir" "$bin_dir"

link() {
  local src="$1" dst="$2"
  if [ -e "$dst" ] && [ ! -L "$dst" ]; then
    echo "skip: $dst exists and is not a link"
    return
  fi
  ln -sfn "$src" "$dst"
  echo "link: $dst"
}

for f in "$here"/agents/*.md; do
  link "$f" "$agents_dir/$(basename "$f")"
done

chmod +x "$here/bin/cos"
link "$here/bin/cos" "$bin_dir/cos"
