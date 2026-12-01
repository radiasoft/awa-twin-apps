# The twin's calibrations

Each JSON file is a calibration of the AWA twin fitted to recorded data, with its provenance; the twin viewer and the
virtual accelerator read `trim_calibration_12_tied.json` by default (`fit.load()`). It replaces eleven earlier fits made
with a retired per-trim module.

| File | Fit | Data |
|---|---|---|
| [`trim_calibration_12_tied.json`](trim_calibration_12_tied.json) | `fitting/calibrate.py --tied`: one kick per ampere per trim type (short 0.269 +- 0.002, long 0.636 +- 0.015 T mm/A), the hints' signs (DT6 x, y and DT8 x reversed), a centroid model through the linacs' field map from 0.55 m, a steady steering kick at each trim (0.39 T mm at most), the screens' offsets (1 mm at most), a launch per run (the 21:51-22:22 series one), least squares | the repaired `example-data2` (stale settings fixed by `utils/fix_data.py`, ambiguous steps left out), 247 trusted steps on YAG1-YAG5 (positions in the beam's frame: each camera's quarter turn and small angle taken back, `synthetic_camera.CAMERAS`; positions and trust with the frame's level taken off, `preprocess.POSITIONED`), YAG1 at 3.0099 m (AWA's), the gun at its fitted phase (8.32 MeV at 0.55 m), rms 1.04 mm |

## `trim_calibration_12_tied.json`: one kick per ampere per trim type (2026-11-29, refitted 2026-12-01 three times)

Made by `awa-calibrate-trims DATA OUT --tied` (`awa_twin_apps/fitting/calibrate.py`) on `example-data2` after
`utils/fix_data.py` repaired the stale steps (62 set to the setting their frame shows, 18 ambiguous marked untrusted and
left out). The model (`fitting/trims.py`) tracks each step's beam centroid from 0.55 m (past the gun's solenoids) to
its screen: the linacs through their field map (each on or off by the step's LLRF readbacks, or by the hints where they
were not logged: before about 21:43 every klystron read 0-7, `llrf_not_logged`), the linac solenoids' slices, zone 2's
quads, each trim a kick at its centre plus its steady steering. Its responses agree with RF-Track's within 0.4-3.7% for every trim and screen
(a check of 2026-11-29). Fitted: one kick per ampere for each trim type (`hints.yaml`'s `trim_types`), each
plane's sign the hints' (`trim_signs`), each trim's steady steering (a constant kick, x and y), each screen's offset,
and the beam's launch (x, y, x', y' at 0.55 m) per run, the late series 21:51-22:22 sharing one (`launch_groups`);
priors hold the short type within 50% of 0.27 T mm/A, the steering within 0.3 T mm, the offsets within 1 mm, the
launches within 2 mm and 2 mrad. The file's `per_a` is each trim plane's kick per ampere (its
type's fitted kick, with its sign, the planes the data does not move too: DT2 and DT4 the short's, DT7 the long's), `per_a_sigma` its standard error (from the
Jacobian, the misses taken as random: realistic errors are larger, the misses being partly each run's), `types` the two
factors, `steering_T_mm` each trim plane's steady kick (in the twin's knob's units, added to every step's), `offsets_mm`
the screens', `launch` each run's (and `launch_kicks`, the same as DT1 and DT2 kicks, which the twin takes).

| | Tied (this file) | Ten gains, one per trim plane |
|---|---|---|
| rms, all 247 steps [mm] | 1.04 (1.05 at 8.70 MeV, 1.11 with YAG1 at 2.900 m) | 1.11 |
| YAG1 / YAG2 / YAG3 / YAG4 / YAG5 | 1.45 / 0.75 / 0.51 / 0.54 / 1.27 | 1.54 / 0.84 / 0.44 / 0.56 / 1.27 |
| short trims [T mm/A] | 0.269 +- 0.002 | DT1 0.283 / 0.278, DT5 0.251 / 0.243, DT3 0.15-0.18 +- 0.05, DT6 -0.31 / -0.28 +- 0.08 |
| long trim (DT8) [T mm/A] | 0.636 +- 0.015 | -0.652 / 0.638 |

Positions (2026-11-29, refitted): in the beam's frame, each camera's small angle taken back (DYG1 1.0, DYG2 1.9, DYG3
-2.2 deg: the trim scans and the screen holder's strip combined, `synthetic_camera.CAMERAS`), as the viewers' beam
frame shows them. Against the camera's frame (the quarter turns only): YAG3 0.61 -> 0.57 mm, the rest within 0.01; the
factors unchanged (0.2786, 0.642). YAG3 fits as well at DYG3's -5.0 deg (the trims' alone) as at -2.2, and worse at 0.
(The ten-gain column is an earlier fit, in the camera's frame, YAG1 at 2.900 m.)

Positions and trust (2026-11-30, refitted, this file): the steps are measured once by `awa-preprocess` (`preprocess.py`).
A step's position and trust are its shots' cores and stack with only the frame's level taken off and the hot and dead
pixels fixed (`POSITIONED`); the images, Gaussian fit and sizes use the dataset's beam-away background (`MEASURED`).
Positions from the beam-away background fitted worse (YAG2 1.29 mm before its footprint fix, YAG3 0.66-0.71): it held a
beam that sat still (DYG2's lobe, DYG3's halo) and, before a fix, the frame's level over the whole camera (87 counts on
DYG3, the screen's 150), which moved the centroids; trust judged on it dropped 6 steps near the screen's edge (its fit
widens them past the `edge` test: DYG2 20:17 step 2, 20:34 step 5, four of the prep-data trim scans), a 241-step fit of
1.106 mm and 0.2805 T mm/A. Against the fit before (247 steps, no pixel fix): the same within 0.01 mm and 0.0001 T mm/A
(the pixel fix moves positions by 0.002 mm).

Steering in place of offsets (2026-12-01, refitted, this file): with offsets held within 5 mm and no steering, the
offsets came to YAG1 (-0.7, -0.6), YAG2 (-3.3, -2.7), YAG3 (2.8, -5.6), YAG4 (9.9, -0.5), YAG5 (9.9, -7.3) mm. The
cameras do not explain them: each file's screen centre agrees with the frames' own within 0.5-1.4 mm (the screen's edge
on DYG1-DYG3, DYG4's holder ring, DYG5's grid). The data cannot tell a screen's offset from a constant kick upstream:
four kicks (DT3, DT5, DT6, DT8) with every offset 0 fit exactly as well (1.040 mm, the same gains). So the offsets were
the beam's orbit, which the model did not have, the twin's beam 10 mm from where the camera saw it on YAG4 and YAG5
(-18.5 mm on YAG5 for a step the camera saw at -9.3): with apertures the twin would lose beam where the machine does
not. Now the offsets are held within 1 mm (the cameras' agreement) and a steady kick at each trim within 0.3 T mm (the
earth's field, 50 uT, over 2-8 m is 0.1-0.4 T mm; misaligned magnets or cavities, or unlogged currents, alike): the fit
is the same, 1.040 mm, the gains 0.2695 and 0.6358, the offsets 0.1-1.0 mm, the steering 0.01-0.39 T mm (under 1.5 A
of a trim's current), and the late series' launch x 0.85, y 0.70 mm, x' 0.16, y' -0.10 mrad (it was -2.2, 2.4 mm, 1.2,
-0.9 mrad). Which trims the steering sits at is the smallest set that fits, not measured: a run with every trim at zero
(and logged), on DYG1-DYG5, would say where the beam goes with none (asked of AWA). Held within 0.1 T mm the fit is
1.043 mm, the offsets up to 2.2 mm.

YAG1's position (2026-12-01, refitted, this file): AWA confirmed DYG1 at 3.0099 m (awa_tools' YAML and the data's
files); the twin's lattice (AWA's RF-Track lattice) had 2.900 m. At 3.0099 the fit is 1.053 mm rms against 1.114,
better on YAG1 (1.46 against 1.56 mm) and on YAG2 and YAG3, which share its runs' launch; the short trims' kick per
ampere 0.2747 against 0.2786, the long's unchanged (0.6415), their ratio 2.34 against 2.30.

The gun's phase (2026-12-01, refitted, this file): the model's energy at 0.55 m (`trims.HANDOVER_MEV`) is the twin's
with the gun at its fitted phase, 21.2 deg before its crest (`hints.yaml` `gun_phase`), 8.316 MeV, where it was OPAL's
near the crest, 8.703. The fit is 1.040 mm rms against 1.053; the short trims' kick per ampere 0.2692 against 0.2747,
the long's 0.6360 against 0.6415 (each about the energy's 4% less beam rigidity, less the launch's share), their ratio
2.36 against 2.34.

Why tied: the trims are two types of one design (awa_tools' `short_trim`, `long_trim`; 1.5 and 3.38 inches long), and
the long type's kick per ampere is 2.36 +- 0.06 times the short's, the lengths' 2.25 (`hints.yaml`, the physics under
`trim_types`: about 7.1 mT/A times a trim's length); two numbers and the signs fit as well as ten gains, the ten tracking
the weakly moved trims' noise (DT3 and DT6 have 0.5 A of range). Open: DT5 may be about 10% weaker than DT1 (2 sigma;
YAG3, DT5's screen, fits 0.17 mm worse tied); DT6's reversal rests on two 4-step runs (asked of
AWA).
