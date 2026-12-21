@echo off
rem 관리자 권한으로, 확인창 없이 매크로 켜기 (처음에 '처음1번_관리자자동실행설정.bat'을 한 번 실행해 둬야 함)
schtasks /run /tn "린M매크로" >nul 2>&1
if errorlevel 1 goto NOTSET
exit /b
:NOTSET
echo 아직 설정이 안 됐습니다. [처음1번_관리자자동실행설정.bat] 을 먼저 한 번 실행하세요.
pause
