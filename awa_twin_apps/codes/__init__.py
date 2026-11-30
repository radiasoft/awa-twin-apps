"""The same AWA lattice in several codes, from one machine state and one cathode bunch: RF-Track (the twin, the source of
truth for the elements' positions), OPAL and Impact-T at the same positions and field maps, and OPAL handing its beam
to Cheetah after the gun's solenoids or after the last field map. `report` runs them and writes an HTML comparison.

Each code's `run(state, cathode, out)` returns a `beam.Result`: the particles at each screen and the envelope along z.

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""
