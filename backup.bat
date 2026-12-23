@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist data (
  echo 아직 백업할 데이터가 없습니다.
  pause
  exit /b 0
)
if not exist backups mkdir backups
powershell -NoProfile -Command "Compress-Archive -Path data -DestinationPath ('backups\data_' + (Get-Date -Format yyyyMMdd_HHmm) + '.zip') -Force"
if errorlevel 1 (
  echo 백업 실패. 앱을 끄고 다시 시도해 주세요.
) else (
  echo 백업 완료: backups 폴더를 확인하세요. USB나 클라우드 드라이브에도 복사해 두면 안전합니다.
)
pause
