@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 매일 11:40에 금 시세를 가져와 GitHub에 올리는 예약 작업을 등록합니다.
echo 그 시각에 PC가 꺼져 있었다면 다음에 켜질 때 실행됩니다.
echo.
powershell -NoProfile -Command "$p=Join-Path '%~dp0' 'auto_update.bat'; $a=New-ScheduledTaskAction -Execute $p -WorkingDirectory '%~dp0'; $t=New-ScheduledTaskTrigger -Daily -At '11:40'; $s=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 15); Register-ScheduledTask -TaskName 'GoldEvalDailyUpdate' -Action $a -Trigger $t -Settings $s -Description 'Gold price evaluation daily update' -Force | Out-Null"
if errorlevel 1 (
  echo 등록에 실패했습니다.
) else (
  echo 등록했습니다. 작업 스케줄러에서 GoldEvalDailyUpdate 로 확인할 수 있습니다.
  echo 실행 기록은 이 폴더의 update_log.txt 에 남습니다.
)
pause
