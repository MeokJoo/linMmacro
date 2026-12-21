@echo off
cd /d "%~dp0"
rem ===== 처음 한 번만 실행: 다음부터 '확인창 없이' 관리자 권한으로 매크로를 켜도록 설정 =====
net session >nul 2>&1
if errorlevel 1 goto ELEVATE
goto MAIN
:ELEVATE
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b
:MAIN
cd /d "%~dp0"
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for /f "delims=" %%i in ('py -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR goto NOPY
"%PYDIR%\python.exe" -c "import pynput, mss, cv2, numpy" >nul 2>&1
if errorlevel 1 "%PYDIR%\python.exe" -m pip install pynput mss opencv-python numpy
schtasks /create /tn "린M매크로" /tr "\"%PYDIR%\pythonw.exe\" \"%~dp0image_macro.py\"" /sc once /st 00:00 /rl highest /it /f
if errorlevel 1 goto FAIL
echo.
echo 설정 완료! 이제부터는 [매크로실행_확인창없음.bat] 으로 켜면
echo 관리자 권한 확인창 없이 바로 켜집니다. (원격에서도 OK)
echo ※ 매크로 폴더를 다른 곳으로 옮기면 이 파일을 한 번 더 실행하세요.
pause
exit /b
:NOPY
echo 파이썬을 찾지 못했습니다.
pause
exit /b
:FAIL
echo 설정 실패 - 이 창을 캡처해서 보내주세요.
pause
