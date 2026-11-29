@echo off
rem Installs the "Overlay on/off" Stream Deck key (lit while the overlay runs). The plugin folder stays in this repo;
rem Stream Deck's Plugins folder gets a link to it, so a git pull updates the plugin. Restarts Stream Deck.
setlocal
set PLUGIN=%~dp0..\streamdeck\com.mov0.overlay.sdPlugin
set TARGET=%APPDATA%\Elgato\StreamDeck\Plugins\com.mov0.overlay.sdPlugin
pushd "%PLUGIN%" || exit /b 1
call npm ci --omit=dev --no-fund --no-audit || (popd & exit /b 1)
popd
if not exist "%TARGET%" mklink /J "%TARGET%" "%PLUGIN%" || exit /b 1
taskkill /im StreamDeck.exe /f >nul 2>&1
start "" "C:\Program Files\Elgato\StreamDeck\StreamDeck.exe"
echo Installed. In Stream Deck, drag "Mo v0 > Overlay on/off" onto a key.
