"""Impact-T gun to YAG1 at the charges given (pC), matched to the twin; prints rms at YAG1 (2.900 and 3.010 m)."""
import json, os, shutil, sys, time
import numpy
from beamphysics import ParticleGroup, single_particle
from impact import Impact
from impact.autophase import autophase

HERE = os.path.dirname(os.path.abspath(__file__))
N = int(os.environ.get("NP", 20000))
GUN = os.environ.get("GUN", "g3")
NUMPROCS = int(os.environ.get("NUMPROCS", 1))


def cathode(n, q_pc):
    rng = numpy.random.default_rng(5489)
    r = 3.34e-3 * numpy.sqrt(rng.random(n))
    a = 2 * numpy.pi * rng.random(n)
    # 6 ps plateau with 0.3 ps edges
    t = rng.random(n) * 6e-12 + rng.normal(0, 0.3e-12 / 2.355, n)
    # 1.23 eV (4.73 - 3.5) into the forward half-sphere
    p = numpy.sqrt((1.23 + 510998.95) ** 2 - 510998.95**2)
    c = rng.random(n)
    s = numpy.sqrt(1 - c**2)
    b = 2 * numpy.pi * rng.random(n)
    return ParticleGroup(data=dict(
        x=r * numpy.cos(a), y=r * numpy.sin(a), z=numpy.zeros(n), t=t - t.min(),
        px=p * s * numpy.cos(b), py=p * s * numpy.sin(b), pz=p * c,
        status=numpy.ones(n), weight=numpy.full(n, q_pc * 1e-12 / n), species="electron",
    ))


def make(q_pc, n):
    # g4: the twin's Gen 4 gun (rf_gunG4.dat expanded off axis by g4_map.py, 1T3.T7), peak as the G3 map's
    I = Impact(os.path.join(HERE, "ImpactT.in" if GUN == "g3" else "ImpactT_g4.in"), verbose=False)
    # the maps make_maps.py writes beside the inputs
    for f in os.listdir(HERE):
        if f.startswith("1T") and f.endswith(".T7"):
            shutil.copy(os.path.join(HERE, f), I.path)
    I.initial_particles = cathode(n, q_pc)
    I.header["Nemission"] = 300
    I.cathode_start = True
    I.numprocs = 1
    return I


res = []
I0 = make(1.0, 2000)
ph = {}
for e in ("GUN", "L1"):
    ph[e] = autophase(I0, ele_name=e, metric="mean_energy", maximize=True, initial_particles=single_particle(pz=1e-15, z=1e-15))
    I0.ele[e]["theta0_deg"] = ph[e]
    print("crest", e, ph[e], flush=True)
for q in [float(x) for x in sys.argv[1:]]:
    I = make(q, N)
    I.numprocs = NUMPROCS
    for e, v in ph.items():
        I.ele[e]["theta0_deg"] = v
    t = time.time()
    I.run()
    row = {"q_pC": q, "run_s": round(time.time() - t, 1)}
    for k in ("YAG1_twin", "YAG1_yaml"):
        P = I.particles[k] if k in I.particles else None
        if P is None:
            continue
        row[k] = {"rms_x_mm": P["sigma_x"] * 1e3, "rms_y_mm": P["sigma_y"] * 1e3, "E_MeV": P["mean_energy"] / 1e6, "n": int(len(P))}
    print(row, flush=True)
    res.append(row)
    json.dump({"phases": ph, "runs": res}, open(os.path.join(HERE, "impact_yag1_%s%s.json" % ("" if GUN == "g3" else GUN + "_", "_".join(sys.argv[1:]))), "w"), indent=1)
