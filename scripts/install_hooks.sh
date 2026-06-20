#!/bin/sh
# Install the ai-kb secret-scan pre-commit hook into a data repo (macOS / Linux).
# Usage: scripts/install_hooks.sh /path/to/knowledge-vault
set -eu

if [ "$#" -ne 1 ]; then
  echo "Usage: $0 <data-repo-path>" >&2
  exit 1
fi

REPO=$(cd "$1" && pwd)
PROJECT_ROOT=$(cd "$(dirname "$0")/.." && pwd)
PYTHON="$PROJECT_ROOT/.venv/bin/python"
if ! git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "$REPO is not a Git work tree. Clone/create the private vault repo first." >&2
  exit 1
fi
HOOK_DIR=$(git -C "$REPO" rev-parse --git-path hooks)
case "$HOOK_DIR" in
  /*) ;;
  *) HOOK_DIR="$REPO/$HOOK_DIR" ;;
esac
HOOK="$HOOK_DIR/pre-commit"

mkdir -p "$HOOK_DIR"

cat > "$HOOK" <<EOF
#!/bin/sh
PYTHON="$PYTHON"
if [ -x "\$PYTHON" ]; then
  "\$PYTHON" -m ai_kb.cli secret-scan --staged
  exit \$?
fi
if command -v gitleaks >/dev/null 2>&1; then
  gitleaks protect --staged --redact --verbose
  exit \$?
fi
if command -v detect-secrets >/dev/null 2>&1; then
  git diff --cached --name-only | xargs detect-secrets scan
  exit \$?
fi
echo "No secret scanner available; install project .venv or gitleaks." >&2
exit 1
EOF

chmod +x "$HOOK"
echo "Installed pre-commit hook at $HOOK"
