#!/usr/bin/env python3
"""Check that plugins work in a built `lanyon` binary.

    python3 scripts/check_binary.py dist/lanyon [plugin repository URL ...]

Builds a site whose own plugin imports the whole standard library, and which
uses the given plugin repositories. Run it with the Python that built the
binary: a module that this Python can't import isn't expected in the binary.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from stdlib_modules import stdlib_modules

PROBE = '''\
import importlib, json, warnings
from pathlib import Path

warnings.simplefilter("ignore")
failed = {}
for name in json.loads(Path(__file__).with_name("modules.json").read_text()):
    try:
        importlib.import_module(name)
    except BaseException as exc:
        failed[name] = repr(exc)
Path(__file__).with_name("failed.json").write_text(json.dumps(failed))
'''


def main() -> None:
    binary, urls = Path(sys.argv[1]).resolve(), sys.argv[2:]
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp, "site")
        plugins = site / "_plugins"
        plugins.mkdir(parents=True)
        (site / "_config.yml").write_text(json.dumps({"plugins": urls}))
        (site / "index.html").write_text("<h1>Hello</h1>\n")
        probe = plugins / "probe.py"
        probe.write_text(PROBE)
        modules = stdlib_modules()
        (plugins / "modules.json").write_text(json.dumps(modules))
        report = plugins / "failed.json"

        subprocess.run([sys.executable, str(probe)], check=True)
        expected = json.loads(report.read_text())
        report.unlink()

        result = subprocess.run(
            [str(binary), "-i", str(site), "-o", str(Path(tmp, "out"))],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        print(result.stdout, end="")
        if result.returncode != 0:
            sys.exit(f"FAILED: lanyon exited with {result.returncode}")
        # Lanyon skips a plugin that doesn't load, and still exits with 0.
        if "WARNING" in result.stdout:
            sys.exit("FAILED: lanyon printed a warning")
        if not report.exists():
            sys.exit("FAILED: the site's own plugin didn't run")
        missing = {n: e for n, e in json.loads(report.read_text()).items() if n not in expected}
        for name, error in missing.items():
            print(f"{name}: {error}")
        if missing:
            sys.exit(f"FAILED: {len(missing)} standard library modules don't import in the binary")
        print(f"OK: {len(modules) - len(expected)} standard library modules import in the binary")


if __name__ == "__main__":
    main()
