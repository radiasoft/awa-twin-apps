# The twin's calibrations

Each JSON file is a calibration of the AWA twin fitted to recorded data, with its provenance; the twin viewer and the
virtual accelerator read `trim_calibration_18_source.json` by default (`fit.load()`). Calibration 12 replaced eleven
earlier fits made with a retired per-trim module; 13 replaces its launches with the source (the laser and the gun); 14 is
13 without a bad step; 15 is 14 with the gun's solenoids on in the early centering runs; 16 is 15 with the gun's tilt
from the beam's shape (`size_fit_gun_tilt.json`); 17 is 16 with the gun's tilt at 0 and DT2's steering held at 0;
18 is the first fitted to the 2026-12-03 data, the gun at 50 deg past its zero crossing and DYG5 upright; 19 is the
2026-11-19 data's on the same hints, for running that day (the default, 18, has no launch for its runs).

The data: `example-data2` (2026-11-19) and `example-data3` (2026-12-03) below are now
`awa-data/2026_11_19_CenteringAndDataCollection` and `awa-data/2026_12_03_BAX_Centering_and_Phase` (2026-12-08; the
calibrations' `data` keep the paths they were made from).

| File | Fit | Data |
|---|---|---|
| [`trim_calibration_19_source.json`](trim_calibration_19_source.json) | as 18 (`--tied`, DT2's steering held, the gun's tilt 0), on the hints of 2026-12-08 (18's, and DQ2 reversed); short 0.274 +- 0.002, long 0.643 +- 0.015 T mm/A, the screens' offsets within 0.9 mm, a launch for each of its 12 runs: for the 2026-11-19 data (`--fit` it there) | `awa-data/2026_11_19_CenteringAndDataCollection` (2026-11-19), 246 steps, rms 1.05 mm (YAG1-YAG5 1.04, 1.16, 0.53, 0.55, 1.27) |
| [`trim_calibration_18_source.json`](trim_calibration_18_source.json) | as 17 (`--tied`, DT2's steering held, the gun's tilt 0), on the hints of 2026-12-07 (below): the gun 50 deg past its zero crossing, DYG5 upright, DT7's planes swapped, zone 2's and DT2's x signs, DT9, DT10 and DT12 in the model, a launch per run; short 0.238 +- 0.003, long 0.652 +- 0.016 T mm/A | `example-data3` (2026-12-03), 405 steps (less solenoid scans' and those with a quad on before their screen), rms 1.66 mm (1.14 without the 4 BAX steps) |
| [`trim_calibration_17_source.json`](trim_calibration_17_source.json) | as 16, the gun's tilt at 0 (`calibrate.py`'s default now) and DT2's steering held at 0 (`hints.yaml` `steering_held`, the default `--hold-steering`); the twin on the round laser spot, the gun's solenoids 1.018 | as 12, 246 steps, rms 0.856 mm |
| [`trim_calibration_16_source.json`](trim_calibration_16_source.json) | as 15, the gun's tilt held at the size fit's (`--gun -0.011 -0.011`: pitch and yaw -0.011 mrad, about none), only the laser's offsets fitted for the source | as 12, 246 steps, rms 0.856 mm |
| [`size_fit_gun_tilt.json`](size_fit_gun_tilt.json) | `fitting/sizes.py --code hybrid --measure core --tilt --free gun_pitch gun_yaw --evals 40`: the gun's tilt alone, the rest at the twin's (the 2026-12-01 size fit's) | the cores' sigmas and correlations of the 21:51-22:22 series on YAG1, YAG3, YAG5 (99 steps), 0.60 sigma rms |
| [`trim_calibration_15_source.json`](trim_calibration_15_source.json) | as 14, the centering runs of 20:17-21:21 with the gun's solenoids on and 2 nC (`hints.yaml` `state_not_logged`; they were carried as off): one source response for every run; the gun's tilt pitch -0.20, yaw -0.03 mrad, the laser's offsets up to 1.4 mm from the center | as 12, 246 steps, rms 0.856 mm |
| [`trim_calibration_14_source.json`](trim_calibration_14_source.json) | as 13, without centering DYG1 21:21's second step (marked untrusted): short 0.2704 +- 0.0015, long 0.636 +- 0.012 T mm/A, the gun's tilt pitch -0.10, yaw -0.03 mrad, the laser's offsets 0.0-0.77 mm | as 12, 246 steps, rms 0.855 mm |
| [`trim_calibration_13_source.json`](trim_calibration_13_source.json) | as 12, the launches made from the source in their place: the laser's offset on the cathode per run (0.0-0.75 mm, one run 2.1 mm) and one tilt of the gun about the cathode (pitch -0.05, yaw -0.29 mrad), through the twin's response at each run's gun solenoids (`fitting/source.py`); 26 parameters for the 48 launches | as 12, rms 1.04 mm |
| [`trim_calibration_12_tied.json`](trim_calibration_12_tied.json) | `fitting/calibrate.py --tied`: one kick per ampere per trim type (short 0.269 +- 0.002, long 0.636 +- 0.015 T mm/A), the hints' signs (DT6 x, y and DT8 x reversed), a centroid model through the linacs' field map from 0.55 m, a steady steering kick at each trim (0.39 T mm at most), the screens' offsets (1 mm at most), a launch per run (the 21:51-22:22 series one), least squares | the repaired `example-data2` (stale settings fixed by `utils/fix_data.py`, ambiguous steps left out), 247 trusted steps on YAG1-YAG5 (positions in the beam's frame: each camera's quarter turn and small angle taken back, `synthetic_camera.CAMERAS`; positions and trust with the frame's level taken off, `preprocess.POSITIONED`), YAG1 at 3.0099 m (AWA's), the gun at its fitted phase (8.32 MeV at 0.55 m), rms 1.04 mm |

## `trim_calibration_18_source.json`: the 2026-12-03 data (2026-12-07)

Made by `awa-calibrate-trims DATA OUT --tied` on `example-data3` (2026-12-03), the day taken as the reference: AWA's
gun phase rule (50 deg past the zero crossing, `hints.yaml` `gun_phase`), every trim scanned on every screen it reaches.
What the day's data changed first (`hints.yaml`, `fitting/`):

- **DYG5 is upright** (was 180): every zone 1 trim scanned on both DYG4 and DYG5 moves the beam the same way on both.
- **DT7's planes are swapped** (XCZ2001 drives its y), as DT8's; **zone 2's signs** from each scan on DYG5 (DT8 y, DT9 x,
  DT10 x, DT12 y reversed; DT8 x no longer); **DT2's x is reversed** (first scanned: -0.211 +- 0.008 T mm/A free).
