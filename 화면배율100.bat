@echo off
rem ===== 윈도우 화면 배율을 모든 모니터 100% 로 맞추기 =====
rem  (디스플레이 설정에 100%로 보여도, 로그아웃 전까지는 예전 배율(150% 등)이 남아 있는 경우가 많음)
echo.
echo  모든 모니터의 화면 배율을 100%% 로 맞춥니다.
echo.
reg add "HKCU\Control Panel\Desktop" /v Win8DpiScaling /t REG_DWORD /d 1 /f >nul
reg add "HKCU\Control Panel\Desktop" /v LogPixels /t REG_DWORD /d 96 /f >nul
reg delete "HKCU\Control Panel\Desktop\PerMonitorSettings" /f >nul 2>nul
echo  [완료] 배율을 100%% 로 저장했습니다.
echo.
echo  ※ 로그아웃(또는 재부팅)해야 적용됩니다.
echo    게임·접속기·매크로를 먼저 다 끄고 진행하세요.
echo.
set /p ANS=지금 로그아웃할까요? (Y/N) : 
if /i "%ANS%"=="Y" (
    shutdown /l
) else (
    echo  나중에 직접 로그아웃하거나 재부팅하세요.
    pause
)
