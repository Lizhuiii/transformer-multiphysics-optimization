@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "A_REMAIN_PY=python"
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 (
 set "A_REMAIN_PY=py -3"
 py -3 -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
 if errorlevel 1 (
  echo 请先安装 Python 3.10 或更高版本。
  pause
  exit /b 2
 )
)
%A_REMAIN_PY% -c "import numpy,matplotlib" >nul 2>&1
if errorlevel 1 (
 echo 请执行依赖安装：%A_REMAIN_PY% -m pip install numpy matplotlib pywin32
 pause
 exit /b 2
)
echo 成员A剩余114组电磁计算；固定结果目录 results\member_a_remaining114_v1
echo 正式计算前请先确认6组试跑的数据接口已由C验收。
echo 1 只准备输入，不计算
echo 2 开始或续算：跳过已核验成功项，不自动重试失败项
echo 3 续算并重试失败项：旧输出先归档
echo 4 只核验已有结果，不计算
choice /c 1234 /n /m "请选择 [1-4]："
if errorlevel 4 goto collect
if errorlevel 3 goto retry
if errorlevel 2 goto run
set "A_REMAIN_ACTION=--prepare-only"
goto execute
:collect
set "A_REMAIN_ACTION=--collect-only"
goto execute
:retry
set "A_REMAIN_ACTION=--run --retry-failed"
goto execute
:run
set "A_REMAIN_ACTION=--run"
:execute
%A_REMAIN_PY% code\run_member_a_remaining.py %A_REMAIN_ACTION%
set "A_REMAIN_EXIT=%ERRORLEVEL%"
echo 进度见 results\member_a_remaining114_v1\progress.json
if not "%A_REMAIN_EXIT%"=="0" echo 本次未全部完成，请保留日志；失败项不会补零或冒充标签。
pause
exit /b %A_REMAIN_EXIT%
