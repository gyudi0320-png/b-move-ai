@echo off
chcp 65001 >nul
net session >nul 2>nul
if errorlevel 1 (
  echo 관리자 권한이 필요합니다. 이 파일을 마우스 오른쪽 버튼으로 눌러 "관리자 권한으로 실행"을 선택하세요.
  pause
  exit /b 1
)
netsh advfirewall firewall delete rule name="BMove Blog Studio" >nul 2>nul
netsh advfirewall firewall add rule name="BMove Blog Studio" dir=in action=allow protocol=TCP localport=8501 profile=private,domain
echo.
echo 8501 포트를 열었습니다. (회사/개인 네트워크에서만 허용, 공용 와이파이는 차단)
echo 그래도 안 되면 Windows 설정 ^> 네트워크 에서 현재 네트워크를 "개인 네트워크"로 바꿔 주세요.
pause
