@echo off
rem ===== 린M 매크로 설치 (빈 폴더에 이 파일 하나만 두고 실행) =====
cd /d "%~dp0"
echo.
echo  린M 매크로 설치를 시작합니다.
echo.

rem --- 1) 깃 ---
where git >nul 2>nul
if errorlevel 1 (
    echo [1/4] git 설치 중... ^(확인창이 뜨면 '예'^)
    winget install --id Git.Git -e --silent --accept-source-agreements --accept-package-agreements
    if errorlevel 1 (
        echo   자동 설치 실패 → 열리는 페이지에서 Git 을 받아 설치하세요.
        start https://git-scm.com/download/win
    )
    echo.
    echo   git 설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
    pause
    exit /b
)
echo [1/4] git 확인 OK

rem --- 2) 파이썬 ---
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for /f "delims=" %%i in ('py -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR (
    echo [2/4] 파이썬 설치 중... ^(확인창이 뜨면 '예'^)
    winget install --id Python.Python.3.12 -e --silent --accept-source-agreements --accept-package-agreements
    if errorlevel 1 (
        echo   자동 설치 실패 → 열리는 페이지에서 Python 을 받아 설치하세요.
        echo   ※ 설치 첫 화면에서 'Add python.exe to PATH' 를 꼭 체크!
        start https://www.python.org/downloads/windows/
    )
    echo.
    echo   파이썬 설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
    pause
    exit /b
)
echo [2/4] 파이썬 확인 OK (%PYDIR%)

rem --- 3) 매크로 받기 ---
if exist "%~dp0린M매크로\.git" (
    echo [3/4] 이미 받아져 있음 → 최신으로 업데이트
    git -C "%~dp0린M매크로" fetch -q origin main
    git -C "%~dp0린M매크로" reset -q --hard origin/main
) else (
    echo [3/4] 매크로 받는 중...
    git clone -q https://github.com/MeokJoo/linMmacro "%~dp0린M매크로"
    if errorlevel 1 (
        echo   받기 실패 - 인터넷 연결을 확인하고 다시 실행하세요.
        pause
        exit /b
    )
)

rem --- 4) 필요한 패키지 ---
echo [4/4] 필요한 패키지 설치 중... (처음엔 1~2분)
"%PYDIR%\python.exe" -m pip install -q pynput mss opencv-python numpy
if errorlevel 1 (
    echo   패키지 설치 실패 - 이 창을 캡처해서 관리자에게 보내 주세요.
    pause
    exit /b
)

rem --- 바탕화면 바로가기 ---
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\린M 매크로.lnk');$s.TargetPath='%~dp0린M매크로\매크로실행.bat';$s.WorkingDirectory='%~dp0린M매크로';$s.Save()" >nul 2>&1

echo.
echo  설치 완료!  바탕화면의 [린M 매크로] 로 켜세요.
echo  처음 켜면 '처음 설정' 창이 뜹니다. ① PC번호를 관리자에게 보내 주세요.
echo.
pause
start "" "%~dp0린M매크로\매크로실행.bat"
