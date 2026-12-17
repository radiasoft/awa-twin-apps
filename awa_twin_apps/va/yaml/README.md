# awa_tools' YAML, copied

`Zone1.yaml` and `Zone2.yaml` are awa_tools' device lists (`awa_tools/db/package_data/yaml/`), copied 2026-12-16 from
awa_tools 45cf94e ("update yaml files with correct positions and e-length"), byte for byte: the positions of AWA's
beamline sheet, the trims' and linac solenoids' `l_eff` (0.0381, 0.085852; 0.187, 0.159 m), the linacs' klystrons
without a position, and a zone 2 slit (`masks`, no PVs). The copy before, of 2026-12-07 (awa_tools 0.1.0, not a git
checkout), had the
cavities' phase PVs the setpoints (`PhSet`), K1's feedback enable (`phase_fbenb`), K3 feeding Linac3&5 and K4 Linac4&6,
the screens' `n_bits`, `gain`, `orientation`, `filter`, and DYG1's, DYG5's and EYG1's camera calibrations (EYG1 0.1048
mm per pixel, where the 2026-11-19 data has DYG6's 0.1249), all kept. The one before (2026-11-30) was of files dated
2026-11-20. The virtual accelerator (`../ioc.py`, `YAML_DIR`) serves their PVs, so it does not need awa_tools installed.
To serve another copy (e.g. a newer awa_tools'): `awa-virtual-accelerator DATA --yaml-dir <awa_tools>/awa_tools/db/package_data/yaml`.
