@echo off
setlocal
cd /d "%~dp0.."

echo ============================================================
echo    wss-capopt  -  Wind/Solar/Storage Planning Dashboard
echo ============================================================
echo.
echo   Starting dashboard... the browser will open shortly.
echo   URL:  http://localhost:8501
echo.
echo   Close this window (or press Ctrl+C) to stop the dashboard.
echo ============================================================
echo.

".venv\Scripts\python.exe" -m streamlit run "src\wss_capopt\viz\dashboard.py" --server.port 8501 --server.headless true --browser.gatherUsageStats false

echo.
echo Dashboard stopped. Press any key to close...
pause >nul
endlocal