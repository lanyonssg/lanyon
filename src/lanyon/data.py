"""Data files: YAML under srcdir/_data/, exposed to every template as `data`.

`_data/dataobject.yaml` is `data.dataobject`, and a subdirectory nests:
`_data/team/members.yml` is `data.team.members`.
"""
from pathlib import Path, PurePath

import yaml

DATA_DIR_NAME = "_data"
EXTENSIONS = (".yaml", ".yml")


def load_data(files: dict[str, Path]) -> dict:
    """Read the data files among files ({path relative to srcdir: path})."""
    data = {}
    # Shallow files first, so team.yaml is in place before team/members.yaml.
    for rel, path in sorted(files.items(), key=lambda item: (len(PurePath(item[0]).parts), item[0])):
        top, *dirs = PurePath(rel).parts[:-1] or ("",)
        if top != DATA_DIR_NAME or path.suffix not in EXTENSIONS or any(p.startswith(".") for p in PurePath(rel).parts):
            continue
        try:
            value = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError) as exc:
            raise ValueError(f"could not read data file {rel}: {exc}") from exc

        parent = data
        for name in dirs:
            parent = parent.setdefault(name, {}) if isinstance(parent, dict) else None
        if not isinstance(parent, dict) or path.stem in parent:
            print(f"WARNING: data file {rel} has the same name as other data, skipping")
            continue
        parent[path.stem] = value
    return data
