$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot
Write-Host "`nGAUGE - starting your drainage workspace" -ForegroundColor Cyan
$dockerReady = $false
if (Get-Command docker -ErrorAction SilentlyContinue) {
    & docker info *> $null
    $dockerReady = ($LASTEXITCODE -eq 0)
}
if ($dockerReady) {
    if (!(Test-Path '.env')) {
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $bytes = New-Object byte[] 32
        $rng.GetBytes($bytes)
        $databaseSecret = ([BitConverter]::ToString($bytes)).Replace('-','').ToLower()
        $rng.GetBytes($bytes)
        $workerSecret = ([BitConverter]::ToString($bytes)).Replace('-','').ToLower()
        "POSTGRES_PASSWORD=$databaseSecret`nGAUGE_WORKER_TOKEN=$workerSecret" | Set-Content -Encoding ASCII '.env'
        $rng.Dispose()
    } elseif (!(Select-String -Path '.env' -Pattern '^POSTGRES_PASSWORD=' -Quiet)) {
        Write-Host 'This folder already has a manual database configuration. Using the manual setup.'
        $dockerReady = $false
    }
}
if ($dockerReady) {
    & docker compose up --build -d
    if ($LASTEXITCODE -ne 0) { throw 'Docker startup failed. Run docker compose logs, or follow README.md.' }
    Write-Host 'Waiting for the API and database...' -ForegroundColor Cyan
    $ready = $false
    for ($i=0; $i -lt 60; $i++) {
        try { $r = Invoke-RestMethod 'http://localhost:8080/api/v1/health' -TimeoutSec 2; if ($r.status -eq 'ok') { $ready=$true; break } } catch {}
        Start-Sleep -Seconds 2
    }
    if (!$ready) { throw 'Startup is taking longer than expected. Check docker compose logs api worker.' }
    Start-Process 'http://localhost:8080'
    Write-Host 'Gauge is running at http://localhost:8080. Stop with: docker compose stop' -ForegroundColor Green
    exit 0
}
Write-Host 'Docker is unavailable. Checking the native Windows setup...' -ForegroundColor Yellow
if (!(Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install 64-bit Python 3.12 from python.org, then run Start-Gauge.cmd again. See README.md for the PostgreSQL/PostGIS prerequisite.' }
& py -3.12 -c "import struct; assert struct.calcsize('P') == 8"
if ($LASTEXITCODE -ne 0) { throw '64-bit Python 3.12 is required. Install it, then retry.' }
if (!(Test-Path '.venv\Scripts\python.exe')) {
    & py -3.12 -m venv '.venv'
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
$pythonExe = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (!(Test-Path '.venv\gauge-installed-0.4')) {
    & $pythonExe -m pip install -r 'backend\requirements-generation.txt'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check your Internet connection and the error above.' }
    New-Item '.venv\gauge-installed-0.4' -ItemType File -Force | Out-Null
}
$frontendBuild = 'frontend\dist\index.html'
$needsBuild = !(Test-Path $frontendBuild)
if (!$needsBuild) {
    $builtAt = (Get-Item $frontendBuild).LastWriteTimeUtc
    $sources = @(Get-ChildItem 'frontend\src' -Recurse -File) + @(Get-Item 'frontend\package.json', 'frontend\package-lock.json', 'frontend\vite.config.ts', 'frontend\tsconfig.json')
    $needsBuild = @($sources | Where-Object { $_.LastWriteTimeUtc -gt $builtAt }).Count -gt 0
}
if ($needsBuild) {
    if (!(Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Install Node.js 22 or newer, then retry. It is required to build the Git checkout frontend.' }
    Push-Location 'frontend'
    try {
        & npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Review the error above.' }
    } finally { Pop-Location }
}
if (!(Test-Path '.env')) {
    Write-Host 'PostgreSQL with the PostGIS extension must be installed. The next step creates a dedicated Gauge database and application role.' -ForegroundColor Cyan
    & $pythonExe 'scripts\configure.py'
    if ($LASTEXITCODE -ne 0) { throw 'Database configuration did not finish. See README.md, then run this file again.' }
} elseif (!(Select-String -Path '.env' -Pattern '^DATABASE_URL=' -Quiet)) {
    throw 'This .env belongs to Docker mode. Start Docker Desktop and retry, or use a separate extracted folder for manual mode.'
}
& $pythonExe 'scripts\start.py'
if ($LASTEXITCODE -ne 0) { throw 'Gauge stopped because of an error. Read the message above.' }
