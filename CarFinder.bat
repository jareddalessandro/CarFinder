@echo off
rem Runs CarFinder and opens the report. Extra arguments are passed through,
rem e.g. CarFinder.bat --refresh or CarFinder.bat --no-scout
title CarFinder
cd /d "%~dp0"
echo Searching for deals... (takes a minute or two; a second run today is instant)
echo.
python run.py --open %*
if errorlevel 1 (
    echo.
    echo CarFinder hit an error. Details are above and in data\carfinder.log
    pause
)
