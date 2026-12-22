@echo off
cd /d "%~dp0"
rem Windows Terminal can show clickable links, so use it when it is installed.
set "WT=%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe"
if not defined WT_SESSION if exist "%WT%" (
    start "" "%WT%" --maximized -d "%cd%" cmd /c "%~f0"
    exit /b
)
if not exist venv310\Scripts\python.exe (
    echo Python environment venv310 was not found in %cd%
) else (
    venv310\Scripts\python.exe Fast_Folder_to_Report.py
)
cmd /k
