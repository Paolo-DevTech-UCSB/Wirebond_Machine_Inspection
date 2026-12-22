@echo off
cd /d "%~dp0"
if not exist venv310\Scripts\python.exe (
    echo Python environment venv310 was not found in %cd%
) else (
    venv310\Scripts\python.exe Fast_Folder_to_Report.py
)
cmd /k
