@echo off
setlocal
cd /d "%~dp0"
echo Member A: S002-S005 mesh check, 50 Hz, 50 RMS A-turn.
echo Reusing verified medium results. Running 8 coarse/fine solves.
echo Keep this window open until all cases finish.
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 code\run_member_a_mesh_designs.py --run
goto finished
:use_python
python code\run_member_a_mesh_designs.py --run
:finished
set "mesh_exit=%errorlevel%"
if not "%mesh_exit%"=="0" goto failed
echo Finished. Upload the new ZIP under results\member_a_mesh_designs_50.
start "" explorer.exe "%~dp0results\member_a_mesh_designs_50"
goto end
:failed
echo Run failed. Keep the log and run_status.json. Send the error for help.
:end
pause
exit /b %mesh_exit%
