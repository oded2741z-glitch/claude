@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pygame opencv-python numpy
if errorlevel 1 goto fail
python -m PyInstaller --noconfirm --clean --windowed --name NobodyCameDemo --icon "icon.ico" ^
 --add-data "fonts;fonts" ^
 --add-data "img\loading.mp4;img" ^
 --add-data "img\intro.mp4;img" ^
 --add-data "img\turn.mp4;img" ^
 --add-data "img\walker.mp4;img" ^
 --add-data "img\scare.mp4;img" ^
 --add-data "audio\one_two_three.wav;audio" ^
 --add-data "audio\ambient.wav;audio" ^
 --add-data "audio\runstep.mp3;audio" ^
 --add-data "audio\clown_walk.wav;audio" ^
 --add-data "audio\scream.mp3;audio" ^
 --add-data "audio\bike.wav;audio" ^
 --add-data "audio\tinnitus.wav;audio" ^
 --add-data "audio\knife.mp3;audio" ^
 --add-data "img\tv_empty.mp4;img" ^
 --add-data "img\tv_set.jpg;img" ^
 --add-data "img\room_back.jpg;img" ^
 nobody_came_demo.py
if errorlevel 1 goto fail
echo.
echo Done: dist\NobodyCameDemo\NobodyCameDemo.exe
pause
exit /b 0
:fail
echo.
echo Build failed.
pause
exit /b 1
