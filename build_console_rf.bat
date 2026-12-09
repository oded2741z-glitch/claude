@echo off
cd /d "%~dp0"
if exist "C:\build_env\Scripts\activate.bat" call "C:\build_env\Scripts\activate.bat"
echo Building ConsoleRF (CPU)...
python -m PyInstaller --clean --noconfirm --onedir --console --name "ConsoleRF" --collect-all torch --collect-all torchvision --collect-all rfdetr --collect-all trackers --collect-all supervision --collect-all transformers --exclude-module kernels --exclude-module tkinter --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore console_rf.py
if errorlevel 1 goto :fail
if exist "rf-detr-medium.pth" copy /y "rf-detr-medium.pth" "dist\ConsoleRF\" >nul
echo.
echo Build complete! Output folder: dist\ConsoleRF
pause
exit /b 0

:fail
echo.
echo BUILD FAILED! Check the error message above.
pause
exit /b 1
