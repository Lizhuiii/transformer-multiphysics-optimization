@echo off
setlocal
cd /d "%~dp0"
echo Member A: S003 corner-patch pilot, 6 NEW FEMM solves.
echo Domains: 2x and 4x. Local sizes: 1.0, 0.5, 0.25 mm.
echo Keep this window open. This does not create loss or temperature labels.
set "local_mesh_python="
set "local_mesh_python_args="
if exist ".venv\Scripts\python.exe" (
  set "local_mesh_python=.venv\Scripts\python.exe"
  goto python_ready
)
python -c "import sys; assert sys.version_info[:2] >= (3,10)" >nul 2>nul
if not errorlevel 1 (
  set "local_mesh_python=python"
  goto python_ready
)
py -3 -c "import sys; assert sys.version_info[:2] >= (3,10)" >nul 2>nul
if not errorlevel 1 (
  set "local_mesh_python=py"
  set "local_mesh_python_args=-3"
  goto python_ready
)
echo Python 3.10 or later was not found. See the run instructions.
set "local_mesh_exit=1"
goto end
:python_ready
"%local_mesh_python%" %local_mesh_python_args% -c "import sys; assert sys.version_info[:2] >= (3,10); import numpy, matplotlib, win32com.client"
if errorlevel 1 goto dependencies_failed
if "%~1"=="" goto new_run
"%local_mesh_python%" %local_mesh_python_args% code\run_member_a_local_mesh.py --run --resume "%~1"
goto finished
:new_run
"%local_mesh_python%" %local_mesh_python_args% code\run_member_a_local_mesh.py --run
goto finished
:dependencies_failed
echo Check Python version and install requirements using the SAME interpreter:
echo "%local_mesh_python%" %local_mesh_python_args% -m pip install -r requirements.txt
set "local_mesh_exit=1"
goto end
:finished
set "local_mesh_exit=%errorlevel%"
if not "%local_mesh_exit%"=="0" goto failed
echo Send back the NEW timestamp ZIP in results\member_a_local_mesh_50.
start "" explorer.exe "%~dp0results\member_a_local_mesh_50"
goto end
:failed
echo Keep the error text and output folder. Drag the timestamp folder onto this BAT to resume.
:end
pause
exit /b %local_mesh_exit%
