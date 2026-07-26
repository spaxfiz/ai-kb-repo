@echo off
REM ai-kb cold-start bootstrap (Windows).
REM Guides: GitHub vault repo -> clone -> config -> LLM credentials -> hook -> daily task.
REM Everything non-LLM gets a sensible default; you confirm or override.
setlocal enabledelayedexpansion

cd /d "%~dp0"
echo === ai-kb cold start (Windows) ===
echo.

REM --- 1. Python venv -------------------------------------------------------
set "PYTHON_BIN="
where py >nul 2>&1
if not errorlevel 1 (
  py -3.12 -c "import sys" >nul 2>&1
  if not errorlevel 1 set "PYTHON_BIN=py -3.12"
)
if "!PYTHON_BIN!"=="" (
  where python >nul 2>&1
  if errorlevel 1 goto :python_fail
  python -c "import sys; raise SystemExit(sys.version_info < (3, 12))" >nul 2>&1
  if errorlevel 1 goto :python_fail
  set "PYTHON_BIN=python"
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/6] Creating virtual environment...
  !PYTHON_BIN! -m venv .venv || goto :fail
) else (
  ".venv\Scripts\python.exe" -c "import sys; raise SystemExit(sys.version_info < (3, 12))" >nul 2>&1
  if errorlevel 1 (
    echo [1/6] Existing virtual environment is older than Python 3.12; recreating it...
    rmdir /s /q .venv || goto :fail
    !PYTHON_BIN! -m venv .venv || goto :fail
  ) else (
    echo [1/6] Virtual environment already exists.
  )
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip --version >nul 2>&1
if errorlevel 1 "%PY%" -m ensurepip --upgrade >nul || goto :fail

echo [2/6] Installing dependencies...
"%PY%" -m pip install --upgrade pip >nul
"%PY%" -m pip install -e .[dev] || goto :fail

REM --- 2. Config skeleton ---------------------------------------------------
echo [3/6] Creating config.local.toml...
if not exist "config.local.toml" (
  "%PY%" -m ai_kb.cli setup >nul || goto :fail
)
if not exist "config.local.toml" (
  echo   Failed to create config.local.toml.
  goto :fail
)

REM --- 3. GitHub vault repo + clone ----------------------------------------
echo.
echo [4/6] Knowledge-base vault repo (private GitHub repo named ai-kb-vault).
set "DEFAULT_VAULT=%USERPROFILE%\ai-kb-vault"
set "VAULT="
set /p "VAULT=Where should the vault be cloned/created? [!DEFAULT_VAULT!]: "
if "!VAULT!"=="" set "VAULT=!DEFAULT_VAULT!"

git -C "!VAULT!" rev-parse --is-inside-work-tree >nul 2>&1
if not errorlevel 1 goto :have_vault
where gh >nul 2>&1
if errorlevel 1 goto :manual_vault
gh auth status >nul 2>&1
if errorlevel 1 goto :manual_vault

echo   gh detected. Creating private repo ai-kb-vault and cloning to !VAULT!...
gh repo create ai-kb-vault --private --clone=false
for /f "delims=" %%i in ('gh api user --jq .login') do set "OWNER=%%i"
git clone "https://github.com/!OWNER!/ai-kb-vault.git" "!VAULT!"
if errorlevel 1 (
  echo   Clone failed; create the repo manually and re-run.
  goto :fail
)
goto :after_vault

:manual_vault
echo   gh CLI not found or not logged in. Do this manually:
echo     1^) On GitHub, create a PRIVATE repo named: ai-kb-vault
echo     2^) Copy its clone URL
set "URL="
set /p "URL=  Paste the clone URL (or leave blank to skip): "
if "!URL!"=="" (
  echo   No vault repo configured; bootstrap cannot continue.
  goto :fail
)
git clone "!URL!" "!VAULT!" || goto :fail
goto :after_vault

:have_vault
echo   Vault already a git repo at !VAULT!; using it.

:after_vault
git -C "!VAULT!" rev-parse --is-inside-work-tree >nul 2>&1
if not errorlevel 1 (
  "%PY%" -m ai_kb.cli configure --data-repo-path "!VAULT!" || goto :fail
  echo   data_repo_path set to !VAULT!
) else (
  echo   Vault path is not a Git repository: !VAULT!
  goto :fail
)

REM --- 4. LLM credentials (optional) ---------------------------------------
echo.
echo [5/6] LLM for distillation/classification (optional, press Enter to skip).
echo   Uses LiteLLM. Leave api_base blank for the provider default; fill it for a
echo   third-party gateway/router.
set "ENABLE_LLM="
set /p "ENABLE_LLM=  Enable LLM now? [y/N]: "
if /i not "!ENABLE_LLM!"=="y" goto :llm_skip

set "API_BASE="
set /p "API_BASE=  api_base (blank = provider default): "
set "API_KEY="
set /p "API_KEY=  api_key: "
set "MODEL="
set /p "MODEL=  primary (distill) model [claude-sonnet-4]: "
if "!MODEL!"=="" set "MODEL=claude-sonnet-4"
"%PY%" -m ai_kb.cli configure --llm-enabled --api-base "!API_BASE!" --api-key "!API_KEY!" --model "!MODEL!" || goto :fail
echo   LLM enabled. filter/classify/evolve keep defaults (edit config.local.toml to change).
goto :llm_done

:llm_skip
echo   Skipped. Enable later with: "%PY%" -m ai_kb.cli configure --llm-enabled --api-key KEY

:llm_done

REM --- 5. Pre-commit hook + daily schedule ---------------------------------
echo.
echo [6/6] Installing secret-scan hook and daily scheduled task...
git -C "!VAULT!" rev-parse --is-inside-work-tree >nul 2>&1
if not errorlevel 1 (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\install_hooks.ps1" -DataRepoPath "!VAULT!"
) else (
  echo   No vault git repo yet; skipping hook. Run scripts\install_hooks.ps1 later.
)
"%PY%" -m ai_kb.cli setup
"%PY%" -m ai_kb.cli schedule || goto :fail

echo.
echo === Done. ===
echo - Review config.local.toml, especially [sources.*].paths for this machine.
echo - First manual run (no push): "%PY%" -m ai_kb.cli run --no-sync
goto :end

:fail
echo.
echo Bootstrap failed. See the error above.
goto :end

:python_fail
echo.
echo Python 3.12+ is required. Install it, then re-run bootstrap.

:end
echo.
pause
endlocal
