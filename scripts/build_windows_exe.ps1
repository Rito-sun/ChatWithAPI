param(
    [string]$PythonExe = ".venv\\Scripts\\python.exe",
    [string]$OutName = "chatgpt_like_app",
    [switch]$KillRunning = $true
)

$ErrorActionPreference = "Stop"

if (!(Test-Path $PythonExe)) {
    Write-Error "Python executable not found: $PythonExe"
}

& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r requirements.txt
& $PythonExe -m pip install pyinstaller

$distDir = "dist\\$OutName"
if (Test-Path $distDir) {
    Remove-Item -Recurse -Force $distDir
}
if (Test-Path "build") {
    Remove-Item -Recurse -Force "build"
}
if (Test-Path "$OutName.spec") {
    Remove-Item -Force "$OutName.spec"
}

& $PythonExe -m PyInstaller `
  --name $OutName `
  --onedir `
  --collect-all tiktoken `
  --add-data "frontend;frontend" `
  --add-data ".env.example;." `
  backend/run_exe.py

$releaseDir = "release\\$OutName"

if ($KillRunning) {
    Get-Process -Name $OutName -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

if (Test-Path $releaseDir) {
    $removed = $false
    for ($i = 0; $i -lt 5; $i++) {
        try {
            Remove-Item -Recurse -Force $releaseDir -ErrorAction Stop
            $removed = $true
            break
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $removed -and (Test-Path $releaseDir)) {
        throw "Failed to clean release dir: $releaseDir. Please close running app windows and try again."
    }
}
New-Item -ItemType Directory -Path $releaseDir | Out-Null

Copy-Item -Recurse "$distDir\\*" $releaseDir
if (Test-Path ".env") {
    Copy-Item ".env" "$releaseDir\\.env" -Force
} else {
    Copy-Item ".env.example" "$releaseDir\\.env" -Force
}

$runBat = @"
@echo off
setlocal
cd /d %~dp0
if not exist .env (
  copy .env.example .env >nul
)
set "HOST=127.0.0.1"
set "PORT=8000"
for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
  if /i "%%A"=="HOST" set "HOST=%%B"
  if /i "%%A"=="PORT" set "PORT=%%B"
)
echo Starting server at http://%HOST%:%PORT%
start "" http://%HOST%:%PORT%
$OutName.exe
if errorlevel 1 (
  echo.
  echo Application exited with errorlevel %errorlevel%
  echo Press any key to close this window...
  pause >nul
)
"@

Set-Content -Path "$releaseDir\\start.bat" -Value $runBat -Encoding ascii

Write-Host ""
Write-Host "Build complete."
Write-Host "Release folder: $releaseDir"
Write-Host "On target PC: edit .env, then double-click start.bat"
