@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 금 가격 적정성 평가
echo 금 가격 적정성 평가를 시작합니다. 잠시 후 브라우저가 열립니다.
echo 사용을 마치면 이 창을 닫으세요.
echo.
set PYTHONIOENCODING=utf-8
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 gold.py --publish
) else (
  python gold.py --publish
)
if errorlevel 1 (
  echo.
  echo 실행에 실패했습니다. Python이 설치되어 있는지 확인해 주세요.
  pause
)
