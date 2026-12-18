@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
echo ================================================
echo    wss-capopt  -  run pytest
echo ================================================
echo.
".venv\Scripts\python.exe" -m pytest -q
set RC=%ERRORLEVEL%
echo.
if "%RC%"=="0" (
    echo [PASS] all tests passed.
) else (
    echo [FAIL] exit code = %RC%
)
echo.
echo Press any key to close...
pause >nul
endlocal
exit /b %RC%