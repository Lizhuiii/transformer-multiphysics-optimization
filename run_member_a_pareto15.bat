@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "A_PARETO_PY=python"
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 (
 set "A_PARETO_PY=py -3"
 py -3 -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
 if errorlevel 1 (
  echo 请安装 Python 3.10 或更高版本。
  pause
  exit /b 2
 )
)
%A_PARETO_PY% -c "import numpy,matplotlib" >nul 2>&1
if errorlevel 1 (
 echo 请执行依赖安装：%A_PARETO_PY% -m pip install numpy matplotlib pywin32
 pause
 exit /b 2
)
echo 成员A：15个Pareto方案电磁回代，P_REP01至P_REP15。
echo 独立目录：results/member_a_pareto15_v1，不重跑原114组。
echo 1 只准备输入，不计算
echo 2 开始或续算，自动跳过核验通过项
echo 3 续算并重试失败项，旧输出先归档
echo 4 只核验已有结果，不计算
echo 5 全部核验通过后生成交给B的热源包
choice /c 12345 /n /m "请选择 [1-5]："
if errorlevel 5 goto package
if errorlevel 4 goto collect
if errorlevel 3 goto retry
if errorlevel 2 goto run
set "A_PARETO_ACTION=--prepare-only"
goto execute
:package
set "A_PARETO_ACTION=--package"
goto execute
:collect
set "A_PARETO_ACTION=--collect-only"
goto execute
:retry
set "A_PARETO_ACTION=--run --retry-failed"
goto execute
:run
set "A_PARETO_ACTION=--run"
:execute
%A_PARETO_PY% code/run_member_a_pareto15.py %A_PARETO_ACTION%
set "A_PARETO_EXIT=%ERRORLEVEL%"
echo 进度见 results/member_a_pareto15_v1\progress.json
if not "%A_PARETO_EXIT%"=="0" echo 本次未全部完成，请保留日志并检查失败或阻塞原因。
pause
exit /b %A_PARETO_EXIT%
