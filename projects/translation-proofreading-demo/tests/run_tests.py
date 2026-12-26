"""Zero-dependency test runner: python3 tests/run_tests.py"""
import importlib.util, pathlib, sys, traceback
here = pathlib.Path(__file__).parent
total = failed = 0
for f in sorted(here.glob("test_*.py")):
    spec = importlib.util.spec_from_file_location(f.stem, f)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    for name in sorted(dir(mod)):
        if name.startswith("test_"):
            total += 1
            try:
                getattr(mod, name)(); print(f"PASS {f.name}::{name}")
            except Exception:
                failed += 1; print(f"FAIL {f.name}::{name}"); traceback.print_exc()
print(f"{total-failed}/{total} tests passed")
sys.exit(1 if failed else 0)
