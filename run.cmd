@echo off
setlocal
set "HERE=%~dp0"
start "" pythonw "%HERE%app\main.py" %*
