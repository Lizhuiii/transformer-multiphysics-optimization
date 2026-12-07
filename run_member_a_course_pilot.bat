@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "COURSE_PY=python"
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 (
  set "COURSE_PY=py -3"
  py -3 -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
  if errorlevel 1 (
    echo 未找到 Python 3.10 或更高版本。请先安装 Python 并启用 PATH。
    pause
    exit /b 2
  )
)
%COURSE_PY% -c "import numpy, matplotlib, win32com.client" >nul 2>&1
if errorlevel 1 (
  echo 缺少运行依赖。请在此文件夹的命令窗口执行：
  echo %COURSE_PY% -m pip install numpy matplotlib pywin32
  pause
  exit /b 2
)
echo 即将使用本机 FEMM 计算成员 A 的 6 组试跑，各含 medium 和 fine 两档。
echo 本流程不运行成员 B 的热场或成员 C 的训练。请勿同时手动操作 FEMM。
%COURSE_PY% code\run_member_a_course_batch.py --run
set "COURSE_RESULT=%ERRORLEVEL%"
if "%COURSE_RESULT%"=="0" (
  echo 电磁批次核验完成。结果保存在 results\member_a_course_em\ 下的新时间戳文件夹。
  echo 请保留整个结果文件夹，热源入口为其中的 em_sources 目录。
) else (
  echo 本次未全部完成。请保留结果目录中的 batch_manifest.json、collection_report.json 和 solver.log。
  echo 没有通过核验的样本不会作为新热源导出。
)
pause
exit /b %COURSE_RESULT%
