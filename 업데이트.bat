@echo off
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
  echo [!] git 이 설치되어 있지 않습니다. https://git-scm.com 에서 설치 후 다시 실행하세요.
  pause
  exit /b
)
if not exist ".git" (
  echo 처음 연결: 이 폴더를 linMmacro 저장소와 연결합니다...
  git init -q
  git remote add origin https://github.com/MeokJoo/linMmacro
)
echo 최신 버전 받는 중...
git fetch -q origin main
if errorlevel 1 (
  echo [!] 받기 실패 - 인터넷 / GitHub 로그인 확인
  pause
  exit /b
)
git reset -q --hard origin/main
echo.
echo 업데이트 완료. accounts.csv 등 계정 기록은 그대로입니다.
for /f "tokens=*" %%a in ('git log -1 --format^="%%s"') do echo 현재 버전: %%a
echo.
pause
