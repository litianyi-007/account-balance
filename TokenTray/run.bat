@echo off
cd /d "%~dp0.."
where pythonw >nul 2>&1 && start "" pythonw "%~dp0token_tray.pyw" && exit /b 0
where pyw >nul 2>&1 && start "" pyw -3 "%~dp0token_tray.pyw" && exit /b 0
echo 未找到 pythonw。请安装 Python 3.8 或更高版本，并勾选 tcl/tk。
pause
