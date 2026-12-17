@echo off
rem Phase 18: daily Cricsheet sync for the Daily Matches section (see docs/MATCH_CENTRE.md).
rem Adds newly published international matches, rebuilds, stores their analyses and
rem records the result in data\processed\world\sync_status.json (shown on the page).
cd /d "%~dp0.."
echo ==== %date% %time% ==== >> "data\processed\world\sync.log"
".venv\Scripts\python.exe" -m ipl_intelligence.matchcentre sync --days 7 >> "data\processed\world\sync.log" 2>&1
