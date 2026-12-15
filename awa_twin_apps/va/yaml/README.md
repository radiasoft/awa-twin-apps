# awa_tools' YAML, copied

`Zone1.yaml` and `Zone2.yaml` are awa_tools' device lists (`awa_tools/db/package_data/yaml/`), copied 2026-12-07 from
AWA's update of awa_tools (`~/src/awa_tools`, awa_tools 0.1.0; not a git checkout, so no commit), byte for byte: the
cavities' phase PVs the setpoints (`PhSet`), K1's feedback enable (`phase_fbenb`), K3 feeding Linac3&5 and K4 Linac4&6,
the screens' `n_bits`, `gain`, `orientation`, `filter`, and DYG1's, DYG5's and EYG1's camera calibrations (EYG1 0.1048
mm per pixel, where the 2026-11-19 data has DYG6's 0.1249). The copy before (2026-11-30) was of files dated
2026-11-20. The virtual accelerator (`../ioc.py`, `YAML_DIR`) serves their PVs, so it does not need awa_tools installed.
To serve another copy (e.g. a newer awa_tools'): `awa-virtual-accelerator DATA --yaml-dir <awa_tools>/awa_tools/db/package_data/yaml`.
