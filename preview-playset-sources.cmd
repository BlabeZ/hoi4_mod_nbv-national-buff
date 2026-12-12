@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0nbv-national-buff\preview-playset-sources.ps1" -Launch
if errorlevel 1 (
    echo.
    echo Preview did not finish. Please check the message above.
    pause
    exit /b 1
)
endlocal
