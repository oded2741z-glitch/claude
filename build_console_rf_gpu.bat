@echo off
cd /d "%~dp0"
set "ENV=C:\build_env_gpu"
set "PY=%ENV%\Scripts\python.exe"

if not exist "%ENV%\ready.txt" (
    echo Creating GPU build environment in %ENV% ...
    if not exist "%PY%" py -3.12 -m venv "%ENV%" || goto :fail
    "%PY%" -m pip install --upgrade pip || goto :fail
    "%PY%" -m pip install torch==2.14.1 torchvision --index-url https://download.pytorch.org/whl/cu126 || goto :fail
    "%PY%" -m pip install torch==2.14.1 rfdetr "trackers==2.6.1" opencv-python pillow pyinstaller || goto :fail
    echo ready> "%ENV%\ready.txt"
)

"%PY%" -c "import torch; print('PyTorch', torch.__version__, '- CUDA available:', torch.cuda.is_available())"

echo Building ConsoleRF (GPU)...
"%PY%" -m PyInstaller --clean --noconfirm --onedir --console --name "ConsoleRF_GPU" --collect-all torch --collect-all torchvision --collect-all rfdetr --collect-all trackers --collect-all supervision --collect-all transformers --exclude-module kernels --exclude-module tkinter --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore console_rf.py
if errorlevel 1 goto :fail

if exist "rf-detr-medium.pth" copy /y "rf-detr-medium.pth" "dist\ConsoleRF_GPU\" >nul
echo.
echo Build complete! Output folder: dist\ConsoleRF_GPU
pause
exit /b 0

:fail
echo.
echo BUILD FAILED! Check the error message above.
pause
exit /b 1
