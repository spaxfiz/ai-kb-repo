@echo off
REM ai-kb cold-start bootstrap (Windows).
REM Guides: GitHub vault repo -> clone -> config -> LLM credentials -> hook -> daily task.
REM Everything non-LLM gets a sensible default; you confirm or override.
setlocal enabledelayedexpansion

cd /d "%~dp0"
echo === ai-kb cold start (Windows) ===
echo.

REM --- 1. Python venv -------------------------------------------------------
if not exist ".venv\Scripts\python.exe" (
  echo [1/6] Creating virtual environment...
  python -m venv .venv || goto :fail
) else (
  echo [1/6] Virtual environment already exists.
)
set "PY=.venv\Scripts\python.exe"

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
if errorlevel 1 echo   Clone failed; create the repo manually and re-run.
goto :after_vault

:manual_vault
echo   gh CLI not found or not logged in. Do this manually:
echo     1^) On GitHub, create a PRIVATE repo named: ai-kb-vault
echo     2^) Copy its clone URL
set "URL="
set /p "URL=  Paste the clone URL (or leave blank to skip): "
if not "!URL!"=="" git clone "!URL!" "!VAULT!"
goto :after_vault

:have_vault
echo   Vault already a git repo at !VAULT!; using it.

:after_vault
if exist "!VAULT!" (
  "%PY%" -m ai_kb.cli configure --data-repo-path "!VAULT!" || goto :fail
  echo   data_repo_path set to !VAULT!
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
"%PY%" -m ai_kb.cli schedule

echo.
echo === Done. ===
echo - Review config.local.toml, especially [sources.*].paths for this machine.
echo - First manual run (no push): "%PY%" -m ai_kb.cli run --no-sync
goto :end

:fail
echo.
echo Bootstrap failed. See the error above.

:end
echo.
pause
endlocal
