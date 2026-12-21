# The image viewer

`awa-image-viewer` shows AWA's camera frames step by step: how the beam is found in each, its flags and its trust.

```bash
awa-image-viewer DATA [--port N]
```

`DATA` is one day's data directory or their parent (every day at once), preprocessed (`awa-preprocess DATA`, the main
[README](../../README.md#the-data-and-what-is-known-about-it)): the viewer refuses data that is not, or not since the
last change to `hints.yaml` or the image code. It serves http://127.0.0.1:8061 by default. Pick a dataset and a step;
Play steps through a run.

A step's frame is shown

- `raw`: as saved, at full resolution with "interlaced";
- `processed`: as awa_tools processed it;
- `background`: its background;
- `fit trims`: the stack the trims' fits take the beam's position and trust from;
- `fit sizes`: the stack the size fits use, with its Gaussian fit;

drawn as AWA draws it (x across, y up), with the step's flags and trust. When `beam_image.py` (the frames' analysis:
de-interlacing, cleaning, finding and fitting the beam, flags and trust) changes, the page shows the step again.

The apps report ([reports/apps/report.html](../../reports/apps/report.html)) shows it with screenshots.
