@echo off
setlocal
py -3 -B "%~dp0nbv-national-buff\tools\open_workshop_upload.py"
if errorlevel 1 pause
