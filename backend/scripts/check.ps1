# Backend quality gates. Stops at the first failure. Starts no server.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (Get-Command uv -ErrorAction SilentlyContinue) {
    $uv = @('uv')
} else {
    $uv = @('python', '-m', 'uv')
}

function Invoke-Step {
    param([string[]]$Command)
    Write-Host "==> $($Command -join ' ')"
    $exe = $Command[0]
    $rest = @()
    if ($Command.Length -gt 1) { $rest = $Command[1..($Command.Length - 1)] }
    & $exe @rest
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Step failed with exit code ${LASTEXITCODE}: $($Command -join ' ')"
        exit $LASTEXITCODE
    }
}

Invoke-Step ($uv + @('sync', '--frozen'))
Invoke-Step ($uv + @('run', 'ruff', 'check', '.'))
Invoke-Step ($uv + @('run', 'ruff', 'format', '--check', '.'))
Invoke-Step ($uv + @('run', 'mypy', 'app'))
Invoke-Step ($uv + @('run', 'pytest'))
Write-Host 'Backend check passed.'
