# Build Token.exe and start it. Requires Python 3.8+ with tkinter.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here
Set-Location $repo

New-Item -ItemType Directory -Force -Path (Join-Path $here "build") | Out-Null
$icon = Join-Path $here "build\Token.ico"
python -c "from TokenTray.iconart import write_ico; write_ico(r'$icon')"

python -m pip install --disable-pip-version-check pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --onefile --noupx --name Token `
    --distpath (Join-Path $here "dist") `
    --workpath (Join-Path $here "build\work") `
    --specpath (Join-Path $here "build") `
    --paths $repo `
    --hidden-import check_balance `
    --icon $icon `
    (Join-Path $here "__main__.py")

$exe = Join-Path $here "dist\Token.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "未生成 $exe"
}
Write-Host "已生成 $exe"
Start-Process -FilePath $exe -WorkingDirectory $repo
