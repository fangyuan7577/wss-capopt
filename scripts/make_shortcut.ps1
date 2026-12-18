# make_shortcut.ps1 -- create a desktop shortcut that runs the pytest suite
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\make_shortcut.ps1
$ErrorActionPreference = "Stop"

$root     = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$runner   = Join-Path $root "scripts\run_tests.bat"
$python   = Join-Path $root ".venv\Scripts\python.exe"
$linkName = "wss-capopt 跑测试.lnk"

foreach ($p in @($runner, $python)) {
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
    $s.TargetPath       = "cmd.exe"
    $s.Arguments        = '/c ""' + $runner + '""'
    $s.WorkingDirectory = $root
    $s.Description      = "wss-capopt run pytest"
    $s.WindowStyle      = 1
    $s.IconLocation     = "$env:SystemRoot\System32\shell32.dll,77"
    $s.Save()
} finally {
    [Runtime.InteropServices.Marshal]::ReleaseComObject($shell) | Out-Null
}

Write-Host "Shortcut created:" -ForegroundColor Green
Write-Host "  $lnkPath"
Write-Host "  target: $runner"