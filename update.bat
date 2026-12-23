@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 업데이트 전에 앱(start.bat 창)을 먼저 닫아 주세요.
pause
where git >nul 2>nul
if errorlevel 1 (
  echo Git이 없어 자동 업데이트를 할 수 없습니다.
  echo GitHub에서 새 ZIP을 받아 덮어쓰되, data 폴더는 지우지 마세요.
  pause
  exit /b 1
)
call backup.bat
git pull
.venv\Scripts\python -m pip install -r requirements.txt
echo 업데이트 완료. start.bat 으로 다시 켜세요.
pause
