@echo off
rem 예약 작업이 매일 실행하는 파일: 시세를 가져와 GitHub에 올리고 update_log.txt에 기록합니다.
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo [%date% %time%] >> update_log.txt
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 gold.py --collect --strict --publish >> update_log.txt 2>&1
) else (
  python gold.py --collect --strict --publish >> update_log.txt 2>&1
)
