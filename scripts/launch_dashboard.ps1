# launch_dashboard.ps1 -- 后台起 Streamlit 看板，就绪后自动打开浏览器
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$python = Join-Path $root ".venv\Scripts\python.exe"
$dash = Join-Path $root "src\wss_capopt\viz\dashboard.py"
$url = "http://localhost:8501"

# 端口已被占用则直接开浏览器（不重复起服务）
$inUse = Get-NetTCPConnection -LocalPort 8501 -State Listen -ErrorAction SilentlyContinue
if ($inUse) {
    Start-Process $url
    exit 0
}

$p = Start-Process -FilePath $python -ArgumentList @(
    "-m","streamlit","run",$dash,
    "--server.port","8501",
    "--server.headless","true",
    "--browser.gatherUsageStats","false"
) -WorkingDirectory $root -WindowStyle Hidden -PassThru

# 轮询健康检查，最多等 60 秒
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $r = Invoke-WebRequest -Uri "$url/_stcore/health" -TimeoutSec 2 -UseBasicParsing
        if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch { }
    if ($p.HasExited) { break }
}

if ($ok) {
    Start-Process $url
    Write-Host "Dashboard started: $url" -ForegroundColor Green
    Write-Host "Close this window to keep it running in background, or stop python to shut down."
    Read-Host "Press Enter to close this launcher"
} else {
    Write-Host "Failed to start dashboard. Check that .venv exists and deps are installed." -ForegroundColor Red
    Read-Host "Press Enter to close"
}