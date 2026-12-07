@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pygame opencv-python numpy
if errorlevel 1 goto fail
python -m PyInstaller --noconfirm --clean --windowed --name NobodyCame --icon "icon.ico" ^
 --add-data "fonts;fonts" ^
 --add-data "img;img" ^
 --add-data "audio;audio" ^
 nobody_came.py
if errorlevel 1 goto fail
powershell -NoProfile -Command "Compress-Archive -Path 'dist\NobodyCame' -DestinationPath 'dist\NobodyCame.zip' -Force"
echo.
echo Done: dist\NobodyCame\NobodyCame.exe
echo Zip for upload: dist\NobodyCame.zip
pause
exit /b 0
:fail
echo.
echo Build failed.
pause
exit /b 1