- **DT9, DT10 and DT12 are in the model** (`trims.TRIMS`): they are before YAG5 and the day moves them.
- **A scan puts its trim back** (`hints.yaml` `restored_scans`, `steps.load()`): awa_tools' scans GUI restores the
  scanned device when it ends; carried as left, later files' unlogged trims were wrong by up to 1 A.
- **A launch per run** (no 2026-12-03 launch groups): a file logs only its own trim, and the others moved between files
  unlogged (YAG5's center moved 12 mm at 21:03); each file's launch takes its unknown steering, so the fit is of the
  slopes within the files. The launches' laser offsets (4.7, 3.3 mm rms, up to 19 mm) are not the laser's.
- **No step with a quad on before its screen** (`calibrate.steady()`, `QUAD_K1_OFF`): the model has no quads' offsets
  (the quad scans and DQ5 at 15 in the 20:48 centering steps missed by 4-10 mm).

| | 18 (12-03) | joint (11-19 and 12-03) | 11-19 at 50 deg | 17 (11-19, the gun at 27.3) |
|---|---|---|---|---|
| steps | 405 | 651 | 246 | 246 |
| short, long [T mm/A] | 0.238, 0.652 | 0.249, 0.660 | 0.274, 0.641 | 0.270, 0.636 |
| rms [mm]: all | 1.66 (1.14 less BAX) | 11-19 1.30, 12-03 1.66 | 1.05 | 0.86 |
| YAG1-YAG5 | 3.19, 0.79, 0.63, 0.70, 1.66 | 11-19 1.55, 1.29, 0.50, 1.00, 1.32 | 1.04, 1.16, 0.53, 0.56, 1.27 | 0.99, 0.76, 0.52, 0.55, 1.27 |

Open: **the short trims' kick per ampere is 13% lower on 2026-12-03** than on 2026-11-19 (0.238 against 0.274 at the
same gun phase); the long trims' agree within 2-3%. Fitted jointly, each screen's mean miss is within 0.7 mm on both
days (no per-day screen offsets needed), but 11-19's rms grows from 1.05 to 1.30 mm. Likely the beam's energy at the
short trims (DT1 and DT2 see only the gun's): a 13% stiffer beam on 2026-12-03, the twin's fields nominal; the gun's
phase alone is 4%. To settle with AWA's LLRF calibration. YAG1's 3.19 mm is the 4 BAX steps (12 mm each: the beam where
DT1's y at about -1 A puts it, not logged). YCZ1006 on DYG5 misses by 5 mm (DT6's y fits small, -0.11 free).

## `trim_calibration_19_source.json`: the 2026-11-19 data on today's hints (2026-12-08)

Made by `awa-calibrate-trims ~/save/twain/awa-data/2026_11_19_CenteringAndDataCollection OUT --tied`: calibration 17's
data on 18's hints, so the twin (the gun at 50 deg, DYG5 upright, DT7 swapped, zone 2's signs, DQ2 reversed) runs that
day with its own launches and kicks. 17 fitted it better (0.86 mm) but with the gun at 27.3 deg and the hints before
2026-12-03, which the twin no longer runs. Run that day with it:

