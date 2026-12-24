@echo off
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
rem His icon starts this. He then runs with no window for his text: jarvis\start.py says why if he stops because of an error.
if "%~1"=="" if exist .venv\Scripts\pythonw.exe start "" .venv\Scripts\pythonw.exe -m jarvis.start & exit /b
rem With anything after its name, such as --mode text, he runs in this window. The window closes with him, unless he stopped
rem because of an error: then it stays, so it can be read, and as it may be out of sight he says so in one of its own.
set JARVIS_ICON=1
rem Kept on one line: Windows reads this file as it goes, and an update may change it meanwhile.
python -m jarvis %* || pause & exit /b
