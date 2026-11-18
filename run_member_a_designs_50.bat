@echo off
setlocal
cd /d "%~dp0"
echo Member A: five numerical benchmark designs, RMS MMF 50 A-turn, 50 Hz.
echo FEMM will solve medium meshes and export field data. Keep this window open.
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 code\run_member_a_designs.py --run
goto finished
:use_python
python code\run_member_a_designs.py --run
:finished
set "design_exit=%errorlevel%"
if not "%design_exit%"=="0" echo Run failed. Read the error above and case log.
echo Results: results\member_a_designs_50\timestamp\
pause
exit /b %design_exit%
