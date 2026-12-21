# The data viewer

`awa-data-viewer` shows AWA's data step by step, without the twin: the frames and every logged value, with a beamline
drawing and charts.

```bash
awa-data-viewer DATA [--port N] [--twin-dir DIR]
```

`DATA` is one day's data directory or their parent (every day at once), preprocessed (`awa-preprocess DATA`, the main
[README](../../README.md#the-data-and-what-is-known-about-it)). It serves http://127.0.0.1:8060 by default. Pick a
dataset and a step; Play steps through a run.

Beside the frame it lists every logged value of the step, those that changed from the step before highlighted, charts
the ones picked along the run, and draws the beamline from the twin's sources (`--twin-dir`, default `lattices/`'s twin;
`none` for no drawing).

The apps report ([reports/apps/report.html](../../reports/apps/report.html)) shows it with screenshots.
