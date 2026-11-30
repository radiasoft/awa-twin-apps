"""
awa_beamlines
=============

AWA beamline builders for CERN's RF-Track, one module per beamline section:

Submodules
----------
cathode_to_YAG1 : cathode-to-YAG1 1D beamline (``cathode2YAG1_1d``)
zone1           : Zone 1, cathode to YAG4 (``zone1Builder``)
zone2           : Zone 2, YAG4 to YAG7 (``zone2Builder``)

Import the builders directly from their submodules, e.g.::

    from awa_beamlines.zone1 import zone1Builder
    from awa_beamlines.zone2 import zone2Builder
    from awa_beamlines.cathode_to_YAG1 import cathode2YAG1_1d
"""
