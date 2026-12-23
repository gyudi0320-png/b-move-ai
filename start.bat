@echo off
chcp 65001 >nul
cd /d "%~dp0"
title B-Move 블로그 스튜디오 (이 창을 닫으면 앱이 꺼집니다)
if not exist .venv\Scripts\streamlit.exe (
  echo 아직 설치가 안 되어 있어 먼저 설치합니다.
  call install.bat
)
echo.
echo ================================================
echo  B-Move 블로그 스튜디오가 켜졌습니다.
echo  이 PC에서 접속:   http://localhost:8501
echo  팀원 접속 주소:
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do for /f "tokens=*" %%b in ("%%a") do echo                   http://%%b:8501
echo  (팀원이 접속이 안 되면 open-firewall.bat 을 관리자 권한으로 실행하세요)
echo  이 창을 닫으면 앱이 꺼집니다.
echo ================================================
echo.
start "" http://localhost:8501
.venv\Scripts\streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
pause
