@echo off
rem Stream Deck button (System > Open, pointed at this file): starts the overlay live from iRacing, or stops it
rem if it is already running. No console window stays open; the log is logs\overlay.log.
cd /d "%~dp0.."
start "" ".venv\Scripts\pythonw.exe" -m broadcast toggle --log logs\overlay.log
