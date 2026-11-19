@echo off
setlocal
cd /d "%~dp0"
echo Member A: air boundary and core centroid field check.
echo 15 solves: S001-S005, original / double / quadruple air margins.
echo This is a NEW check. Previous mesh results are not repeated as a claim.
echo Keep this window open until all cases finish.
where py >nul 2>nul
if errorlevel 1 goto use_python
py -3 code\run_member_a_air_check.py --run
goto finished
:use_python
python code\run_member_a_air_check.py --run
:finished
set "air_check_exit=%errorlevel%"
if not "%air_check_exit%"=="0" goto failed
echo Upload the new timestamp ZIP in results\member_a_air_check_50.
start "" explorer.exe "%~dp0results\member_a_air_check_50"
goto end
:failed
echo Save the error and run_status.json for troubleshooting.
:end
pause
exit /b %air_check_exit%
