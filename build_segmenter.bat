@echo off
cd /d "%~dp0"
if exist "C:\build_env\Scripts\activate.bat" call "C:\build_env\Scripts\activate.bat"
echo Building Vehicle Segmenter...
python -m PyInstaller --clean --noconfirm --onedir --console --name "VehicleSegmenter" --collect-all torch --collect-all torchvision --collect-all trackers --collect-all supervision --exclude-module kernels --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore --exclude-module rfdetr --exclude-module transformers vehicle_segmenter.py
set BUILD_RESULT=%errorlevel%
echo.
if %BUILD_RESULT% neq 0 (
    echo BUILD FAILED! Check the error message above.
) else (
    if exist "*.pth" copy /y "*.pth" "dist\VehicleSegmenter\" >nul
    if exist "dist\VehicleSegmenter\rf-detr-medium.pth" del "dist\VehicleSegmenter\rf-detr-medium.pth"
    echo Build complete! Output folder: dist\VehicleSegmenter
)
pause
