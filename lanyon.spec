# PyInstaller build of the single-file `lanyon` binary, used by
# scripts/build.sh, docker/Dockerfile and .github/workflows/release.yml:
#
#   pyinstaller lanyon.spec
#
# PyInstaller only bundles the modules it can see being imported. Plugins are
# loaded from disk at run time and may import any of the standard library, so
# all of it is listed here.
import sys

sys.path.insert(0, f"{SPECPATH}/scripts")
from stdlib_modules import stdlib_modules

a = Analysis(["src/lanyon_entry.py"], hiddenimports=stdlib_modules())
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, name="lanyon", console=True)
