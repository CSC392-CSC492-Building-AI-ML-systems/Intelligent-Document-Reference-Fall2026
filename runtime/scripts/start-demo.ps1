# Starts Laya (the local Jev-compatible classifier) and the routing demo page.
# Run from runtime/:  powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1 [-Port 8766]
# Needs .venv (requirements.txt) and .venv-laya (requirements-laya.txt); see README.md.
# Then open http://localhost:<Port>. Close both windows to stop.

param([int]$Port = 8766)

$root = Split-Path -Parent $PSScriptRoot
$env:LAYA_HOST = "127.0.0.1"
$env:LAYA_PORT = "11436"
$env:LAYA_MODELS = "english"
$env:LAYA_DEFAULT_MODEL = "english"
$env:LAYA_LOG_LEVEL = "warning"

Start-Process -FilePath "$root\.venv-laya\Scripts\laya-serve.exe" -WorkingDirectory $root -WindowStyle Minimized

Write-Host "Waiting for Laya to load (the first run downloads the model from Hugging Face)..."
for ($i = 0; $i -lt 150; $i++) {
    try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:11436/health -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Seconds 2 }
}

Start-Process -FilePath "$root\.venv\Scripts\python.exe" -ArgumentList "-m", "model_router.demo_web", $Port -WorkingDirectory $root -WindowStyle Minimized
Start-Sleep -Seconds 2
Start-Process "http://localhost:$Port"
