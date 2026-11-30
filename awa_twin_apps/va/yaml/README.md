# awa_tools' YAML, copied

`Zone1.yaml` and `Zone2.yaml` are awa_tools' device lists (`awa_tools/db/package_data/yaml/`), copied 2026-11-30 from
the `awa-tools-update` checkout (files dated 2026-11-20, awa_tools 0.1.0; not a git checkout, so no commit), byte for
byte. The virtual accelerator (`../ioc.py`, `YAML_DIR`) serves their PVs, so it does not need awa_tools installed.
To serve another copy (e.g. a newer awa_tools'): `awa-virtual-accelerator DATA --yaml-dir <awa_tools>/awa_tools/db/package_data/yaml`.
