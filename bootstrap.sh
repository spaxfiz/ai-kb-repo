#!/bin/sh
# ai-kb cold-start bootstrap (macOS / Linux).
# Guides: GitHub vault repo -> clone -> config -> LLM credentials -> hook -> daily task.
# Everything non-LLM gets a sensible default; you confirm or override.
set -eu

cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"
echo "=== ai-kb cold start ($(uname -s)) ==="
echo

# --- 1. Python venv --------------------------------------------------------
PYTHON_BIN=""
for candidate in python3.12 python3; do
  if command -v "$candidate" >/dev/null 2>&1 \
    && "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' >/dev/null 2>&1; then
    PYTHON_BIN="$candidate"
    break
  fi
done
if [ -z "$PYTHON_BIN" ]; then
  echo "Python 3.12+ is required. Install it, then re-run bootstrap."
  exit 1
fi

if [ -x ".venv/bin/python" ] \
  && ! ".venv/bin/python" -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' >/dev/null 2>&1; then
  echo "[1/6] Existing virtual environment is older than Python 3.12; recreating it..."
  rm -rf .venv
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[1/6] Creating virtual environment..."
  "$PYTHON_BIN" -m venv .venv
else
  echo "[1/6] Virtual environment already exists."
fi
PY=".venv/bin/python"
if ! "$PY" -m pip --version >/dev/null 2>&1; then
  "$PY" -m ensurepip --upgrade >/dev/null
fi

echo "[2/6] Installing dependencies..."
"$PY" -m pip install --upgrade pip >/dev/null
"$PY" -m pip install -e '.[dev]'

# --- 2. Config skeleton ----------------------------------------------------
echo "[3/6] Creating config.local.toml..."
if [ ! -f "config.local.toml" ]; then
  "$PY" -m ai_kb.cli setup >/dev/null
fi
if [ ! -f "config.local.toml" ]; then
  echo "  Failed to create config.local.toml."
  exit 1
fi

# --- 3. GitHub vault repo + clone -----------------------------------------
echo
echo "[4/6] Knowledge-base vault repo (private GitHub repo named ai-kb-vault)."
DEFAULT_VAULT="$HOME/ai-kb-vault"
printf "Where should the vault be cloned/created? [%s]: " "$DEFAULT_VAULT"
read -r VAULT || VAULT=""
[ -z "$VAULT" ] && VAULT="$DEFAULT_VAULT"

if git -C "$VAULT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "  Vault already a git repo at $VAULT; using it."
elif command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  echo "  gh detected. Creating private repo ai-kb-vault and cloning to $VAULT..."
  gh repo create ai-kb-vault --private --clone=false || true
  OWNER="$(gh api user --jq .login)"
  git clone "https://github.com/$OWNER/ai-kb-vault.git" "$VAULT" \
    || { echo "  Clone failed. Create the repo manually, then re-run."; exit 1; }
else
  echo "  gh CLI not found or not logged in. Do this manually:"
  echo "    1) On GitHub, create a PRIVATE repo named: ai-kb-vault"
  echo "    2) Copy its clone URL (https://github.com/<you>/ai-kb-vault.git)"
  printf "  Paste the clone URL (or leave blank to skip): "
  read -r URL || URL=""
  if [ -n "$URL" ]; then
    git clone "$URL" "$VAULT" || { echo "  Clone failed; check the URL and re-run."; exit 1; }
  else
    echo "  No vault repo configured; bootstrap cannot continue."
    exit 1
  fi
fi

if git -C "$VAULT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  "$PY" -m ai_kb.cli configure --data-repo-path "$VAULT"
  echo "  data_repo_path set to $VAULT"
else
  echo "  Vault path is not a Git repository: $VAULT"
  exit 1
fi

# --- 4. LLM credentials (optional) ----------------------------------------
echo
echo "[5/6] LLM for distillation/classification (optional, can skip with Enter)."
echo "  Uses LiteLLM. Leave api_base blank for the provider default; fill it for a"
echo "  third-party gateway/router."
printf "  Enable LLM now? [y/N]: "
read -r ENABLE_LLM || ENABLE_LLM=""
case "$ENABLE_LLM" in
  [Yy]*)
    printf "  api_base (blank = provider default): "; read -r API_BASE || API_BASE=""
    printf "  api_key: "; read -r API_KEY || API_KEY=""
    printf "  primary (distill) model [claude-sonnet-4]: "; read -r MODEL || MODEL=""
    [ -z "$MODEL" ] && MODEL="claude-sonnet-4"
    "$PY" -m ai_kb.cli configure --llm-enabled --api-base "$API_BASE" --api-key "$API_KEY" --model "$MODEL"
    echo "  LLM enabled. filter/classify/evolve keep their defaults (edit config.local.toml to change)."
    ;;
  *)
    echo "  Skipped. LLM stays disabled; enable later with: $PY -m ai_kb.cli configure --llm-enabled --api-key ..."
    ;;
esac

# --- 5. Pre-commit hook + daily schedule ----------------------------------
echo
echo "[6/6] Installing secret-scan hook and daily scheduled task..."
if git -C "$VAULT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  sh scripts/install_hooks.sh "$VAULT"
else
  echo "  No vault git repo yet; skipping hook. Run scripts/install_hooks.sh <vault> later."
fi
"$PY" -m ai_kb.cli setup
"$PY" -m ai_kb.cli schedule

echo
echo "=== Done. ==="
echo "- Review config.local.toml, especially [sources.*].paths for this machine."
echo "- First manual run (no push): $PY -m ai_kb.cli run --no-sync"
echo
printf "Press Enter to finish... "
read -r _ || true
