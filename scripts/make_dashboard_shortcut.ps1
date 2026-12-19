# make_dashboard_shortcut.ps1 -- 在桌面创建「wss-capopt 看板」快捷方式
#
# 设计原则（针对杀软/浏览器误报）：
#   * 快捷方式直接指向 python.exe，不经过 powershell.exe
#   * 不经过 PowerShell 中转（避免杀软误报）
#
# 用法：右键本文件 ->「使用 PowerShell 运行」
$ErrorActionPreference = "Stop"

$root     = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$python   = Join-Path $root ".venv\Scripts\python.exe"
$dash     = Join-Path $root "src\wss_capopt\viz\dashboard.py"
$linkName = "wss-capopt 看板.lnk"

foreach ($p in @($python, $dash)) {
    if (-not (Test-Path $p)) {
        Write-Host "Missing required file: $p" -ForegroundColor Red
        Write-Host "Create the venv and install deps first (see README)." -ForegroundColor Red
        exit 1
    }
}

$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop $linkName

$args = '-m streamlit run "' + $dash + '" --server.port 8501 --server.headless false --browser.gatherUsageStats false'

$shell = New-Object -ComObject WScript.Shell
try {
    $s = $shell.CreateShortcut($lnkPath)
    $s.TargetPath       = $python
    $s.Arguments        = $args
    $s.WorkingDirectory = $root
    $s.Description      = "wss-capopt dashboard (capacity planning / strategy / economics)"
    $s.WindowStyle      = 1
    $s.IconLocation     = "$python,0"
    $s.Save()
} finally {
    [Runtime.InteropServices.Marshal]::ReleaseComObject($shell) | Out-Null
}

Write-Host "Shortcut created:" -ForegroundColor Green
Write-Host "  $lnkPath"
Write-Host "  target : $python"
Write-Host "  args   : $args"