param(
    [string]$PythonExe = ".venv\\Scripts\\python.exe",
    [string]$OutName = "chatgpt_like_app"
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
if (Test-Path $releaseDir) {
    Remove-Item -Recurse -Force $releaseDir
}
New-Item -ItemType Directory -Path $releaseDir | Out-Null

Copy-Item -Recurse "$distDir\\*" $releaseDir
Copy-Item ".env.example" "$releaseDir\\.env"

$runBat = @"
@echo off
setlocal
cd /d %~dp0
if not exist .env (
  copy .env.example .env >nul
)
echo Starting server at http://127.0.0.1:8000
start "" http://127.0.0.1:8000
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
