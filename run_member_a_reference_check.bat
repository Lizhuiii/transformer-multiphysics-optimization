@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto try_py
python --version >nul 2>nul
if errorlevel 1 goto try_py
python code\check_ei230va_reference.py
goto done
:try_py
where py >nul 2>nul
if errorlevel 1 goto missing
py code\check_ei230va_reference.py
goto done
:missing
echo Python was not found. Install Python, reopen this folder, and try again.
:done
pause
