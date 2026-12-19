# make_test_shortcut.ps1 -- 在桌面创建「wss-capopt 跑测试」快捷方式
#
# 设计原则（针对杀软/浏览器误报）：
#   * 快捷方式直接指向 python.exe，不经过 powershell.exe
#   * 不经过 PowerShell 中转
#
# 用法：右键本文件 ->「使用 PowerShell 运行」
$ErrorActionPreference = "Stop"

$root     = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$python   = Join-Path $root ".venv\Scripts\python.exe"
$linkName = "wss-capopt 跑测试.lnk"

if (-not (Test-Path $python)) {
    Write-Host "Missing required file: $python" -ForegroundColor Red
    Write-Host "Create the venv and install deps first (see README)." -ForegroundColor Red
    exit 1
}

$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop $linkName

$args = '-m pytest -q'

$shell = New-Object -ComObject WScript.Shell
try {
    $s = $shell.CreateShortcut($lnkPath)
    $s.TargetPath       = $python
    $s.Arguments        = $args
    $s.WorkingDirectory = $root
    $s.Description      = "wss-capopt run pytest"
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