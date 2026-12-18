@echo off
chcp 65001 >nul
powershell -NoProfile -Command "Unregister-ScheduledTask -TaskName 'GoldEvalDailyUpdate' -Confirm:$false"
if errorlevel 1 (
  echo 등록된 예약 작업이 없거나 해제에 실패했습니다.
) else (
  echo 매일 자동 갱신을 해제했습니다.
)
pause
