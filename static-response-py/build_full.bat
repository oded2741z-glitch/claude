@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pygame opencv-python numpy
if errorlevel 1 goto fail
python -m PyInstaller --noconfirm --clean --windowed --name DarkGlass ^
 --add-data "fonts;fonts" ^
 --add-data "img;img" ^
 --add-data "audio;audio" ^
 dark_glass.py
if errorlevel 1 goto fail
powershell -NoProfile -Command "Compress-Archive -Path 'dist\DarkGlass' -DestinationPath 'dist\DarkGlass.zip' -Force"
echo.
echo Done: dist\DarkGlass\DarkGlass.exe
echo Zip for upload: dist\DarkGlass.zip
pause
exit /b 0
:fail
echo.
echo Build failed.
pause
exit /b 1
