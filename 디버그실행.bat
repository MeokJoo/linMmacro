@echo off
cd /d "%~dp0"
echo ===== 디버그 실행 =====
echo [1] 파이썬 위치
where python
where py
echo.
echo [2] 파이썬 버전 / 패키지
python -c "import sys;print(sys.version);print(sys.executable)"
python -c "import tkinter, cv2, mss, numpy, pynput;print('패키지 OK')"
echo.
echo [3] 프로그램 실행 (창이 뜨면 정상 - 창을 닫으면 여기로 돌아옵니다)
python -X faulthandler -u "%~dp0image_macro.py"
echo 종료코드: %errorlevel%
echo.
echo ===== 이 창 전체를 캡처해서 보내주세요 =====
pause