```bash
awa-twin-viewer ~/save/twain/awa-data/2026_11_19_CenteringAndDataCollection --port 8010 \
    --fit awa_twin_apps/fits/trim_calibration_19_source.json
```

Both days together (not installed; `awa-calibrate-trims DATA... --tied --per-day short`, 2026-12-08): the short trims'
kick per ampere is one per day, 0.2625 +- 0.003 on 2026-11-19 and 0.2378 +- 0.003 on 2026-12-03 (10% apart), the long
shared (0.658); 11-19 1.18 mm rms, 12-03 1.81 (1.66 alone), all 1.60 (1.64 with one short gain). The screens' offsets
reach 2.6 mm (YAG2) and 2.2 mm (YAG5) in x: something else (the screens' centres or the orbit) changed between the days
too. Next: per-day offsets or steering.

### The steering and the magnets' offsets (2026-12-08; nothing installed)

**The steering is a real deflection, not the screens.** Calibration 18 with every trim's steering held at 0 fits about
as well (1.72 mm rms with the screens' offsets held within 1 mm, 1.68 within 3), but only with the screens' offsets
growing down the line: YAG2 2-3 mm, YAG4 6-8, YAG5 16-20 mm, where the cameras' centres agree with the screens' edges
within about 1 mm. Something deflects the beam upstream; the steering stands in for it (kept).

**The magnets' offsets** (`awa-calibrate-trims --misalign`, `trims.MISALIGNABLE`: the linac solenoids, the linacs,
zone 2's quads; each an x, y offset the beam goes through, `calibrate.MISALIGN_PRIOR_MM`). An offset and the steering
upstream of it act alike (the data see the beam's place in the element, not the element's): one of them must be held.

- With all steering held, the offsets do not replace it: the screens still need 5-11 mm (2.52 mm rms). With the
  steering free, the linacs' offsets go to 0 and the solenoids' (SolL2, SolL4) stay at their prior (+-1.8-2 mm): the
  SLZ scans (3-4 steps each, a launch per file) do not measure them.
- **DQ2's polarity is reversed** (`hints.yaml` `quad_signs`, `pv_map.quad_k1()`): on the quad scans against the twin,
  DQ2 alone moves the beam the other way in both planes (x +4.0 mm against -11.0, y -16.9 against +1.9); its
  neighbours agree. Fitted as logged, DQ1-DQ3's y offsets alternated (-5, +6, -4 mm).
- With DQ2 reversed, the trims held at calibration 18's, the quads' offsets fitted (a 5 mm prior): six of the seven
  quad scans fit to 0.3-0.65 mm (from 3.5 mm rms), the screens' offsets within 1.7 mm. The offsets: DQ1-DQ3 +7, -12 mm
  (+-2.5, alike within 1 mm), DQ4, DQ6, DQ7 +4, 0 (+-1.2-1.7), DQ5 +8.9, -2.2. A quad's kick is its K1 times the
  beam's offset in it, so a scan measures their product: 12 mm is the beam's path through DQ1-DQ3, or their K1 is
  larger than `pv_map.QUAD_K1_PER_UNIT` (provisional) has it (2.5 times would make it 5 mm). The common +4 to +9 mm in x
  is likely the beam's path. QDZ2005's scan misses by 5.5 mm whatever the prior (DQ5 read K1 15 in the 20:48 centering
  steps).
- Not to install until the quads' gradient per ampere is known; a second scan of a quad with the beam steered elsewhere
  would separate its K1 from the beam's offset in it.

## `trim_calibration_17_source.json`: DT2's steering held at 0 (2026-12-03)

Made by `awa-calibrate-trims DATA OUT --tied` after `hints.yaml` gained `steering_held` ([DT2]) and the command's gun
tilt default became 0 (no fit has found one). DT2 was never powered in the data, so its steering cannot be told from
DT1's, DT3's and the source's: with it free (the same fit, `--hold-steering` with no trims) and held the rms is 0.8556
mm either way, every screen within 0.001 mm. Its +0.076, -0.075 T mm goes to DT1 and DT3, and YAG1's and YAG2's
offsets move 0.06 mm:

| | DT1 x, y [T mm] | DT2 | DT3 | YAG1 offset [mm] | YAG2 offset |
|---|---|---|---|---|---|
| DT2 free | -0.039, +0.015 | +0.076, -0.075 | +0.001, -0.116 | +0.18, +0.08 | -0.12, +0.20 |
| 17, DT2 held | -0.004, -0.020 | 0, 0 | +0.056, -0.171 | +0.24, +0.14 | -0.18, +0.15 |

The rest is 16's within 0.02 T mm and 0.01 mm (DT4 and DT5 0.01-0.02 T mm), the kicks per ampere 0.2704 (short) and
0.636 (long) T mm/A, the laser's offsets within 0.01 mm.

## `trim_calibration_16_source.json`: the gun's tilt from the beam's shape (2026-12-02)

The beam's centroids cannot tell the gun's tilt from the steering at DT1 and DT2: 15 put it at pitch -0.20 mrad where
the priors made it cheapest, and holding it at any value within a few tenths of a mrad fits as well (16 against 15:
the same rms to 0.0001 mm, the laser's offsets within 0.01 mm). Its shape can: the twin's round beam becomes an oval
through a tilted gun, about 1.2-1.3 to 1 at 0.2 mrad, leaning +30 deg on every screen for a pitch (either sign) and
-65 for a yaw. At 15's pitch the twin viewer's beam leaned the other way from the camera's (YAG2 22:04 step 2: +34 deg
against -68, the cores over half the peak). `size_fit_gun_tilt.json` fits the gun's pitch and yaw (`sizes.py`'s new
`gun_pitch`, `gun_yaw`, mrad about 0, prior 1 mrad) to the cores' sigmas and correlations of the late series, through
the same synthetic camera and measure as the data:

| the gun's tilt [mrad] | YAG1 core x / y [mm], rho | YAG3 | YAG5 | cost |
|---|---|---|---|---|
| the camera's | 1.79 / 1.83, +0.07 | 1.12 / 1.55, -0.05 | 1.99 / 2.17, -0.08 | |
| none | 1.51 / 1.56, -0.03 | 1.38 / 1.36, -0.03 | 1.97 / 1.97, -0.01 | 11.4 |
| yaw 0.2 | 1.11 / 1.25, -0.23 | 1.06 / 1.65, -0.28 | 1.42 / 2.50, -0.15 | 82 |
| pitch 0.2 | 1.23 / 1.06, +0.18 | 1.64 / 1.22, +0.44 | 2.32 / 1.77, +0.45 | 242 |
| fitted, pitch -0.011, yaw -0.011 | 1.53 / 1.55, +0.04 | 1.36 / 1.37, -0.04 | 1.90 / 1.93, -0.03 | 7.2 |

So the gun is not tilted by as much as 0.05 mrad (the fit's cost is noisy at 2000 particles, 7-11 about its best;
not converged in 40 evaluations, but every point past the 25th is within 0.021 mrad of none). The camera's beam is stretched
but nearly upright (rho -0.08 to +0.07); a yaw would stretch YAG3 as the camera's (0.72) but lean every screen's beam
-0.15 to -0.28 and shrink YAG1's. YAG3's vertical stretch (1.12 by 1.55, the twin round) is left: not a gun tilt; a
laser spot taller than wide, or a skew or astigmatic focusing downstream, to look at.

16 holds the tilt there (`calibrate.py --gun`), so only the laser's offsets are the source's parameters. Its laser
offsets, steering and screens' offsets are 15's within 0.01 mm and 0.003 T mm; rms 0.856 mm.

## `trim_calibration_15_source.json`: the early centering runs' gun solenoids on (2026-12-02)

Made as 14 after `hints.yaml` gained `state_not_logged`. The five centering runs of 20:17-21:21 log only the trims they
move: their gun solenoids were carried from 13:34, when they were off, and their ICT read 0 (their LLRF too,
`llrf_not_logged`). They were on: at centering DYG1 20:41 step 2 the full twin's beam on YAG1 is 10.7 mm rms with them
off, 1.4 mm at AWA_prep_data's setting (21:24, 552 and 399 A logged), the camera's 3.7 by 4.3 mm, and the fully logged
21:51 run, at that setting, is 1.46 mm in the twin and 2.7 by 2.9 on the camera. So those steps take that setting and
2 nC (the late runs' ICT, 1.9-2.2 nC), as the fit's steps (`fitting/steps.py`) and the twin viewer (`_hinted()`, with
the LLRF hint the fit already took) both do now. The fit's only use of them is each run's source response, which is now
the one setting's for every run.

| | 15 (this file) | 14 |
|---|---|---|
| source responses | one (the solenoids on) | two (on, and off for 20:17-21:21) |
| rms, all / YAG1 [mm] | 0.856 / 0.99 | 0.855 / 0.99 |
| short / long trims [T mm/A] | 0.2704 / 0.6358 | the same |
| the gun's tilt, pitch / yaw [mrad] | -0.20 / -0.03 | -0.10 / -0.03 |
| the 20:17-21:21 runs' laser offsets, from the center [mm] | 0.4-1.4 (x -1.06 to 1.03, y -0.60 to 0.84) | 0.04-0.6 |

The fit is the same: a run's laser offset has as much freedom either way; what changes is what it means, the
solenoids now turning the early runs' offsets as they turn the later ones'. The screens' offsets and the steering are
14's within 0.004 mm and 0.002 T mm; the other runs' laser offsets within 0.04 mm. The setting is the one logged
nearest after, not a measurement (asked of AWA).

## `trim_calibration_14_source.json`: 13 without a bad step (2026-12-02)

Made as 13 after `utils/fix_data.py --untrusted` marked the second step of `centering_DYG1_20261119_212043`
(entry `0001_20261119_212113`, YAG1) untrusted. Its beam moved against DT1's kick: DT1 x at -0.441 A (y 0.161) moved it
7.0 mm to -x, where DT1's response at YAG1 moves it 6.9 mm to +x (-15.8 mm/A from the 26-step DYG1 scan at 20:41, fit
within 0.2 mm, and run 211936 a minute before, 8.5 mm for 9.6 predicted). The frame shows the spot where it was
measured; its setpoint and readback agree (-0.441, -0.374 A, every step's +0.067 A apart); no earlier setting put the
beam there; and nothing logged explains a turn of the kick: the gun's solenoids are upstream of DT1, and SolL1, between
DT1 and YAG1, reads 3.4-3.8 A whenever it is logged. The centering runs log only the trims they move: the solenoids,
DT2 and the rest are carried from 13:34 (AWA to ask what changed at 21:21). That one step had made most of 13's gun
tilt and its 2.1 mm laser offset, and 0.45 mm of YAG1's rms.

| | 14 (this file) | 13 |
|---|---|---|
| steps | 246 | 247 |
| rms, all [mm] | 0.855 | 1.040 |
| YAG1 / YAG2 / YAG3 / YAG4 / YAG5 | 0.99 / 0.76 / 0.52 / 0.55 / 1.27 | 1.44 / 0.75 / 0.51 / 0.55 / 1.27 |
| short / long trims [T mm/A] | 0.2704 +- 0.0015 / 0.6358 +- 0.0120 | 0.2695 +- 0.0018 / 0.6358 +- 0.0145 |
| the gun's tilt, pitch / yaw [mrad] | -0.10 / -0.03 | -0.05 / -0.29 |
| centering DYG1 21:20's laser offset [mm] | -0.05, -0.56 | -1.96, -0.83 |

The other centering runs with the gun's solenoids off (before 21:40) take the gun's tilt with it: their laser
offsets move 0.39-0.43 mm in x (and up to 0.06 in y); the rest within 0.03 mm. The screens' offsets and the steering
are 13's within 0.005 mm and 0.004 T mm. The file's fields are 13's.

## `trim_calibration_13_source.json`: the launch from the laser and the gun (2026-12-02)

Made by `awa-calibrate-trims DATA OUT --tied` on the data of 12. The fit is 12's in every other part (the gains, the
steering, the offsets and their priors). Its launches, the beam's x, y, x', y' at 0.55 m for each run (48 numbers,
which the twin, starting at the cathode, took as kicks at DT1 and DT2, `launch_kicks`), are made instead from what is
upstream of 0.55 m: the laser's offset on the cathode for each run (x, y) and one tilt of the gun about the cathode for
all of them (pitch, yaw), 26 numbers, held within 2 mm and 2 mrad. A run's launch is its response matrix times them
(`fitting/source.py`: the twin's central differences, 0.5 mm and 1 mrad, at the run's gun solenoids, linear within 2%;
two settings in this data: the centering runs before 21:40 had SolBF and SolM off, -0.26 and 4.0 A, the rest 562 and
406 A, where the solenoids turn a laser offset in x mostly into y). The twin takes them as its knobs `laser_x_mm`,
`laser_y_mm`, `gun_pitch_mrad` and `gun_yaw_mrad` (`twin.LASER_OFFSET_KNOBS`, `GUN_TILT_KNOBS`; a tilt builds zone 1
again), the file's `source` (`gun_mrad`, `laser_mm` per run, and each run's `response`); it has no `launch_kicks`.

