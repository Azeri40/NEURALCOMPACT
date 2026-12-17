@echo off
rem CompactAI launcher. Usage: CompactAI start [-Tunnel] [-Deploy] [-Build] | stop | status | restart | tunnel
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\compactai.ps1" %*
