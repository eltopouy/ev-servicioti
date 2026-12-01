@echo off
chcp 65001 >nul && cd /d "%~dp0" && python scripts\pipeline.py rankings
pause >nul
