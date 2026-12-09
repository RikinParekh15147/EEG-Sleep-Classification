@echo off
setlocal
title Sleep Studio Setup
pushd "%~dp0"
if errorlevel 1 exit /b 1

echo Setting up Sleep Studio for this Windows PC...
echo Internet access is needed for the first installation.
echo.
if not exist package-lock.json goto missing_source
if not exist data\ensemble\run-data.json goto missing_source
if not exist ..\refinement_artifacts\verified\final_results.json goto missing_source

call :check_node
if not errorlevel 1 goto install_app
echo Installing Node.js LTS with Windows Package Manager...
where winget.exe >nul 2>nul
if errorlevel 1 goto direct_node
winget.exe install --id OpenJS.NodeJS.LTS --exact --source winget --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto direct_node
rem A newly installed Node.js is not yet on this process's PATH.
call :check_node
if not errorlevel 1 goto install_app
set "PATH=%ProgramFiles%\nodejs;%LocalAppData%\Programs\nodejs;%PATH%"
call :check_node
if not errorlevel 1 goto install_app

:direct_node
echo Installing Node.js LTS from the official Windows installer...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-node.ps1"
if errorlevel 1 goto failed
set "PATH=%ProgramFiles%\nodejs;%LocalAppData%\Programs\nodejs;%PATH%"
call :check_node
if errorlevel 1 goto manual_node

:install_app
echo.
echo Installing locked Windows dependencies, including Electron...
call npm.cmd ci --include=dev --include=optional --ignore-scripts=false
if errorlevel 1 goto failed
echo.
echo Checking native dependencies and preparing Electron...
node -e "require('./scripts/platform.cjs').prepare(process.cwd())"
if errorlevel 1 goto failed
echo.
echo Building Sleep Studio once for fast launches...
call npm.cmd run build
if errorlevel 1 goto failed
echo.
echo Preparing Ubuntu WSL and the Colab CLI for live analysis...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup-wsl.ps1"
if errorlevel 1 goto failed
echo.
echo Setup complete. Double-click startup.bat to open Sleep Studio.
echo Run setup.bat again after downloading an updated version.
echo.
echo Desktop and local live-analysis dependencies are ready.
echo Connect your Google account and mount your model/data Drive in the app.
echo Remote model packages are installed when you connect the Colab runtime.
popd
if /i not "%~1"=="--no-pause" pause
exit /b 0

:check_node
where node.exe >nul 2>nul
if errorlevel 1 exit /b 1
node -e "const [major,minor]=process.versions.node.split('.').map(Number);process.exit(major >= 23 || (major === 22 && minor >= 12) ? 0 : 1)"
if errorlevel 1 exit /b 1
where npm.cmd >nul 2>nul
exit /b %errorlevel%

:manual_node
echo.
echo Install Node.js LTS, version 22.12.0 or newer, from https://nodejs.org/
echo Keep the npm and Add to PATH options enabled.
echo Then close this window and run setup.bat again.
goto failed

:missing_source
echo.
echo Some project files are missing. Download or clone the complete repository
echo and extract it before running gui\setup.bat. Keep gui beside
echo refinement_artifacts and the other project folders.
goto failed

:failed
echo.
echo Setup did not finish. Check the error above, then run setup.bat again.
popd
if /i not "%~1"=="--no-pause" pause
exit /b 1
