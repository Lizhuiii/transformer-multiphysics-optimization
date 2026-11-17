@echo off
setlocal
cd /d "%~dp0"
echo Member A: corrected FEMM sweep, 8 coarse-mesh cases.
echo Requires Windows, Python, pywin32 and FEMM 4.2.
echo Keep this window open while FEMM is running.
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 code\run_member_a_sweep.py --run
goto finished
:use_python
python code\run_member_a_sweep.py --run
:finished
set "sweep_exit=%errorlevel%"
if not "%sweep_exit%"=="0" echo Sweep failed. Read the error above and the case log.
echo Results are under results\member_a_sweeps\ with a separate folder per run.
pause
exit /b %sweep_exit%
