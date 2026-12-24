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

rem --- 1) 파이썬 (없으면 자동 설치 → 설치가 끝나면 다시 실행할 필요 없이 바로 이어서) ---
call :FINDPY
if not defined PYDIR goto NOPY
:PYOK
echo [1/4] 파이썬 OK (%PYDIR%)
echo python OK %PYDIR%>> "%LOG%"

rem --- 2) 깃 (자동 업데이트용 · 없으면 자동 설치) ---
call :FINDGIT
if not defined GITEXE goto NOGIT
:GITOK
for %%d in ("%GITEXE%") do set "PATH=%%~dpd;%PATH%"
echo [2/4] git OK (%GITEXE%)
echo git OK %GITEXE%>> "%LOG%"

rem --- 3) 매크로 받기 / 업데이트 연결 ---
if exist "%APPDIR%image_macro.py" goto HAVEAPP
echo [3/4] 매크로 받는 중...
"%GITEXE%" clone -q https://github.com/MeokJoo/linMmacro.git "%APPDIR%" >> "%LOG%" 2>&1
if errorlevel 1 goto CLONEFAIL
goto PKG
:HAVEAPP
echo [3/4] 매크로 파일 있음 → 자동 업데이트 연결
pushd "%APPDIR%"
if not exist ".git" (
    "%GITEXE%" init -q >> "%LOG%" 2>&1
    "%GITEXE%" remote add origin https://github.com/MeokJoo/linMmacro.git >> "%LOG%" 2>&1
)
"%GITEXE%" -c safe.directory=* fetch -q origin main >> "%LOG%" 2>&1
"%GITEXE%" -c safe.directory=* reset -q --hard origin/main >> "%LOG%" 2>&1
"%GITEXE%" -c safe.directory=* branch -q -u origin/main >> "%LOG%" 2>&1
popd
goto PKG

:NOGITZIP
rem git 설치가 끝내 안 됨 → 압축으로 받은 폴더면 git 없이 진행 (업데이트는 압축으로 자동)
if not exist "%APPDIR%image_macro.py" goto NOGITFAIL
echo [2/4] git 설치 안 됨 - git 없이 진행 ^(업데이트는 압축으로 자동^)
echo no git - zip mode>> "%LOG%"
goto PKG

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
echo [1/4] 파이썬이 없습니다 → 자동으로 설치합니다. (확인창이 뜨면 '예' / 2~5분)
rem (1) winget 으로 설치
where winget >nul 2>nul
if not errorlevel 1 (
    winget install --id Python.Python.3.12 -e --silent --scope user --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
    call :FINDPY
    if defined PYDIR goto PYOK
)
rem (2) winget 이 없거나 실패 → python.org 에서 설치 파일을 받아서 조용히 설치
echo   python.org 에서 설치 파일 받는 중...
set "PYEXE=%TEMP%\python-3.12.8-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%PYEXE%'" >> "%LOG%" 2>&1
if exist "%PYEXE%" (
    echo   설치 중... 창이 안 떠도 정상 - 1~3분
    "%PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_test=0 >> "%LOG%" 2>&1
    call :FINDPY
    if defined PYDIR goto PYOK
)
rem (3) 그래도 안 되면 직접 설치 안내
echo python install fail>> "%LOG%"
echo.
echo   자동 설치가 안 됩니다. 열리는 페이지에서 Python 을 받아 설치하세요.
echo   ※ 설치 첫 화면 아래 'Add python.exe to PATH' 를 꼭 체크!
echo   설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
start https://www.python.org/downloads/windows/
pause
exit /b

:FINDPY
rem python / py 명령 → 안 되면 흔한 설치 위치를 직접 찾음 (설치 직후 PATH 가 아직 안 바뀌어도 OK)
set "PYDIR="
for /f "delims=" %%i in ('python -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if defined PYDIR if exist "%PYDIR%\python.exe" exit /b
set "PYDIR="
for /f "delims=" %%i in ('py -3 -c "import sys,os;print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%i"
if defined PYDIR if exist "%PYDIR%\python.exe" exit /b
set "PYDIR="
for %%v in (313 312 311 310) do (
    if not defined PYDIR if exist "%LocalAppData%\Programs\Python\Python%%v\python.exe" set "PYDIR=%LocalAppData%\Programs\Python\Python%%v"
    if not defined PYDIR if exist "%ProgramFiles%\Python%%v\python.exe" set "PYDIR=%ProgramFiles%\Python%%v"
)
exit /b

:NOGIT
echo no git>> "%LOG%"
echo [2/4] git 이 없습니다 → 자동으로 설치합니다. (확인창이 뜨면 '예' / 1~3분)
rem (1) winget 으로 설치
where winget >nul 2>nul
if not errorlevel 1 (
    winget install --id Git.Git -e --silent --accept-source-agreements --accept-package-agreements >> "%LOG%" 2>&1
    call :FINDGIT
    if defined GITEXE goto GITOK
)
rem (2) winget 이 없거나 실패 → 깃 설치 파일을 받아서 조용히 설치
echo   git 설치 파일 받는 중...
set "GITSETUP=%TEMP%\Git-2.47.1-64-bit.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://github.com/git-for-windows/git/releases/download/v2.47.1.windows.1/Git-2.47.1-64-bit.exe' -OutFile '%GITSETUP%'" >> "%LOG%" 2>&1
if exist "%GITSETUP%" (
    echo   설치 중... 창이 안 떠도 정상 - 1~3분
    "%GITSETUP%" /VERYSILENT /NORESTART /NOCANCEL /SP- /SUPPRESSMSGBOXES >> "%LOG%" 2>&1
    call :FINDGIT
    if defined GITEXE goto GITOK
)
echo git install fail>> "%LOG%"
goto NOGITZIP

:NOGITFAIL
echo.
echo   git 자동 설치가 안 됩니다. 열리는 페이지에서 Git 을 받아 설치하세요. ^(설치 중 질문은 전부 Next^)
echo   설치가 끝나면 이 창을 닫고 설치.bat 을 한 번 더 실행하세요.
start https://git-scm.com/download/win
pause
exit /b

:FINDGIT
rem git 명령 → 안 되면 흔한 설치 위치를 직접 찾음 (설치 직후 PATH 가 아직 안 바뀌어도 OK)
set "GITEXE="
for /f "delims=" %%i in ('where git 2^>nul') do if not defined GITEXE set "GITEXE=%%i"
if defined GITEXE exit /b
if exist "%ProgramFiles%\Git\cmd\git.exe" set "GITEXE=%ProgramFiles%\Git\cmd\git.exe"
if not defined GITEXE if exist "%LocalAppData%\Programs\Git\cmd\git.exe" set "GITEXE=%LocalAppData%\Programs\Git\cmd\git.exe"
if not defined GITEXE if exist "%ProgramFiles(x86)%\Git\cmd\git.exe" set "GITEXE=%ProgramFiles(x86)%\Git\cmd\git.exe"
exit /b

:CLONEFAIL
echo   받기 실패 - 인터넷 연결을 확인하고 다시 실행하세요. (설치기록.txt 를 관리자에게 보내 주세요)
pause
exit /b

:PIPFAIL
echo   패키지 설치 실패 - 설치기록.txt 를 관리자에게 보내 주세요.
pause
exit /b
