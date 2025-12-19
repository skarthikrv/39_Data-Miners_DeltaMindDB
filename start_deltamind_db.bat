@echo off
REM DeltaMind DB - Database Search Tool Launcher
REM This script starts the Flask web application

echo ================================================================================
echo DeltaMind DB - Database Search Tool
echo ================================================================================
echo.
echo Starting Flask server...
echo.
echo Once started, open your browser and navigate to: http://localhost:5000
echo.
echo Press Ctrl+C to stop the server when done.
echo.
echo ================================================================================
echo.

REM Change to the directory where this batch file is located
cd /d "%~dp0"

REM Start the Flask application
python search_web_app.py

REM If Python command fails, try py command
if errorlevel 1 (
    echo.
    echo Python command failed. Trying 'py' command...
    py search_web_app.py
)

REM If still fails, show error
if errorlevel 1 (
    echo.
    echo ================================================================================
    echo ERROR: Could not start the application
    echo ================================================================================
    echo.
    echo Possible issues:
    echo   1. Python is not installed
    echo   2. Python is not in your PATH
    echo   3. Required packages are not installed
    echo.
    echo Please check SETUP_INSTRUCTIONS.md for help.
    echo.
    pause
)
