# The lattice codes

`awa-lattice-report` runs the same zone 1 lattice in four codes from one machine state and one cathode bunch, and
compares them in an HTML report:

- RF-Track, the twin;
- the hybrid: RF-Track to 0.55 m, then Cheetah (`hybrid.run()`, the size fit's model);
- OPAL;
- Impact-T.

```bash
awa-lattice-report OUT [--state STATE.yaml] [--codes CODE...] [--rerun CODE...]
```

It needs OPAL and Impact-T, which are separate installs (the `codes` extra adds lume-impact), and takes about 10
minutes. The state is `lattices/state_2026-11-19.yaml` by default. Each code's run is kept in `OUT` (`--rerun` runs a
code again), and `OUT/report.html` shows the cathode bunch, the beamline, the rms size and energy along z, each code's
beam at each screen, and the screens' numbers. The 2026-11-19 state's, at 2 nC:
[reports/lattice/report.html](../../reports/lattice/report.html).

The OPAL and Impact-T inputs are built at the twin's element positions, with the field maps they use
([lattices/README.md](../../lattices/README.md)).
