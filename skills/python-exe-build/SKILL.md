---
name: python-exe-build
description: Build a Windows EXE for Oded's single-file Python apps (tkinter GUIs, terminal tools, and apps using PyTorch / RF-DETR / torchvision) with PyInstaller, using a proven recipe that avoids known crashes. Use whenever Oded asks for a build, an EXE, build.bat / build_exe.bat, packaging, or running a program without Python installed.
---

# Python EXE build (Windows, PyInstaller)

A proven recipe for packaging Oded's Python apps as a Windows EXE folder. Every rule here
comes from a real failure. Follow it exactly instead of improvising.

## Workflow

1. **Read the script's imports** and classify it:
   - **Torch app**: imports `torch`, `torchvision`, `rfdetr`, `ultralytics`, `transformers` or similar.
   - **Plain app**: everything else (tkinter, cv2, numpy, PIL, requests...).
   - Also note whether it is a **GUI app** (tkinter window) or a **terminal app** (prints to
     the console, reads input, stops with Ctrl+C).
2. **Add the frozen-app header** from `templates/frozen_header.py` to the top of the script,
   right after the standard-library imports and before any third-party import. For a plain app,
   omit the torch block. Replace any `os.path.dirname(__file__)` used for data, models, config
   or logs with `APP_DIR`.
3. **Add error logging**: every `except` that reports an error to the UI must also call
   `log_error("<context>")` (in the header) so `error.log` appears next to the EXE.
   A windowed EXE has no console, so this is the only way to see a traceback.
4. **Create the build script** next to the app from the matching template:
   `templates/build_torch.bat` or `templates/build_plain.bat`.
   Fill the placeholders (see below). Write it with **CRLF** line endings.
   For a **terminal app**: replace `--windowed` with `--console`, remove
   `--hidden-import PIL._tkinter_finder` unless it uses `PIL.ImageTk`, name the script
   `build_<name>.bat` if the folder already has a build.bat, and copy its config file
   (e.g. `settings.ini`) into `dist` in `{{EXTRA_FILES}}` when it exists.
5. **Test what can be tested** (in a Linux container, a PyInstaller build is not a Windows build):
   - Run the app from source and confirm nothing changed.
   - If PyInstaller and a display (Xvfb) are available, build with the same flags on Linux and
     run the binary: it catches missing hidden imports, data files and import-time crashes.
   - State plainly that the Windows build itself was not run, and give Oded the manual check:
     double-click the .bat, open the EXE, run the main action, check that no `error.log` appears.
6. If Oded reports an error, ask for `error.log` (next to the EXE) before guessing.

## Placeholders

| Placeholder | Value |
|---|---|
| `{{APP_NAME}}` | EXE and folder name, e.g. `RF-DETR Detector` |
| `{{SCRIPT}}` | the script file, e.g. `rfdetr_detector.py` |
| `{{PACKAGES}}` | pip packages the app imports, besides torch/torchvision, e.g. `rfdetr opencv-python pillow av` |
| `{{COLLECT}}` | extra `--collect-all X` for packages with data files or dynamic imports (see below) |
| `{{EXTRA_FILES}}` | lines that copy model/config files into the output folder (or remove the line) |

## Fixed rules (do not change without a reason)

- **Isolated environment, never the global Python.** PyInstaller packs every importable
  library it can reach; the global environment pulled in `polars` (crashed the build on a CPU
  without AVX2/FMA, leaving `dist` empty) and `sklearn`/`scipy.stats` (NameError at runtime).
  - Torch apps share `C:\build_env_gpu` (Python 3.12, PyTorch 2.14.1, cu126). Reuse it; a
    `ready.txt` marker skips reinstalling 3 GB. Install missing packages with an
    `import X || pip install X` line, never by deleting the marker.
  - Plain apps use `C:\build_env_py` (Python 3.12).
- **PyTorch 2.14.1 + cu126**, pinned. Newer PyTorch (2.16) on Windows ships CUDA DLLs as
  separate NVIDIA packages found at runtime by `cuda-pathfinder`, which PyInstaller does not pack
  (`Error loading caffe2_nvrtc.dll`), and has no `torch.jit.trace`. cu126 does not support
  RTX 50 (Blackwell) cards; if Oded has one, switch to cu128 with a matching PyTorch and add
  the CUDA-DLL copy step from the "Known failures" table.
- `--onedir --windowed --icon NONE --clean --noconfirm` for GUI apps; `--console` instead of
  `--windowed` for terminal apps (a windowed EXE has no console, so a terminal app would show
  nothing). Onedir, because a one-file EXE unpacks gigabytes on every start. `--icon NONE`
  gives no Python/PyInstaller logo.
- Always `--hidden-import PIL._tkinter_finder` when the app uses `PIL.ImageTk`.
- Always exclude unused heavy libraries (the list in the templates). Exclude `transformers`
  unless the app really uses it (RF-DETR windowed backbones, incl. Medium, do not).
- Models: the app stores downloads next to the EXE via `APP_DIR` (`RF_HOME` for RF-DETR).
  The .bat copies an existing model file into `dist` to avoid a 400 MB download.
- Add `build/`, `dist/`, `*.spec`, `*.pth`, `error.log` to `.gitignore`.

## Which packages need --collect-all

| Package | Flags |
|---|---|
| torch, torchvision | `--collect-all torch --collect-all torchvision` (always, for torch apps) |
| rfdetr | `--collect-all rfdetr --collect-all supervision` |
| av (PyAV) | `--collect-submodules av` |
| ultralytics | `--collect-all ultralytics` |
| trackers | `--collect-all trackers` |
| transformers (only if really used) | `--collect-all transformers` and remove it from the excludes |

## Known failures and fixes

| Symptom | Cause | Fix |
|---|---|---|
| `dist` empty, build stops; polars "AVX2/FMA" error | global environment polars | isolated env + `--exclude-module polars --exclude-module _polars_runtime_32` |
| `operator torchvision::nms does not exist` | torchvision binaries not packed | `--collect-all torchvision` (and `torch`) |
| crash in `torch._numpy._ufuncs`, `has no attribute 'fft'` | torch._dynamo import in a frozen app | torch block of `frozen_header.py` (`TORCHDYNAMO_DISABLE`, `_DummyModule`) |
| `NameError: name 'obj'/'name' is not defined` in scipy.stats | transformers pulls sklearn/scipy | `--exclude-module sklearn --exclude-module transformers` |
| `invalid command name "PyImagingPhoto"` / no `PIL._tkinter_finder` | Pillow Tk bridge not detected | `--hidden-import PIL._tkinter_finder` |
| `Error loading caffe2_nvrtc.dll or one of its dependencies` | PyTorch >= 2.16 keeps CUDA DLLs in separate `nvidia` packages | pin 2.14.1 cu126; or after the build copy every `*.dll` under `site-packages\nvidia` into `dist\<APP>\_internal\torch\lib` |
| crash at start of a windowed EXE when a library prints/logs | `sys.stdout`/`sys.stderr` are `None` | stdout/stderr lines of `frozen_header.py` |
| model downloaded to a temp folder, re-downloaded each run | path based on `__file__` | use `APP_DIR` (`sys.executable` folder when frozen) |
| terminal EXE opens and shows nothing / closes silently | built with `--windowed` | `--console` for terminal apps |
| `torch.jit.trace` missing / TorchScript optimization fails | removed in new PyTorch, or dynamo disabled | wrap optimization in try/except with a plain-model fallback |
