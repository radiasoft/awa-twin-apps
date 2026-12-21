"""Helpers for the virtual accelerator's demo notebooks: start `awa-virtual-accelerator` on a port of its own (to this
host only, or with `all_interfaces` to other machines too), point this process's Channel Access client at it, and hold
awa_tools' frame reads until they show the twin's beam.

Import this before `epics` or awa_tools: pyepics reads the client's settings (`EPICS_CA_*`) when it first starts. Each
setting already in the environment is kept, the rest are this host's virtual accelerator's (`_CLIENT`), and the import
prints them: for a virtual accelerator on another machine, export (or set in `os.environ` before the import) its
address, `EPICS_CA_ADDR_LIST`, and its port, `EPICS_CA_SERVER_PORT` (5064, Channel Access's default, unless it was
started with `EPICS_CAS_SERVER_PORT`), and start none here.

The notebooks run in awa_tools' environment (`uv sync --extra tutorials` in an awa_tools checkout); the virtual
accelerator runs in awa_twin_apps' own, as a separate process (`AWA_VA_COMMAND`, else `awa-virtual-accelerator` on
the PATH, else in this checkout's `.venv`).

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import numpy

# room for a frame (awa_twin_apps.va.ioc.MAX_ARRAY_BYTES)
MAX_ARRAY_BYTES = "10000000"
# the starting states the notebooks use, steps of 2026-12-03's data written as state files (`awa-virtual-accelerator
# DATA --run RUN --write-state`; each file's first lines name its step), so the notebooks need no data
STATES = pathlib.Path(__file__).resolve().parent / "states"
# the longest a magnet takes to reach a new setpoint [s] (awa_twin_apps/va/defaults.yaml `settle_s`)
SETTLE_S = 1.0
# the virtual accelerator's own PVs (awa_twin_apps.va.ioc.DIAGNOSTIC_PVS)
TWIN_PVS = {
    "current": "TWIN:BEAM:CURRENT",
    "frames": "TWIN:FRAMES",
    "x_mm": "TWIN:BEAM:X_MM",
    "y_mm": "TWIN:BEAM:Y_MM",
}

# the Channel Access client's settings where the environment has none: this host's virtual accelerator, on a port of its
# own (`AWA_VA_PORT`; not the machine's, 5064, so a client here reaches only it)
_CLIENT = {
    "EPICS_CA_ADDR_LIST": "127.0.0.1",
    "EPICS_CA_AUTO_ADDR_LIST": "NO",
    "EPICS_CA_MAX_ARRAY_BYTES": MAX_ARRAY_BYTES,
    "EPICS_CA_SERVER_PORT": os.environ.get("AWA_VA_PORT", "5084"),
}

# when a magnet was last written (`wait_for_twin()`)
_WRITTEN = {"time": 0.0}

# set and not empty: kept
_EXPORTED = [k for k in _CLIENT if os.environ.get(k)]
for k, v in _CLIENT.items():
    if k not in _EXPORTED:
        os.environ[k] = v
print(
    "Channel Access client: "
    + ", ".join(
        f"{k}={os.environ[k]}" + (" (exported)" if k in _EXPORTED else "")
        for k in _CLIENT
    )
)
# the port the client reaches, and `VirtualAccelerator` serves on
PORT = int(os.environ["EPICS_CA_SERVER_PORT"])


class VirtualAccelerator:
    """`awa-virtual-accelerator` started from the state file `state` (`--state`: a name in `STATES`, or a path; None,
    the twin's design), with `config` (its `--config`: the starting magnets' overrides `{"start": {"magnets": {device:
    A}}}`, elements' `misalignments`, ...), serving on `PORT`: over Channel Access to this host only, or, with
    `all_interfaces`, over Channel Access and pvAccess (at its own ports, 5075-5076) on every network interface, for
    clients on other machines too (theirs pointed at this one: `EPICS_CA_ADDR_LIST=<its address>`, `EPICS_CA_SERVER_PORT=PORT`,
    `EPICS_CA_MAX_ARRAY_BYTES`; the firewall letting `PORT`, UDP and TCP, through). Its log is `log`. Stop it with
    `stop()`, or use it in a `with`.
    """

    def __init__(self, state=None, config=None, timeout=600, all_interfaces=False):
        if "EPICS_CA_ADDR_LIST" in _EXPORTED:
            raise RuntimeError(
                "EPICS_CA_ADDR_LIST was exported (the client points at a virtual accelerator elsewhere):"
                + " use that one, or unset it and restart the kernel to start one here"
            )
        if _listening(PORT):
            raise RuntimeError(
                f"port {PORT} is in use: stop the virtual accelerator there first"
            )
        d = pathlib.Path(tempfile.mkdtemp(prefix="awa-va-"))
        self.log = d / "va.log"
        a = [_command()]
        e = {**os.environ, "EPICS_CAS_SERVER_PORT": str(PORT)}
        if all_interfaces:
            e.pop("EPICS_CAS_INTF_ADDR_LIST", None)
        else:
            e["EPICS_CAS_INTF_ADDR_LIST"] = "127.0.0.1"
            a += ["--protocol", "ca"]
        if state is not None:
            s = STATES / f"{state}.yaml"
            a += ["--state", str(s if s.exists() else pathlib.Path(state))]
        if config:
            import yaml

            c = d / "config.yaml"
            c.write_text(yaml.safe_dump(config))
            a += ["--config", str(c)]
        with open(self.log, "w") as f:
            self.process = subprocess.Popen(
                a,
                stdout=f,
                stderr=subprocess.STDOUT,
                env=e,
            )
        t = time.time() + timeout
        while "serving" not in self.log.read_text():
            if self.process.poll() is not None:
                raise RuntimeError(f"the virtual accelerator stopped:\n{self.tail()}")
            if time.time() > t:
                self.stop()
                raise RuntimeError(
                    f"the virtual accelerator did not start in {timeout} s:\n{self.tail()}"
                )
            time.sleep(1)
        print(
            f"serving on port {PORT}"
            + (f" on every interface ({_addresses()})" if all_interfaces else "")
            + f"; {self.lines('calibration')}"
        )

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop()

    def lines(self, word):
        """The log's lines with `word`, after the logger's prefix, the repository's paths relative to it (a saved
        notebook's output holds no machine's paths)."""
        r = str(STATES.parents[1]) + os.sep
        return "\n".join(
            l.split(" ", 1)[-1].replace(r, "")
            for l in self.log.read_text().replace("\r", "\n").splitlines()
            if word in l
        )

    def stop(self):
        """Stop the virtual accelerator."""
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def tail(self, n=20):
        """The log's last `n` lines, without the twin's progress."""
        return "\n".join(
            [
                l
                for l in self.log.read_text().replace("\r", "\n").splitlines()
                if "tracking" not in l
            ][-n:]
        )


def awa_scripts():
    """Put the awa_tools checkout's scripts/ (beam_centering, save_data) on the path, as AWA's notebooks do."""
    import awa_tools

    p = str(pathlib.Path(awa_tools.__file__).resolve().parents[1] / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)


def background(screen):
    """A frame of `screen` with the drive laser's shutter closed (AWA's `save_data.take_background()`), for
    `processor()`. Without one the camera's level over the whole YAG pulls the centroid toward the YAG's centre.
    """
    awa_scripts()
    import save_data

    return save_data.take_background(screen, laser())


def beam_mm():
    """Where the beam truly is on the selected screen [mm] (x, y), as the screen shows it but without a shot's
    jitter: the virtual accelerator's own answer, for checking a measurement."""
    import epics

    return epics.caget(TWIN_PVS["x_mm"]), epics.caget(TWIN_PVS["y_mm"])


