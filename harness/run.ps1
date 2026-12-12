# Launcher for the M0 harness. Usage:  .\run.ps1 <subcommand> [options]     e.g.  .\run.ps1 selftest
#
# Why these settings:
#   * the engine's own venv python is used because it has pyyaml (the system python on PATH does not); nothing is installed;
#   * PYTHONHASHSEED=0 matches the tournament container (sandbox.py:294) and makes runs reproducible across processes;
#   * -B / PYTHONDONTWRITEBYTECODE stop Python writing __pycache__ folders into the engine repo;
#   * -s -P instead of -I, because -I (and -E) silently ignore PYTHONHASHSEED;
#   * GIT_OPTIONAL_LOCKS=0 keeps the read-only git queries from refreshing the repo's index.
# Override the interpreter with $env:HX_PYTHON if the engine venv lives elsewhere.
# (no $ErrorActionPreference = 'Stop': it would turn harmless warnings the harness prints on stderr into terminating errors)
$python = if ($env:HX_PYTHON) { $env:HX_PYTHON } else { Join-Path $PSScriptRoot '..\poker-bot\.venv\Scripts\python.exe' }
# the settings below are applied for this command only: the caller's variables and location are restored afterwards
$saved = @{}
foreach ($name in 'PYTHONHASHSEED', 'PYTHONDONTWRITEBYTECODE', 'GIT_OPTIONAL_LOCKS') { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
$here = Get-Location
$code = 1   # if python cannot even be started, report failure instead of exiting 0
try {
    $env:PYTHONHASHSEED = '0'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:GIT_OPTIONAL_LOCKS = '0'
    Set-Location $PSScriptRoot
    $global:LASTEXITCODE = $null   # so a stale value from an earlier command can never be mistaken for this run's result
    & $python -B -s -P (Join-Path $PSScriptRoot 'run.py') @args
    $code = if ($null -eq $LASTEXITCODE) { 1 } else { $LASTEXITCODE }   # python never ran => failure, not success
} finally {
    foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
    Set-Location $here
}
exit $code
