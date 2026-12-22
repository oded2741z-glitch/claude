@echo off
setlocal
cd /d "%~dp0"
set "ENV=C:\build_env_gpu"
set "PY=%ENV%\Scripts\python.exe"

if not exist "%ENV%\ready.txt" (
    echo Creating GPU build environment in %ENV% ...
    if not exist "%PY%" py -3.12 -m venv "%ENV%" || goto :fail
    "%PY%" -m pip install --upgrade pip || goto :fail
    "%PY%" -m pip install torch==2.14.1 torchvision --index-url https://download.pytorch.org/whl/cu126 || goto :fail
    "%PY%" -m pip install torch==2.14.1 pyinstaller || goto :fail
    echo ready> "%ENV%\ready.txt"
)

"%PY%" -m pip install torch==2.14.1 {{PACKAGES}} || goto :fail

"%PY%" -c "import torch; print('PyTorch', torch.__version__, '- CUDA available:', torch.cuda.is_available())"

echo Building {{APP_NAME}}...
"%PY%" -m PyInstaller --clean --noconfirm --onedir --windowed --icon NONE --name "{{APP_NAME}}" --collect-all torch --collect-all torchvision {{COLLECT}} --hidden-import PIL._tkinter_finder --exclude-module transformers --exclude-module kernels --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore {{SCRIPT}}
if errorlevel 1 goto :fail

{{EXTRA_FILES}}
echo.
echo Build complete! Output folder: dist\{{APP_NAME}}
pause
exit /b 0

:fail
echo.
echo BUILD FAILED! Check the error message above.
pause
exit /b 1
