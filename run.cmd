@echo off
setlocal
set "HERE=%~dp0"
set "RUNTIME=C:\Users\west\AppData\Local\Programs\HandFollow\1.5.2\runtime"
start "" "%RUNTIME%\pythonw.exe" "%HERE%app\main.py" %*
