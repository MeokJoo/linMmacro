@echo off
cd /d "%~dp0"

rem 관리자 권한이 아니면 관리자 권한으로 다시 실행
net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"

rem 실제 파이썬 위치 찾기 (python 또는 py)
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for /f "delims=" %%i in ('py -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for %%v in (313 312 311 310) do (
    if not defined PYDIR if exist "%LocalAppData%\Programs\Python\Python%%v\python.exe" set "PYDIR=%LocalAppData%\Programs\Python\Python%%v"
    if not defined PYDIR if exist "%ProgramFiles%\Python%%v\python.exe" set "PYDIR=%ProgramFiles%\Python%%v"
)
if not defined PYDIR (
    echo 파이썬을 찾지 못했습니다. 매크로 폴더의 설치.bat 을 먼저 실행하세요.
    pause
    exit /b
)
if not defined PYDIR (
    echo 파이썬을 찾지 못했습니다.
    pause
    exit /b
)

"%PYDIR%\python.exe" -c "import pynput, mss, cv2, numpy" >nul 2>&1
if errorlevel 1 (
    echo 필요한 패키지 설치 중... 1~2분 걸립니다
    "%PYDIR%\python.exe" -m pip install pynput mss opencv-python numpy
)

start "" "%PYDIR%\pythonw.exe" "%~dp0image_macro.py"
