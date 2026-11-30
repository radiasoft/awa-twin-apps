# The twin's calibrations

Each JSON file is a calibration of the AWA twin fitted to recorded data, with its provenance; the twin viewer and the
virtual accelerator read `trim_calibration_12_tied.json` by default (`fit.load()`). It replaces eleven earlier fits made
with a retired per-trim module.

| File | Fit | Data |
|---|---|---|
| [`trim_calibration_12_tied.json`](trim_calibration_12_tied.json) | `fitting/calibrate.py --tied`: one kick per ampere per trim type (short 0.279 +- 0.002, long 0.642 +- 0.016 T mm/A), the hints' signs (DT6 x, y and DT8 x reversed), a centroid model through the linacs' field map from 0.55 m, a launch per run (the 21:51-22:22 series one), least squares | the repaired `example-data2` (stale settings fixed by `utils/fix_data.py`, ambiguous steps left out), 247 trusted steps on YAG1-YAG5 (positions in the beam's frame: each camera's quarter turn and small angle taken back, `synthetic_camera.CAMERAS`; positions and trust with the frame's level taken off, `preprocess.POSITIONED`), rms 1.11 mm |

## `trim_calibration_12_tied.json`: one kick per ampere per trim type (2026-11-29)

Made by `awa-calibrate-trims DATA OUT --tied` (`awa_twin_apps/fitting/calibrate.py`) on `example-data2` after
`utils/fix_data.py` repaired the stale steps (62 set to the setting their frame shows, 18 ambiguous marked untrusted and
left out). The model (`fitting/trims.py`) tracks each step's beam centroid from 0.55 m (past the gun's solenoids) to
its screen: the linacs through their field map (each on or off by the step's LLRF readbacks, or by the hints where they
were not logged: before about 21:43 every klystron read 0-7, `llrf_not_logged`), the linac solenoids' slices, zone 2's
quads, each trim a kick at its centre. Its responses agree with RF-Track's within 0.4-3.7% for every trim and screen
(a check of 2026-11-29). Fitted: one kick per ampere for each trim type (`hints.yaml`'s `trim_types`), each
plane's sign the hints' (`trim_signs`), each screen's offset, and the beam's launch (x, y, x', y' at 0.55 m) per run,
the late series 21:51-22:22 sharing one (`launch_groups`); priors hold the short type within 50% of 0.27 T mm/A, the
offsets within 5 mm, the launches within 2 mm and 2 mrad. The file's `per_a` is each trim plane's kick per ampere (its
type's, with its sign; the planes the data does not move keep their type's), `per_a_sigma` its standard error (from the
Jacobian, the misses taken as random: realistic errors are larger, the misses being partly each run's), `types` the two
factors, `offsets_mm` the screens', `launch` each run's.

| | Tied (this file) | Ten gains, one per trim plane |
|---|---|---|
| rms, all 247 steps [mm] | 1.11 | 1.11 |
| YAG1 / YAG2 / YAG3 / YAG4 / YAG5 | 1.56 / 0.80 / 0.57 / 0.55 / 1.27 | 1.54 / 0.84 / 0.44 / 0.56 / 1.27 |
| short trims [T mm/A] | 0.279 +- 0.002 | DT1 0.283 / 0.278, DT5 0.251 / 0.243, DT3 0.15-0.18 +- 0.05, DT6 -0.31 / -0.28 +- 0.08 |
| long trim (DT8) [T mm/A] | 0.642 +- 0.016 | -0.652 / 0.638 |

Positions (2026-11-29, refitted): in the beam's frame, each camera's small angle taken back (DYG1 1.0, DYG2 1.9, DYG3
-2.2 deg: the trim scans and the screen holder's strip combined, `synthetic_camera.CAMERAS`), as the viewers' beam
frame shows them. Against the camera's frame (the quarter turns only): YAG3 0.61 -> 0.57 mm, the rest within 0.01; the
factors unchanged (0.2786, 0.642). YAG3 fits as well at DYG3's -5.0 deg (the trims' alone) as at -2.2, and worse at 0.
(The ten-gain column is the fit before, in the camera's frame.)

Positions and trust (2026-11-30, refitted, this file): the steps are measured once by `awa-preprocess` (`preprocess.py`).
A step's position and trust are its shots' cores and stack with only the frame's level taken off and the hot and dead
pixels fixed (`POSITIONED`); the images, Gaussian fit and sizes use the dataset's beam-away background (`MEASURED`).
Positions from the beam-away background fitted worse (YAG2 1.29 mm before its footprint fix, YAG3 0.66-0.71): it held a
beam that sat still (DYG2's lobe, DYG3's halo) and, before a fix, the frame's level over the whole camera (87 counts on
DYG3, the screen's 150), which moved the centroids; trust judged on it dropped 6 steps near the screen's edge (its fit
widens them past the `edge` test: DYG2 20:17 step 2, 20:34 step 5, four of the prep-data trim scans), a 241-step fit of
1.106 mm and 0.2805 T mm/A. Against the fit before (247 steps, no pixel fix): the same within 0.01 mm and 0.0001 T mm/A
(the pixel fix moves positions by 0.002 mm).

Why tied: the trims are two types of one design (awa_tools' `short_trim`, `long_trim`; 1.5 and 3.38 inches long), and
the long type's kick per ampere is 2.30 +- 0.06 times the short's, the lengths' 2.25 (`hints.yaml`, the physics under
`trim_types`: about 7.3 G/A times a trim's length); two numbers and the signs fit as well as ten gains, the ten tracking
the weakly moved trims' noise (DT3 and DT6 have 0.5 A of range). Open: DT5 may be about 10% weaker than DT1 (2 sigma;
YAG3, DT5's screen, fits 0.17 mm worse tied); DT6's reversal rests on two 4-step runs (asked of
AWA).
