# Starts the local model stack on Windows, each service in its own minimized window:
#
#   llama.cpp server   port 8080    the local model the router calls (LOCAL_BASE_URL)
#   Laya               port 11436   the request classifier (skipped when laya-serve is not found)
#   model router       port 8000    every stage calls models through it (ROUTER_URL)
#   Model 0            port 8081    the light backend, when runtime/model0/light.py exists (MODEL0_URL)
#   dashboard          port 8398    only with -Dashboard (-DashboardPort for another port;
#                                   -DashboardArgs "--answers --docs data\samples\docs" for its options)
#
#   powershell -ExecutionPolicy Bypass -File runtime\scripts\start-local.ps1 -Dashboard
#
# A service whose port already answers is left alone, so the script is safe to run twice.
# Close a window to stop that service. Nothing here listens on anything but 127.0.0.1.
#
# The default model is Phi-4-mini (3.8B, Q4_K_M, 2.5 GB): it fits a 6 GB GPU, which Phi-4 (14B, 8.9 GB,
# the model serve/model1.sh serves) does not. Pass -Model and -ModelName to serve another GGUF, and
# -GpuLayers 0 to keep it on the CPU. Results from the small model are not Model 1 results.
#
# Where things are looked for when the parameters are left out (see "Local stack on Windows" in
# runtime/README.md for how to put them there):
#   llama-server   PATH, else the newest folder under ~\.autodocs\tools\llama.cpp\
#   Python         ~\.autodocs\tools\venv\Scripts\python.exe, else python on PATH
#   laya-serve     ~\.autodocs\tools\laya-venv\Scripts\laya-serve.exe, else Laya is skipped
param(
    [string]$Model = (Join-Path $HOME ".autodocs\models\Phi-4-mini-instruct-Q4_K_M.gguf"),
    [string]$ModelName = "phi-4-mini-q4_k_m",
    [int]$GpuLayers = 99,
    [string]$LlamaServer = "",
    [string]$Python = "",
    [string]$LayaServe = "",
    [switch]$Dashboard,
    [int]$DashboardPort = 8398,
    [string]$DashboardArgs = "--answers"
)

$ErrorActionPreference = "Stop"
$runtime = Split-Path -Parent $PSScriptRoot
$repo = Split-Path -Parent $runtime
$tools = Join-Path $HOME ".autodocs\tools"

function Test-Url([string]$Url) {
    try { Invoke-WebRequest -UseBasicParsing $Url -TimeoutSec 2 | Out-Null; return $true } catch { return $false }
}

function Wait-Url([string]$Name, [string]$Url, [int]$Seconds) {
    for ($i = 0; $i -lt $Seconds; $i += 2) {
        if (Test-Url $Url) { return $true }
        Start-Sleep -Seconds 2
    }
    Write-Host "  $Name did not answer at $Url within $Seconds s. Look at its window for the error."
    return $false
}

if (-not $LlamaServer) {
    $found = Get-Command llama-server -ErrorAction SilentlyContinue
    if ($found) { $LlamaServer = $found.Source }
    else {
        $local = Get-ChildItem -Path (Join-Path $tools "llama.cpp") -Filter llama-server.exe -Recurse -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($local) { $LlamaServer = $local.FullName }
    }
}
if (-not $Python) {
    $venv = Join-Path $tools "venv\Scripts\python.exe"
    if (Test-Path $venv) { $Python = $venv } else { $Python = "python" }
}
if (-not $LayaServe) {
    $laya = Join-Path $tools "laya-venv\Scripts\laya-serve.exe"
    if (Test-Path $laya) { $LayaServe = $laya }
}

