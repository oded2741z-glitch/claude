@echo off
setlocal
cd /d "%~dp0"
echo === RF-DETR Detector build ===

set "PY=py -3"
%PY% --version >nul 2>&1 || set "PY=python"
%PY% --version >nul 2>&1 || goto :nopython

if not exist "build_env\Scripts\python.exe" (
    echo Creating build environment...
    %PY% -m venv build_env || goto :fail
)
set "VPY=build_env\Scripts\python.exe"

"%VPY%" -m pip install --upgrade pip || goto :fail

"%VPY%" -c "import sys, torch; sys.exit(0 if torch.version.cuda else 1)" >nul 2>&1 && goto :torch_ok
for %%C in (cu132 cu130 cu128) do (
    echo Installing PyTorch with CUDA %%C...
    "%VPY%" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/%%C && goto :torch_ok
)
echo Could not install PyTorch with CUDA.
goto :fail

:torch_ok
echo Installing other packages...
"%VPY%" -m pip install rfdetr opencv-python pillow av pyinstaller || goto :fail
"%VPY%" -c "import sys, torch; print('PyTorch', torch.__version__, 'CUDA', torch.version.cuda); sys.exit(0 if torch.version.cuda else 1)" || goto :cpu_torch

echo Building...
"%VPY%" -m PyInstaller --noconfirm --clean --windowed --icon NONE --name "RF-DETR Detector" --collect-all rfdetr --collect-all supervision --collect-all torchvision --collect-submodules av --hidden-import PIL._tkinter_finder rfdetr_detector.py || goto :fail

echo Copying CUDA DLLs...
"%VPY%" -c "import glob, os, shutil, sysconfig; src = os.path.join(sysconfig.get_paths()['purelib'], 'nvidia'); dst = os.path.join('dist', 'RF-DETR Detector', '_internal', 'torch', 'lib'); files = glob.glob(os.path.join(src, '**', '*.dll'), recursive=True); [shutil.copy2(f, dst) for f in files]; print('Copied', len(files), 'CUDA DLLs')" || goto :fail

if exist "rf-detr-medium.pth" copy /y "rf-detr-medium.pth" "dist\RF-DETR Detector\" >nul

echo.
echo Done: dist\RF-DETR Detector\RF-DETR Detector.exe
pause
exit /b 0

:nopython
echo Python not found. Install Python from python.org and run again.
goto :fail

:cpu_torch
echo PyTorch was replaced by a CPU-only build. Delete the build_env folder and run again.

:fail
echo.
echo Build failed.
pause
exit /b 1
