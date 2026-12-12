@echo off
REM Build DinoFetch.exe (single file, includes ffmpeg + app icon)
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller pillow
if errorlevel 1 (
  echo DEPENDENCY INSTALL FAILED
  pause
  exit /b 1
)
python -m PyInstaller DinoFetch.spec --noconfirm --clean
if errorlevel 1 (
  echo BUILD FAILED
  pause
  exit /b 1
)
echo.
echo Built: dist\DinoFetch.exe
echo Downloads are saved next to the exe, in the downloads\ folder.
pause
