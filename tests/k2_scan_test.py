"""The K2 scan of the 2026-11-19 data as the data viewer judges it, kept so a change made for other scans does not
change it unseen.

Runs if `$AWA_DATA2` names the 2026-11-19 data directory (`awa-data/2026_11_19_CenteringAndDataCollection`), with the
Gaussian fits of every step (about 40 s). `k2_scan_data/expect.json` is each step's trust, flags and beam position
as accepted on 2026-11-24, with the faint steps `no beam` (background `auto`, no pixel fix); updated 2026-12-09 for
EYG1's own screen circle (`hints.yaml` `camera_calibrations`): step 33 clipped at the screen's bottom (`edge`), 59
below `saturated` (18 pixels in the mask), and the `no beam` steps' noise positions. After a change that is meant
to move them, the test writes the new results to `k2_scan_work/actual.json`: look at the steps it names, then copy it
over the expected file.
"""

SCAN = "AWA_K2_Scan (Scan)"
# how far [px] a step's position may move
POSITION_PX = 1.0


def test_k2_scan():
    import json
    import os

    import pytest
    from pykern import pkunit

    if not os.environ.get("AWA_DATA2"):
        pytest.skip("no $AWA_DATA2")
    a = _results(os.environ["AWA_DATA2"])
    w = pkunit.empty_work_dir()
    w.join("actual.json").write(json.dumps(a, indent=1) + "\n")
    e = json.loads(pkunit.data_dir().join("expect.json").read())
    pkunit.pkeq(len(e), len(a))
    bad = [_differs(x, y) for x, y in zip(e, a)]
    bad = [x for x in bad if x]
    pkunit.pkok(
        not bad, "{} steps changed (all in {}):\n{}", len(bad), w, "\n".join(bad)
    )


def _differs(expect: dict, actual: dict) -> str | None:
    """What differs between a step's `expect` and `actual`, or None."""
    s = expect["step"]
    for k in ("trusted", "flags"):
        if expect[k] != actual[k]:
            return f"step {s}: {k} {expect[k]} -> {actual[k]}"
    if (expect["position"] is None) != (actual["position"] is None):
        return f"step {s}: position {expect['position']} -> {actual['position']}"
    if expect["position"] and any(
        abs(x - y) > POSITION_PX for x, y in zip(expect["position"], actual["position"])
    ):
        return f"step {s}: position {expect['position']} -> {actual['position']}"
    return None


def _results(data: str) -> list:
    """Each step of the scan: {step (from 1, as the viewers show it), trusted, flags, position: [row, column] [px] or
    None}."""
    from awa_twin_apps import beam_image
    from awa_twin_apps.data_viewer import server

    t = server.Viewer(data).table(SCAN, beam_image.DEFAULTS, True)
    return [
        {
            "step": i + 1,
            "trusted": t["pvs"]["beam trusted"][i] == 1,
            "flags": sorted(t["flags"][i]),
            "position": None if f is None else [round(f[0], 1), round(f[1], 1)],
        }
        for i, f in enumerate(t["found"])
    ]
