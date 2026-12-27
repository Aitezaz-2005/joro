# Repository quality gates: frontend, backend, migration naming. Stops at the first failure.
# Starts no server. Placeholder VITE_ values are set only when unset so the build works from a clean checkout.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Set-DefaultEnv {
    param([string]$Name, [string]$Value)
    if (-not [Environment]::GetEnvironmentVariable($Name)) {
        [Environment]::SetEnvironmentVariable($Name, $Value, 'Process')
    }
}

Set-DefaultEnv 'VITE_API_BASE_URL' 'http://localhost:8000'
Set-DefaultEnv 'VITE_SUPABASE_URL' 'http://localhost:54321'
Set-DefaultEnv 'VITE_SUPABASE_ANON_KEY' 'placeholder-anon-key'

if (Get-Command uv -ErrorAction SilentlyContinue) { $uv = @('uv') } else { $uv = @('python', '-m', 'uv') }

function Invoke-Uv { $rest = @($uv | Select-Object -Skip 1); & $uv[0] @rest @args }

function Invoke-Step {
    param([string]$Label, [string]$Dir, [scriptblock]$Action)
    Write-Host "==> $Label"
    Push-Location $Dir
    try {
        & $Action
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Step failed with exit code ${LASTEXITCODE}: $Label"
            exit $LASTEXITCODE
        }
    } finally {
        Pop-Location
    }
}

Invoke-Step 'frontend: npm run check' (Join-Path $root 'frontend') { npm run check }
Invoke-Step 'backend: check' $root { & (Join-Path $root 'backend/scripts/check.ps1') }
Invoke-Step 'scripts: ruff check' $root { Invoke-Uv run --project backend ruff check scripts/tests }
Invoke-Step 'scripts: ruff format' $root { Invoke-Uv run --project backend ruff format --check scripts/tests }
Invoke-Step 'scripts: pytest' $root { Invoke-Uv run --project backend pytest scripts/tests }
Invoke-Step 'supabase: migration names' $root { python scripts/check-migrations.py }
Write-Host 'All checks passed.'
