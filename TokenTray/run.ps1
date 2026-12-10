param(
    [switch]$Install,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here
$script = Join-Path $here "token_tray.pyw"
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\Token.lnk"
$programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Token.lnk"

function Find-Pythonw {
    $pythonw = Get-Command pythonw -ErrorAction SilentlyContinue
    if ($pythonw) {
        return @{ Exe = $pythonw.Source; Args = "`"$script`"" }
    }
    $pyw = Get-Command pyw -ErrorAction SilentlyContinue
    if ($pyw) {
        return @{ Exe = $pyw.Source; Args = "-3 `"$script`"" }
    }
    throw "未找到 pythonw 或 pyw。请安装 Python 3.8+ 并勾选 tcl/tk。"
}

function New-TokenShortcut([string]$Path, $Python) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($Path)
    $link.TargetPath = $Python.Exe
    $link.Arguments = $Python.Args
    $link.WorkingDirectory = $repo
    $link.WindowStyle = 7
    $link.Description = "Token 账户余额"
    $link.Save()
}

if ($Uninstall) {
    Remove-Item -LiteralPath $startup, $programs -ErrorAction SilentlyContinue
    Write-Host "已移除开机启动和开始菜单快捷方式"
    exit 0
}

$python = Find-Pythonw
if ($Install) {
    New-TokenShortcut $startup $python
    New-TokenShortcut $programs $python
    Write-Host "已加入开机启动，并在开始菜单创建 Token"
    exit 0
}

$argList = @()
if ($python.Exe -like "*pyw.exe") {
    $argList = @("-3", $script)
} else {
    $argList = @($script)
}
Start-Process -FilePath $python.Exe -ArgumentList $argList -WorkingDirectory $repo -WindowStyle Hidden
