@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\..\host\tools\play_service.ps1" mridangam %*
exit /b %errorlevel%
