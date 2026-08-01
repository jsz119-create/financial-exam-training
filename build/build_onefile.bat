@echo off
chcp 65001 >nul
REM 可选：onefile 单文件版本（非主要验收标准，启动稍慢、更易被杀毒误报）
cd /d "%~dp0\.."
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --windowed --onefile ^
    --name "财务考试训练器_单文件" --paths . -m app.employee_ui.main
python -m PyInstaller --noconfirm --clean --windowed --onefile ^
    --name "财务考试汇总器_单文件" --paths . -m app.admin_ui.main
echo 单文件版本已输出到 dist 目录。
pause
