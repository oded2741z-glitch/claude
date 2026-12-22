import os
import sys
import time
import traceback

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w"))

os.environ["RF_HOME"] = APP_DIR

if getattr(sys, "frozen", False):
    import types

    os.environ["TORCHDYNAMO_DISABLE"] = "1"

    class _DummyModule(types.ModuleType):
        __all__ = []

        def __getattr__(self, name):
            if name.startswith("__") and name.endswith("__"):
                raise AttributeError(name)
            sub = _DummyModule(f"{self.__name__}.{name}")
            setattr(self, name, sub)
            return sub

    sys.modules.setdefault("torch._numpy", _DummyModule("torch._numpy"))


def log_error(title):
    try:
        with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {title}\n")
            f.write(traceback.format_exc())
            f.write("\n")
    except OSError:
        pass
