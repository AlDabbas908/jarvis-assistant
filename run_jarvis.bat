@echo off
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
rem Started from his icon, this window is out of sight, so he says in one of its own if he stopped because of an error.
set JARVIS_ICON=1
rem The window closes with him, unless he stopped because of an error: then it stays, so it can be read.
rem Kept on one line: Windows reads this file as it goes, and an update may change it meanwhile.
python -m jarvis %* || pause & exit /b
