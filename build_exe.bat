@echo off
cd /d "%~dp0"
if exist "C:\build_env\Scripts\activate.bat" call "C:\build_env\Scripts\activate.bat"
echo Building Vehicle Detector...
python -m PyInstaller --clean --noconfirm --onedir --windowed --name "VehicleDetector" --collect-all torch --collect-all torchvision --collect-all rfdetr --collect-all trackers --collect-all supervision --collect-all transformers --exclude-module kernels --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore vehicle_detector.py
set BUILD_RESULT=%errorlevel%
echo.
if %BUILD_RESULT% neq 0 (
    echo BUILD FAILED! Check the error message above.
) else (
    if exist "rf-detr-medium.pth" copy /y "rf-detr-medium.pth" "dist\VehicleDetector\" >nul
    echo Build complete! Output folder: dist\VehicleDetector
)
pause
