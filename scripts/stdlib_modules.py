"""The standard library modules that go into the `lanyon` binary."""
import importlib.util
import pkgutil
import sys

# Not useful to a plugin: tkinter and what is built on it (it needs a display,
# and would add the Tcl/Tk libraries), pip's installer, Python's own tests, and
# two jokes that act when imported.
LEFT_OUT = {
    "tkinter", "_tkinter", "idlelib", "turtle", "turtledemo",
    "ensurepip", "test", "antigravity", "this",
}


def stdlib_modules() -> list[str]:
    """Every module this Python has, with submodules, without importing them."""
    found = []
    for name in sorted(sys.stdlib_module_names - LEFT_OUT):
        spec = importlib.util.find_spec(name)
        if spec is None:
            continue  # belongs to another operating system
        found.append(name)
        if spec.submodule_search_locations:
            found += _submodules(name, list(spec.submodule_search_locations))
    return found


def _submodules(package: str, path: list[str]) -> list[str]:
    found = []
    for module in pkgutil.iter_modules(path):
        # A __main__ module is a command, which runs when imported.
        if module.name in ("__main__", "test", "tests"):
            continue
        name = f"{package}.{module.name}"
        found.append(name)
        if module.ispkg:
            found += _submodules(name, [f"{p}/{module.name}" for p in path])
    return found