# -- the local model ------------------------------------------------------------------------------
if (Test-Url "http://127.0.0.1:8080/health") {
    Write-Host "local model    already answering on 8080"
} elseif (-not $LlamaServer) {
    Write-Host "local model    NOT started: llama-server was not found (see runtime/README.md)"
} elseif (-not (Test-Path $Model)) {
    Write-Host "local model    NOT started: no model file at $Model"
} else {
    # --jinja: the model's own chat template, and response_format json_schema (constrained decoding)
    $llamaArgs = @("-m", "`"$Model`"", "--alias", $ModelName, "--jinja", "-ngl", $GpuLayers, "-c", "8192", "-np", "1",
                   "--host", "127.0.0.1", "--port", "8080", "--no-webui")
    Start-Process -FilePath $LlamaServer -ArgumentList $llamaArgs -WindowStyle Minimized
    if (Wait-Url "llama-server" "http://127.0.0.1:8080/health" 180) { Write-Host "local model    $ModelName on 8080" }
}

# -- the classifier (optional) --------------------------------------------------------------------
$layaUp = Test-Url "http://127.0.0.1:11436/health"
if ($layaUp) {
    Write-Host "classifier     already answering on 11436"
} elseif (-not $LayaServe) {
    Write-Host "classifier     skipped: laya-serve was not found (routing stays off without it)"
} else {
    $env:LAYA_HOST = "127.0.0.1"
    $env:LAYA_PORT = "11436"
    $env:LAYA_MODELS = "english"
    $env:LAYA_DEFAULT_MODEL = "english"
    $env:LAYA_LOG_LEVEL = "warning"
    Start-Process -FilePath $LayaServe -WorkingDirectory $runtime -WindowStyle Minimized
    Write-Host "classifier     loading (the first run downloads its model from Hugging Face)..."
    $layaUp = Wait-Url "Laya" "http://127.0.0.1:11436/health" 300
    if ($layaUp) { Write-Host "classifier     Laya on 11436" }
}

# -- the router -----------------------------------------------------------------------------------
if (Test-Url "http://127.0.0.1:8000/health") {
    Write-Host "model router   already answering on 8000"
} else {
    $env:LOCAL_BASE_URL = "http://127.0.0.1:8080/v1"
    $env:LOCAL_MODEL = $ModelName
    if ($layaUp) {
        # Laya's values (decision D7): its own model name, no request compression, short inputs
        $env:JEV_BASE_URL = "http://127.0.0.1:11436"
        $env:JEV_MODEL = "english"
        $env:JEV_COMPRESSION = "false"
        $env:JEV_MAX_CHARS = "1500"
    }
    $routerArgs = @("-m", "uvicorn", "--factory", "model_router.app:create_app", "--host", "127.0.0.1", "--port", "8000")
    Start-Process -FilePath $Python -ArgumentList $routerArgs -WorkingDirectory $runtime -WindowStyle Minimized
    if (Wait-Url "router" "http://127.0.0.1:8000/health" 60) { Write-Host "model router   on 8000, local model $ModelName" }
}

# -- Model 0, the light backend (when this checkout has it) ---------------------------------------
# The fine-tuned Phi-4 behind Model 0 needs an 8.9 GB model; the light backend needs nothing.
if (Test-Url "http://127.0.0.1:8081/health") {
    Write-Host "Model 0        already answering on 8081"
} elseif (Test-Path (Join-Path $runtime "model0\light.py")) {
    $m0Args = @("-m", "model0", "--backend", "light", "--port", "8081")
    Start-Process -FilePath $Python -ArgumentList $m0Args -WorkingDirectory $runtime -WindowStyle Minimized
    if (Wait-Url "Model 0" "http://127.0.0.1:8081/health" 30) { Write-Host "Model 0        light backend on 8081" }
}

# -- the dashboard (optional) ---------------------------------------------------------------------
if ($Dashboard) {
    $dashUrl = "http://127.0.0.1:$DashboardPort/"
    if (Test-Url $dashUrl) {
        Write-Host "dashboard      already answering on $DashboardPort"
    } else {
        $env:ROUTER_URL = "http://127.0.0.1:8000"
        # one space-separated string: an array does not survive `powershell -File ... -DashboardArgs a,b`
        $dashArgs = @("-m", "web.dashboard", "--port", $DashboardPort) + @($DashboardArgs -split " +" | Where-Object { $_ })
        Start-Process -FilePath $Python -ArgumentList $dashArgs -WorkingDirectory $repo -WindowStyle Minimized
        if (Wait-Url "dashboard" $dashUrl 60) { Write-Host "dashboard      $dashUrl" }
    }
}

Write-Host ""
Write-Host "Check the whole model path with:  $Python -m evals.real_model --require-model"
