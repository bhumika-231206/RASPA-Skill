"""Strict, small RASPA3 profile for charged P1 structures and rigid guests."""
import hashlib
import itertools
import json
import math
import re
import shlex


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        check(key not in result, f"duplicate key {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number(x, label):
    check(type(x) in (int, float) and math.isfinite(x), f"invalid {label}: {x}")
    return x


def positive(x, label):
    check(number(x, label) > 0, f"expected positive {label}")
    return x


def pairs(xyz):
    return [math.dist(a, b) for a, b in itertools.combinations(xyz, 2)]


def geometry(gas, sites, model, tol=1e-6):
    check([s for s, _ in sites] == model["sites"] and sites, f"{gas} site order")
    xyz = [pos for _, pos in sites]
    for pos in xyz:
        check(len(pos) == 3, f"{gas} coordinates")
        for x in pos:
            number(x, gas)
    lengths = pairs(xyz)
    target = model["distances_A"]
    check(len(lengths) == len(target) and all(
        abs(x - positive(y, gas)) <= tol for x, y in zip(lengths, target)),
        f"{gas} pair distances {lengths} vs {target} Å ({model['source']})")


def chemistry(root, config):
    gases = config["models"]
    ff = read(root / "force_field.json")
    check(set(ff) == {"PseudoAtoms", "SelfInteractions", "MixingRule",
                      "TruncationMethod", "TailCorrections"}, "force-field keys")
    check(ff["MixingRule"] == "Lorentz-Berthelot" and
          ff["TruncationMethod"] == "shifted" and ff["TailCorrections"] is False,
          "expected shifted Lorentz-Berthelot without tails")
    atoms = unique((a["name"], a) for a in ff["PseudoAtoms"])
    lj = unique((a["name"], a) for a in ff["SelfInteractions"])
    check(atoms.keys() == lj.keys(), "force-field coverage")
    for name, a in atoms.items():
        number(a["charge"], name)
        check(number(a["mass"], name) >= 0, name + " mass")
        interaction = lj[name]
        eps, sigma = interaction["parameters"]
        number(eps, name)
        number(sigma, name)
        check((interaction["type"] == "none" and eps == sigma == 0) or
              (interaction["type"] == "lennard-jones" and eps > 0 and sigma > 0),
              name + " interaction")
    for gas, model in gases.items():
        check(re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", gas) and
              gas.lower() not in {"study", "force_field", "simulation"}, "invalid gas name")
        mol = read(root / (gas + ".json"))
        check(model["source"].strip() and mol["Type"] == "rigid", gas + " model")
        positive(mol["CriticalTemperature"], gas)
        positive(mol["CriticalPressure"], gas)
        number(mol["AcentricFactor"], gas)
        geometry(gas, mol["pseudoAtoms"], model)
        types = [atoms[s] for s in model["sites"]]
        check(all(a["framework"] is False for a in types), gas + " site role")
        check(sum(a["mass"] for a in types) > 0, gas + " total mass")
        check(abs(sum(a["charge"] for a in types)) < 1e-6, gas + " nonneutral")
    return atoms


def study(root):
    c = read(root / "study.json")
    check(set(c) == {"temperature_K", "pressures_Pa", "feed", "widom", "cutoff_A",
                     "cycles", "initialization_cycles", "max_relative_error", "models"},
          "study keys")
    for key in ("temperature_K", "cutoff_A", "max_relative_error"):
        positive(c[key], key)
    for key, low in (("cycles", 10), ("initialization_cycles", 0)):
        check(type(c[key]) is int and c[key] >= low, key)
    feed, pressures, widom = c["feed"], c["pressures_Pa"], c["widom"]
    check(isinstance(feed, dict) and isinstance(pressures, list) and isinstance(widom, list),
          "feed, pressures_Pa or widom type")
    check(bool(feed) == bool(pressures) and (feed or widom), "empty or incomplete protocols")
    check(len(set(pressures)) == len(pressures) and len(set(widom)) == len(widom),
          "duplicate pressure or Widom guest")
    for p in pressures:
        positive(p, "pressure Pa")
    if feed:
        check(abs(sum(positive(y, gas) for gas, y in feed.items()) - 1) < 1e-9,
              "feed must sum to 1")
    check(set(c["models"]) == set(feed) | set(widom), "models must match guests")
    check(len({g.lower() for g in c["models"]}) == len(c["models"]), "guest name collision")
    return c, chemistry(root, c)


def parse_cif(path):
    # Narrow grammar. Refuse symmetry expansion, multiline and packed rows.
    fields, loops = {}, []
    rows = [shlex.split(line, comments=True) for line in path.read_text().splitlines()]
    rows = [r for r in rows if r]
    check(rows and rows[0][0].lower().startswith("data_"), "missing data block")
    i = 1
    while i < len(rows):
        key, *values = rows[i]
        i += 1
        if key.lower() != "loop_":
            key = key.lower()
            check(key.startswith("_") and key not in fields and len(values) == 1, key)
            fields[key] = values[0]
            continue
        columns, data = [], []
        while i < len(rows) and rows[i][0].startswith("_"):
            col, = rows[i]
            columns.append(col.lower())
            i += 1
        check(columns and len(set(columns)) == len(columns), "CIF columns")
        while i < len(rows) and not rows[i][0].startswith("_") and rows[i][0].lower() != "loop_":
            check(len(rows[i]) == len(columns), "CIF row width")
            data.append(dict(zip(columns, rows[i])))
            i += 1
        check(data, "empty CIF loop")
        loops.append(data)
    for key, value in fields.items():
        if "space_group" in key or "symmetry" in key:
            if key in ("_symmetry_int_tables_number", "_space_group_it_number"):
                check(value == "1", "expected P1")
            else:
                check(key in ("_symmetry_space_group_name_h-m", "_space_group_name_h-m_alt")
                      and value.replace(" ", "").upper() == "P1", "expected P1")
    check(any("space_group" in k or "symmetry" in k for k in fields), "declare P1")
    atom_loops = []
    for data in loops:
        if "_atom_site_fract_x" in data[0]:
            atom_loops.append(data)
        else:
            ops = set(data[0]) & {"_symmetry_equiv_pos_as_xyz", "_space_group_symop_operation_xyz"}
            check(len(ops) == 1, "unsupported CIF loop: " + ", ".join(data[0]))
            op, = ops
            check(len(data) == 1 and data[0][op].replace(" ", "") == "x,y,z", "symmetry")
    check(len(atom_loops) == 1, "expected one atom-site loop")
    return fields, atom_loops[0]


def framework(path, types, cutoff):
    fields, atoms = parse_cif(path)
    sites, labels = [], set()
    for row in atoms:
        label = row["_atom_site_label"]
        check(label not in labels and label not in ("?", "."), "missing or duplicate site label")
        labels.add(label)
        check(float(row.get("_atom_site_occupancy", "1")) == 1, "partial occupancy")
        symbol = row["_atom_site_type_symbol"]
        check(types[symbol]["framework"] is True, symbol + " framework type")
        xyz = [float(row["_atom_site_fract_" + k]) for k in "xyz"]
        check(all(0 <= x < 1 for x in xyz), "wrap fractional coordinates into [0,1)")
        sites.append((symbol, xyz, number(float(row["_atom_site_charge"]), "site charge")))
    charges = [s[2] for s in sites]
    check(any(abs(q) > 1e-6 for q in charges), "all framework charges zero")
    check(abs(math.fsum(charges)) <= 1e-3, "non-neutral cell (>0.001 e)")
    check(len(set(tuple(s[1]) for s in sites)) == len(sites), "coincident sites")
    lengths = [positive(float(fields["_cell_length_" + k]), k) for k in "abc"]
    angles = [math.radians(float(fields["_cell_angle_" + k])) for k in ("alpha", "beta", "gamma")]
    check(all(0 < x < math.pi for x in angles), "cell angles")
    a, b, c = map(math.cos, angles)
    det = positive(1 + 2*a*b*c - a*a - b*b - c*c, "cell metric determinant")
    heights = [x * math.sqrt(det) / math.sin(theta) for x, theta in zip(lengths, angles)]
    return sites, [max(1, math.ceil(2 * cutoff / h)) for h in heights]


def simulation(c, cells, pressure=None, guest=None):
    system = dict(Type="Framework", Name="framework.cif", NumberOfUnitCells=cells,
                  ChargeMethod="Ewald", UseChargesFrom="CIF_File", CutOff=float(c["cutoff_A"]),
                  ExternalTemperature=float(c["temperature_K"]))
    if guest:
        components = [dict(Name=guest, WidomProbability=1.0, CreateNumberOfMolecules=0)]
    else:
        system["ExternalPressure"] = pressure
        components = []
        for gas, y in c["feed"].items():
            comp = dict(Name=gas, MolFraction=float(y), FugacityCoefficient=1.0,
                        IdealGasRosenbluthWeight=1.0, TranslationProbability=0.5,
                        ReinsertionProbability=0.5, SwapProbability=1.0, CreateNumberOfMolecules=0)
            if len(c["models"][gas]["sites"]) > 1:
                comp["RotationProbability"] = 0.5
            components.append(comp)
    return dict(SimulationType="MonteCarlo", NumberOfCycles=c["cycles"],
                NumberOfInitializationCycles=0 if guest else c["initialization_cycles"],
                NumberOfEquilibrationCycles=0, PrintEvery=max(1, c["cycles"] // 10),
                Systems=[system], Components=components)


def compare_pair(source, structure, gcmc, widom):
    """Check two staged case directories against one independent study."""
    c, types = study(source)
    check(structure and "/" not in structure, "expected a CIF stem")
    cif = source / "structures" / (structure + ".cif")
    _, cells = framework(cif, types, c["cutoff_A"])
    for case, is_widom in [(gcmc, False), (widom, True)]:
        sim = read(case / "simulation.json")
        system, = sim["Systems"]
        check(system.get("UseChargesFrom") == "CIF_File", f"{case}: UseChargesFrom")
        check(type(system.get("CutOff")) is float, f"{case}: use floating CutOff")
        check(sha(case / "framework.cif") == sha(cif), f"{case}: CIF changed")
        check(sha(case / "force_field.json") == sha(source / "force_field.json"),
              f"{case}: force field changed")
        if is_widom:
            guest = sim["Components"][0]["Name"]
            check(guest in c["widom"], "unexpected Widom guest")
            expected = simulation(c, cells, guest=guest)
        else:
            pressure = system["ExternalPressure"]
            check(pressure in c["pressures_Pa"], "unexpected pressure")
            expected = simulation(c, cells, pressure)
        check(sim == expected, f"{case}: simulation differs from study")
        for comp in sim["Components"]:
            gas = comp["Name"]
            filename = gas + ".json"
            geometry(gas, read(case / filename)["pseudoAtoms"], c["models"][gas])
            check(sha(case / filename) == sha(source / filename), f"{case}: {gas} changed")
    return dict(structure=structure, Pa=pressure, widom=guest, matched=True)
