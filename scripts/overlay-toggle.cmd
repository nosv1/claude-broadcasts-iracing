@echo off
rem The Stream Deck button (the plugin runs this; a plain System > Open action can too): starts the overlay live from
rem iRacing, or stops it if it is running. A small window shows what happened for a few seconds, then closes.
cd /d "%~dp0.."
start "Mo v0 overlay" ".venv\Scripts\python.exe" -m broadcast toggle --ask-record recordings
