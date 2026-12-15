"""Fits of the twin's calibrations to the AWA data: each fit writes a calibration file the twin reads.

`steps` loads the trusted steps of the (repaired) run files; `trims` fits the trims' kicks per ampere, the screens'
offsets and the source of the beam's launch (the laser's offset on the cathode, the gun's tilt: `source`) to the beam's
centroids, on a centroid model of the beamline (`trims.TrimModel`).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""
