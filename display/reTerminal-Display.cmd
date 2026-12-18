@echo off
setlocal EnableExtensions DisableDelayedExpansion
title reTerminal - Display idle timer
echo Run this while the reTerminal desktop is active.
echo Use the desktop account, for example user@reterminal.local
set "RETARGET="
set /p "RETARGET=SSH user@host: "
if not defined RETARGET exit /b 1
set RETARGET | "%SystemRoot%\System32\findstr.exe" /r /x "RETARGET=[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*" >nul
if errorlevel 1 (
    echo Expected user@host or user@IPv4.
    pause
    exit /b 1
)
choice /C IUR /M "I = Install 30 minutes, U = Undo, R = Return without changes"
if errorlevel 3 exit /b 0
if not errorlevel 1 exit /b 1
if errorlevel 2 (set "mode=undo") else (set "mode=install")
ssh.exe -o ConnectTimeout=10 "%RETARGET%" "python3 - %mode%" < "%~dp0timer.py"
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Could not verify the requested change. Check the message above.
pause
exit /b %rc%
