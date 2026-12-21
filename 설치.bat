@echo off
rem ===== 린M 매크로 설치 =====
rem  방법 A: 빈 폴더에 이 파일 하나만 두고 실행 → 그 안에 linMmacro 폴더를 받아서 설치
rem  방법 B: GitHub 에서 ZIP 으로 받아 압축 푼 폴더 안에서 실행 → 그 자리에 설치
cd /d "%~dp0"
set "LOG=%~dp0설치기록.txt"
echo ===== %date% %time% ===== > "%LOG%"
echo.
echo  린M 매크로 설치를 시작합니다. (창이 닫히지 않으면 정상)
echo.

rem --- 설치할 폴더 정하기 ---
if exist "%~dp0image_macro.py" (
    set "APPDIR=%~dp0"
) else (
    set "APPDIR=%~dp0linMmacro\"
)
echo 설치 폴더: %APPDIR%>> "%LOG%"

rem --- 1) 파이썬 ---
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR for /f "delims=" %%i in ('py -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if not defined PYDIR goto NOPY
echo [1/4] 파이썬 OK (%PYDIR%)
echo python OK %PYDIR%>> "%LOG%"

rem --- 2) 깃 ---
set "HASGIT=1"
where git >nul 2>nul
if errorlevel 1 set "HASGIT=0"
if "%HASGIT%"=="0" goto NOGIT
echo [2/4] git OK
echo git OK>> "%LOG%"

rem --- 3) 매크로 받기 / 업데이트 연결 ---
if exist "%APPDIR%image_macro.py" goto HAVEAPP
echo [3/4] 매크로 받는 중...
git clone -q https://github.com/MeokJoo/linMmacro "%APPDIR%" >> "%LOG%" 2>&1
if errorlevel 1 goto CLONEFAIL
goto PKG
:HAVEAPP
echo [3/4] 매크로 파일 있음 → 자동 업데이트 연결
pushd "%APPDIR%"
if not exist ".git" (
    git init -q >> "%LOG%" 2>&1
    git remote add origin https://github.com/MeokJoo/linMmacro >> "%LOG%" 2>&1
)
git fetch -q origin main >> "%LOG%" 2>&1
git reset -q --hard origin/main >> "%LOG%" 2>&1
popd

:PKG
rem --- 4) 필요한 패키지 ---
echo [4/4] 필요한 패키지 설치 중... (처음엔 1~2분)
"%PYDIR%\python.exe" -m pip install -q pynput mss opencv-python numpy >> "%LOG%" 2>&1
if errorlevel 1 goto PIPFAIL

rem --- 바탕화면 바로가기 ---
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\linM macro.lnk');$s.TargetPath='%APPDIR%매크로실행.bat';$s.WorkingDirectory='%APPDIR%';$s.Save()" >> "%LOG%" 2>&1

echo 설치 완료>> "%LOG%"
echo.
echo  설치 완료!  바탕화면의 [linM macro] 로 켜세요.
echo  처음 켜면 '처음 설정' 창이 뜹니다. ① PC번호를 관리자에게 보내 주세요.
echo.
pause
start "" "%APPDIR%매크로실행.bat"
exit /b

:NOPY
echo no python>> "%LOG%"
echo [1/4] 파이썬이 없습니다 → 설치를 시작합니다. (확인창이 뜨면 '예')
winget install --id Python.Python.3.12 -e --silent --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
if errorlevel 1 (
    echo   자동 설치가 안 됩니다. 열리는 페이지에서 Python 을 받아 설치하세요.
    echo   ※ 설치 첫 화면 아래 'Add python.exe to PATH' 를 꼭 체크!
    start https://www.python.org/downloads/windows/
)
echo.
echo   파이썬 설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
pause
exit /b

:NOGIT
echo no git>> "%LOG%"
echo [2/4] git 이 없습니다 → 설치를 시작합니다. (확인창이 뜨면 '예')
winget install --id Git.Git -e --silent --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
if errorlevel 1 (
    echo   자동 설치가 안 됩니다. 열리는 페이지에서 Git 을 받아 설치하세요. ^(설치 중 질문은 전부 Next^)
    start https://git-scm.com/download/win
)
echo.
echo   git 설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
pause
exit /b

:CLONEFAIL
echo   받기 실패 - 인터넷 연결을 확인하고 다시 실행하세요. (설치기록.txt 를 관리자에게 보내 주세요)
pause
exit /b

:PIPFAIL
echo   패키지 설치 실패 - 설치기록.txt 를 관리자에게 보내 주세요.
pause
exit /b
