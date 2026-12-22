@echo off
setlocal
cd /d "%~dp0"
set "ENV=C:\build_env_py"
set "PY=%ENV%\Scripts\python.exe"

if not exist "%PY%" (
    echo Creating build environment in %ENV% ...
    py -3.12 -m venv "%ENV%" || goto :fail
    "%PY%" -m pip install --upgrade pip || goto :fail
)

"%PY%" -m pip install pyinstaller {{PACKAGES}} || goto :fail

echo Building {{APP_NAME}}...
"%PY%" -m PyInstaller --clean --noconfirm --onedir --windowed --icon NONE --name "{{APP_NAME}}" {{COLLECT}} --hidden-import PIL._tkinter_finder --exclude-module torch --exclude-module transformers --exclude-module kernels --exclude-module sklearn --exclude-module polars --exclude-module _polars_runtime_32 --exclude-module pygame --exclude-module nltk --exclude-module pytest --exclude-module torchaudio --exclude-module tensorflow --exclude-module sqlalchemy --exclude-module fastapi --exclude-module uvicorn --exclude-module boto3 --exclude-module botocore {{SCRIPT}}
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
