@echo off
chcp 65001 >nul
REM ============================================================
REM 财务考试训练系统 一键打包脚本（在 Windows 上运行）
REM 前置条件：Windows 10/11 64 位 + Python 3.11（安装时勾选 Add to PATH）
REM 产出：dist\财务考试训练器\财务考试训练器.exe
REM       dist\财务考试汇总器\财务考试汇总器.exe
REM 形式：onedir（主交付，稳定性与杀毒兼容性优先）
REM ============================================================

cd /d "%~dp0\.."

echo [1/4] 检查 Python ...
python --version >nul 2>&1
if errorlevel 1 (
    echo 未找到 Python。请先安装 Python 3.11：https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [2/4] 安装依赖 ...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查网络后重试。
    pause
    exit /b 1
)

echo [3/4] 运行自动化测试 ...
python -m unittest discover -s app\tests -p "test_*.py"
if errorlevel 1 (
    echo 测试未通过，已中止打包。请把上方错误信息反馈给开发人员。
    pause
    exit /b 1
)

echo [4/4] 打包 EXE ...
python -m PyInstaller --noconfirm --clean --windowed --onedir ^
    --name "财务考试训练器" ^
    --paths . ^
    --hidden-import app.services.question_bank_service ^
    -m app.employee_ui.main
if errorlevel 1 goto fail

python -m PyInstaller --noconfirm --clean --windowed --onedir ^
    --name "财务考试汇总器" ^
    --paths . ^
    -m app.admin_ui.main
if errorlevel 1 goto fail

REM 拷贝模板到运行目录
if not exist "dist\财务考试训练器\templates" mkdir "dist\财务考试训练器\templates"
copy /y templates\*.xlsx "dist\财务考试训练器\templates\" >nul
if not exist "dist\财务考试汇总器\templates" mkdir "dist\财务考试汇总器\templates"
copy /y templates\*.xlsx "dist\财务考试汇总器\templates\" >nul

echo.
echo ============================================================
echo 打包完成！
echo   员工端：dist\财务考试训练器\财务考试训练器.exe
echo   汇总端：dist\财务考试汇总器\财务考试汇总器.exe
echo 首次运行不需要安装 Python。支持中文路径。
echo ============================================================
pause
exit /b 0

:fail
echo 打包失败，请把上方错误信息反馈给开发人员。
pause
exit /b 1