| | 13, the source (this file) | 12, a launch per run |
|---|---|---|
| fitted for the beam upstream of 0.55 m | 2 per run and 2 for all: 26 | 4 per run: 48 |
| rms, all 247 steps [mm] | 1.0398 | 1.0400 |
| YAG1 / YAG2 / YAG3 / YAG4 / YAG5 | 1.44 / 0.75 / 0.51 / 0.55 / 1.27 | 1.44 / 0.75 / 0.51 / 0.55 / 1.27 |
| short / long trims [T mm/A] | 0.2695 +- 0.0018 / 0.6358 +- 0.0145 | the same |
| the twin's beam at a step of each run and screen, 15 steps (1000 particles), rms miss [mm] | 1.99 | 1.90 (its launch kicks) |

The gun's tilt is pitch -0.05, yaw -0.29 mrad; the laser's offsets [mm, x, y]:

| run | laser | run | laser |
|---|---|---|---|
| centering DYG2 20:17 | 0.51, 0.53 | AWA_prep_data (Data) | 0.25, 0.11 |
| centering DYG2 20:34 | 0.56, 0.45 | AWA_prep_data (Trim1_x scan) | -0.08, -0.57 |
| centering DYG1 20:41 | 0.29, -0.54 | AWA_prep_data (YCZ1001 scan) | 0.73, -0.08 |
| centering DYG1 21:19 | 0.43, 0.06 | AWA_prep_data_1 (YCZ1001 scan) | -0.25, 0.27 |
| centering DYG1 21:20 | -1.96, -0.83 | AWA_prep_data_1 (XCZ1001 scan) | 0.02, -0.02 |
| centering DYG1 21:43 | -0.75, 0.30 | the 21:51-22:22 series | 0.01, 0.26 |

Not measurements: the data cannot tell the source from the steady steering at DT1 and DT2 (each moves the beam as a
launch does), and the priors share the beam's launch out between them, so the source is the smallest that fits (a test
of synthetic data, `tests/fitting_test.py`, recovers about half of a known gun tilt, the rest in the steering). The
laser's place on the cathode in the VCC images would pin the offsets (`laser.py` centers the spot on its centroid now).
The twin at each run's source and the response's prediction agree within about 0.1 mm and 0.2 mrad, but for the
solenoid-off runs x and x' are 0.26 mm and 0.27 mrad lower in the twin, whatever the laser's offset: the gun tilt's
response there to check. Centering DYG1 21:20 is missed by about 6 mm on YAG1 by the twin with either 12's launch or
13's source (its launch was 3.4 mrad in 12): that run's data or settings to check.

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