def laser():
    """The drive laser (its shutter), as awa_tools has it."""
    from awa_tools.devices.reader import create_laser

    return create_laser(area="Zone1", name="drive_laser")


def measure(screen, background=None, n_shots=1):
    """awa_tools' measurement of the beam on `screen`, as AWA's centering takes it (`processor()`): (the centroid [px]
    (x, y) in the frame, the measurement's result)."""
    from awa_tools.measurements.screen_profile import AWAScreenBeamProfileMeasurement

    r = AWAScreenBeamProfileMeasurement(
        beam_profile_device=screen,
        image_processor=processor(screen, background),
        n_shots=n_shots,
    ).measure()
    return numpy.asarray(r.centroids).ravel()[:2] / screen.resolution, r


def processor(screen, background=None):
    """The image processor of AWA's centering tutorial: `screen`'s YAG masked, a 3 px median filter, `background`
    (`background()`) subtracted."""
    from awa_tools.measurements.image.processing import AWAImageProcessor

    return AWAImageProcessor(
        background_image=(
            None if background is None else numpy.asarray(background, dtype=float)
        ),
        median_filter_size=3,
        mask=True,
        Yag_Center=screen.center,
        Yag_Radius=screen.radius,
    )


def show(screen, background=None, ax=None, title=None):
    """A frame of `screen` with the YAG's edge (red), its centre (white x) and the beam's measured centroid (cyan +);
    the title has the twin's own beam (`beam_mm()`, in mm from the YAG's centre, as the centroid).
    """
    import matplotlib.patches
    import matplotlib.pyplot

    if ax is None:
        _, ax = matplotlib.pyplot.subplots(figsize=(5, 4))
    c, r = measure(screen, background)
    # POSIT: awa_tools' images are [x, y] (AWAScreen.image), as its centroids and the YAG's centre; drawn x across and
    # y up, as AWA's notebooks draw them
    ax.imshow(r.raw_images[0].T, cmap="viridis", origin="lower")
    ax.add_patch(
        matplotlib.patches.Circle(screen.center, screen.radius, color="r", fill=False)
    )
    ax.plot(*screen.center, "wx", ms=10)
    ax.plot(*c, "c+", ms=14, mew=2)
    x, y = beam_mm()
    d = (c - screen.center) * screen.resolution
    ax.set_title(
        title
        or f"{screen.name}: {d[0]:+.1f}, {d[1]:+.1f} mm from centre\n(twin's beam {x:+.1f}, {y:+.1f})"
    )
    ax.set_xticks([])
    ax.set_yticks([])
    return ax


