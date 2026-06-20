param(
  [Parameter(Mandatory=$true)]
  [string]$DataRepoPath
)

$repo = (Resolve-Path -LiteralPath $DataRepoPath).Path
$projectRoot = Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$inside = & git -C $repo rev-parse --is-inside-work-tree 2>$null
if ($LASTEXITCODE -ne 0 -or $inside.Trim() -ne "true") {
  Write-Error "$DataRepoPath is not a Git work tree. Clone/create the private vault repo first."
  exit 1
}
$hooksRaw = (& git -C $repo rev-parse --git-path hooks).Trim()
if ([System.IO.Path]::IsPathRooted($hooksRaw)) {
  $hooks = $hooksRaw
} else {
  $hooks = Join-Path $repo $hooksRaw
}
New-Item -ItemType Directory -Force -Path $hooks | Out-Null
$hook = Join-Path $hooks "pre-commit"

@"
#!/bin/sh
PYTHON="$($python -replace '\\','/')"
if [ -x "`$PYTHON" ]; then
  "`$PYTHON" -m ai_kb.cli secret-scan --staged
  exit `$?
fi
if command -v gitleaks >/dev/null 2>&1; then
  gitleaks protect --staged --redact --verbose
  exit `$?
fi
if command -v detect-secrets >/dev/null 2>&1; then
  git diff --cached --name-only | xargs detect-secrets scan
  exit `$?
fi
echo "No secret scanner available; install project .venv or gitleaks." >&2
exit 1
"@ | Set-Content -Encoding UTF8 -NoNewline -LiteralPath $hook

Write-Host "Installed pre-commit hook at $hook"
