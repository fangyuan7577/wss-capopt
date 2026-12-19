# make_dashboard_shortcut.ps1 -- create a desktop shortcut that launches the dashboard
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\make_dashboard_shortcut.ps1
$ErrorActionPreference = "Stop"

$root     = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$launcher = Join-Path $root "scripts\launch_dashboard.ps1"
$python   = Join-Path $root ".venv\Scripts\python.exe"
$linkName = "wss-capopt 看板.lnk"

foreach ($p in @($launcher, $python)) {
    if (-not (Test-Path $p)) {
        Write-Host "Missing required file: $p" -ForegroundColor Red
        Write-Host "Create the venv and install deps first (see README)." -ForegroundColor Red
        exit 1
    }
}

$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop $linkName

$shell = New-Object -ComObject WScript.Shell
try {
    $s = $shell.CreateShortcut($lnkPath)
    $s.TargetPath       = "powershell.exe"
    $s.Arguments        = '-ExecutionPolicy Bypass -NoProfile -File "' + $launcher + '"'
    $s.WorkingDirectory = $root
    $s.Description      = "wss-capopt dashboard (capacity planning / strategy / economics)"
    $s.WindowStyle      = 1
    $s.IconLocation     = "$env:SystemRoot\System32\shell32.dll,14"
    $s.Save()
} finally {
    [Runtime.InteropServices.Marshal]::ReleaseComObject($shell) | Out-Null
}

Write-Host "Shortcut created:" -ForegroundColor Green
Write-Host "  $lnkPath"
Write-Host "  target: $launcher"