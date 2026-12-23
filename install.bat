@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] Python 확인 중...
python --version >nul 2>nul
if errorlevel 1 (
  echo Python이 설치되어 있지 않습니다.
  echo https://www.python.org/downloads/ 에서 설치하고, 설치 화면에서 "Add python.exe to PATH"를 꼭 체크하세요.
  pause
  exit /b 1
)
python --version
echo [2/3] 가상환경 만드는 중...
if not exist .venv python -m venv .venv
echo [3/3] 필요한 패키지 설치 중... (몇 분 걸립니다)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
  echo 설치 중 오류가 났습니다. 위 메시지를 확인해 주세요.
  pause
  exit /b 1
)
echo.
echo 설치 완료! 이제 start.bat 을 더블클릭해서 앱을 켜세요.
pause
