<#
.SYNOPSIS
  One-time setup of PharmNetix on a new Windows 10/11 machine.

.DESCRIPTION
  1. Installs missing tools with winget: Git, Node.js LTS, uv (Python), Docker Desktop.
  2. Installs the JavaScript packages (npm ci) and the backend's Python packages (uv sync).
  3. Builds and starts the stack in Docker (PostgreSQL, Redis, API) and waits until it is ready.
  4. Optionally creates the first owner account.

  Safe to run again: steps that are already done are skipped.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\setup.ps1
  powershell -ExecutionPolicy Bypass -File .\setup.ps1 -SkipInstall   # tools already installed
#>
param(
    [switch]$SkipInstall,   # do not install tools, only check them
    [switch]$NoStart        # install packages but do not start Docker containers
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Compose = Join-Path $Root "infra\docker-compose.yml"

function Write-Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Write-Ok($text)   { Write-Host "    OK  $text" -ForegroundColor Green }
function Write-Warn2($text) { Write-Host "    !!  $text" -ForegroundColor Yellow }

function Test-Command($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Test-DockerRunning {
    # Through cmd so Docker's stderr never becomes a PowerShell error record.
    cmd /c "docker info >nul 2>&1"
    return ($LASTEXITCODE -eq 0)
}

function Update-SessionPath {
    # Pick up PATH changes made by installers without opening a new terminal.
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
    foreach ($extra in @("$env:ProgramFiles\nodejs", "$env:ProgramFiles\Git\cmd",
                         "$env:ProgramFiles\Docker\Docker\resources\bin", "$env:USERPROFILE\.local\bin")) {
        if ((Test-Path $extra) -and ($env:Path -notlike "*$extra*")) { $env:Path += ";$extra" }
    }
}

function Install-Tool($command, $wingetId, $label) {
    if (Test-Command $command) { Write-Ok "$label found"; return $false }
    if ($SkipInstall) { throw "$label is missing. Install it, or run without -SkipInstall." }
    if (-not (Test-Command "winget")) {
        throw "winget is not available. Install 'App Installer' from the Microsoft Store, or install $label manually."
    }
    Write-Host "    Installing $label ..."
    winget install --id $wingetId --exact --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) { throw "winget could not install $label (exit $LASTEXITCODE)." }
    Update-SessionPath
    Write-Ok "$label installed"
    return $true
}

Write-Host "PharmNetix setup" -ForegroundColor White
Update-SessionPath

# ---- 1. tools -----------------------------------------------------------------------------
Write-Step "Checking tools"
$null = Install-Tool "git" "Git.Git" "Git"
$null = Install-Tool "node" "OpenJS.NodeJS.LTS" "Node.js LTS"
$null = Install-Tool "uv" "astral-sh.uv" "uv (Python manager)"
$dockerNew = Install-Tool "docker" "Docker.DockerDesktop" "Docker Desktop"

$nodeVersion = [version]((node -v).TrimStart("v"))
$nodeOk = ($nodeVersion.Major -eq 20 -and $nodeVersion.Minor -ge 19) -or
          ($nodeVersion.Major -eq 22 -and $nodeVersion.Minor -ge 12) -or
          ($nodeVersion.Major -gt 22)
if (-not $nodeOk) {
    throw "Node.js $nodeVersion is too old. Vite needs 20.19+ or 22.12+. Run: winget upgrade OpenJS.NodeJS.LTS"
}
Write-Ok "Node.js $nodeVersion"

if ($dockerNew) {
    Write-Warn2 "Docker Desktop was just installed. It needs WSL 2 and usually a restart."
    Write-Warn2 "Restart Windows, open Docker Desktop once (accept its terms), then run this script again."
    exit 0
}

# ---- 2. packages --------------------------------------------------------------------------
Write-Step "Installing JavaScript packages (npm ci)"
Push-Location $Root
try {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
} finally { Pop-Location }
Write-Ok "node_modules ready"

Write-Step "Installing backend Python packages (uv sync)"
Push-Location (Join-Path $Root "backend")
try {
    uv sync
    if ($LASTEXITCODE -ne 0) { throw "uv sync failed." }
} finally { Pop-Location }
Write-Ok "backend\.venv ready (Python 3.12, downloaded by uv if needed)"

if ($NoStart) {
    Write-Host "`nDone (containers not started because of -NoStart)." -ForegroundColor Green
    exit 0
}

# ---- 3. docker stack ----------------------------------------------------------------------
Write-Step "Starting Docker"
if (-not (Test-DockerRunning)) {
    $desktop = "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $desktop) { Start-Process $desktop }
    Write-Host "    Waiting for Docker Desktop to start (up to 3 minutes) ..."
    $deadline = (Get-Date).AddMinutes(3)
    do {
        Start-Sleep -Seconds 5
        $up = Test-DockerRunning
    } while (-not $up -and (Get-Date) -lt $deadline)
    if (-not $up) { throw "Docker is not running. Open Docker Desktop, wait until it says 'Running', then run this script again." }
}
Write-Ok "Docker is running"

Write-Step "Building and starting PostgreSQL, Redis and the API (first time takes a few minutes)"
docker compose -f $Compose up -d --build
if ($LASTEXITCODE -ne 0) { throw "docker compose failed." }

Write-Host "    Waiting for the API (database migrations run automatically) ..."
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/ready" -TimeoutSec 3
        if ($r.status -eq "ready") { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 3
}
if (-not $ready) {
    throw "The API did not become ready. See the logs: docker compose -f infra\docker-compose.yml logs api"
}
Write-Ok "API ready at http://127.0.0.1:8000/api/v1/docs"

# ---- 4. first owner account ---------------------------------------------------------------
Write-Step "Owner account"
$answer = Read-Host "    Create the first owner account now? (y/N)"
if ($answer -match "^[yY]") {
    $username = Read-Host "    Username (e.g. owner)"
    $fullName = Read-Host "    Full name"
    docker compose -f $Compose exec api python -m app.cli create-owner --username $username --full-name $fullName
} else {
    Write-Host "    Skipped. Later: docker compose -f infra\docker-compose.yml exec api python -m app.cli create-owner --username owner --full-name `"Your Name`""
}

Write-Host "`nSetup complete." -ForegroundColor Green
Write-Host "  Start the admin portal:  npm run dev:admin   then open http://localhost:5173"
Write-Host "  Stop the stack:          docker compose -f infra\docker-compose.yml down"
Write-Host "  Run backend tests:       cd backend; uv run pytest"
