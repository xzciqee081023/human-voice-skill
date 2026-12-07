#!/usr/bin/env bash
set -euo pipefail

TARGET="${1:-shared}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SRC="${REPO_ROOT}/skills/human-voice"

if [[ ! -d "$SKILL_SRC" ]]; then
  echo "Skill source directory not found: $SKILL_SRC" >&2
  exit 1
fi

install_one() {
  local key="$1"
  local dest="$2"
  mkdir -p "$(dirname "$dest")"
  rm -rf "$dest"
  cp -R "$SKILL_SRC" "$dest"
  find "$dest" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
  echo "[OK] Installed human-voice skill ($key) -> $dest"
}

case "$TARGET" in
  shared)      install_one "shared"      "${HOME}/.agents/skills/human-voice" ;;
  antigravity) install_one "antigravity" "${HOME}/.gemini/config/skills/human-voice" ;;
  codex)       install_one "codex"       "${HOME}/.codex/skills/human-voice" ;;
  claude)      install_one "claude"      "${HOME}/.claude/skills/human-voice" ;;
  cursor)      install_one "cursor"      "${HOME}/.cursor/skills/human-voice" ;;
  all)
    install_one "shared"      "${HOME}/.agents/skills/human-voice"
    install_one "antigravity" "${HOME}/.gemini/config/skills/human-voice"
    install_one "codex"       "${HOME}/.codex/skills/human-voice"
    install_one "claude"      "${HOME}/.claude/skills/human-voice"
    install_one "cursor"      "${HOME}/.cursor/skills/human-voice"
    ;;
  *)
    echo "Usage: $0 [shared|antigravity|codex|claude|cursor|all]" >&2
    exit 2
    ;;
esac
