@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 exit /b 1
if not exist node_modules\electron\dist\electron.exe goto needs_setup
if not exist dist\index.html goto needs_setup
if not exist node_modules\.sleep-platform goto needs_setup
findstr /b /c:"win32-" node_modules\.sleep-platform >nul 2>nul
if errorlevel 1 goto needs_setup

rem Launch the prepared app directly: no npm, install checks or rebuild.
set "ELECTRON_RUN_AS_NODE="
set "SLEEP_DEV_URL="
start "Sleep Studio" /d "%CD%" "%CD%\node_modules\electron\dist\electron.exe" .
if errorlevel 1 goto launch_failed
popd
exit /b 0

:needs_setup
echo Run setup.bat once on this Windows PC before starting Sleep Studio.
echo Run it again after an update, or after copying this folder from another PC.
goto failed

:launch_failed
echo Sleep Studio could not launch. Run setup.bat to repair the installation.

:failed
popd
if /i not "%~1"=="--no-pause" pause
exit /b 1