def wait_for_beam(timeout=120):
    """Wait until a frame published from now on shows the twin's beam for the magnets' outputs now.

    The twin takes a second or more to run a new setting, where the machine's beam follows its magnets within a frame.
    The magnets are first given `SETTLE_S` from their last write (`wait_for_twin()`): awa_tools'
    `set_bctrl_with_validation()` can return before a supply has moved, as it compares the setpoint it reads back,
    which may still be the old one, with the readback.
    """
    import epics

    time.sleep(max(0.0, _WRITTEN["time"] + SETTLE_S - time.time()))
    f = epics.caget(TWIN_PVS["frames"])
    t = time.time() + timeout
    while not (
        epics.caget(TWIN_PVS["current"]) == 1
        and epics.caget(TWIN_PVS["frames"]) >= f + 2
    ):
        if time.time() > t:
            raise TimeoutError(f"no frame of the twin's current beam in {timeout} s")
        time.sleep(0.2)


def wait_for_twin():
    """Make every awa_tools screen's frame read wait for the twin (`wait_for_beam()`), and note every magnet's write
    (`set_bctrl_with_validation()`) for it, so AWA's code runs against the virtual accelerator unchanged.
    """
    from awa_tools.devices import magnet, screen

    if getattr(screen.AWAScreen._read_image, "waits_for_twin", False):
        return
    r = screen.AWAScreen._read_image
    s = magnet.AWAMagnet.set_bctrl_with_validation

    def _read_image(self):
        wait_for_beam()
        return r(self)

    def _set_bctrl_with_validation(self, *args, **kwargs):
        _WRITTEN["time"] = time.time()
        return s(self, *args, **kwargs)

    _read_image.waits_for_twin = True
    screen.AWAScreen._read_image = _read_image
    magnet.AWAMagnet.set_bctrl_with_validation = _set_bctrl_with_validation


def _addresses():
    """This host's addresses, for a client elsewhere to point at."""
    try:
        return ", ".join(
            sorted(
                {
                    a[4][0]
                    for a in socket.getaddrinfo(
                        socket.gethostname(), None, socket.AF_INET
                    )
                    if not a[4][0].startswith("127.")
                }
            )
        )
    except OSError:
        return "this host's address"


def _command():
    c = os.environ.get("AWA_VA_COMMAND") or shutil.which("awa-virtual-accelerator")
    if c:
        return c
    # this checkout's own environment, as the README installs it
    c = (
        pathlib.Path(__file__).resolve().parents[1]
        / ".venv"
        / "bin"
        / "awa-virtual-accelerator"
    )
    if c.exists():
        return str(c)
    raise FileNotFoundError(
        "awa-virtual-accelerator: not on the PATH nor in this checkout's .venv; set AWA_VA_COMMAND to its path"
    )


def _listening(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0
