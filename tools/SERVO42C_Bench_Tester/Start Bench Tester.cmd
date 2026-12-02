@echo off
cd /d "%~dp0"
python bench_app.py
if errorlevel 1 pause
