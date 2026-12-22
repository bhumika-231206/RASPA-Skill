"""Read RASPA 3.0.18 text output. Separate execution from precision checks."""
import math
import re

from audit import check, geometry, number


def once(pattern, text):
    matches = re.findall(pattern, text, re.M)
    check(len(matches) == 1, f"expected one {pattern}, got {len(matches)}")
    return matches[0]


def positions(text):
    pattern = r"^\s*\d+:\s+(\S+)\s+position\s+(\S+)\s+(\S+)\s+([^,\s]+), charge\s+(\S+)"
    return [(s, list(map(float, xyz)), float(q))
            for s, *xyz, q in re.findall(pattern, text, re.M)]


def actual_settings(header, c, job, sites, types):
    check(once(r"^RASPA (\S+)", header) == "3.0.18", "unsupported RASPA version")
    check(once(r"use charge from:\s*(\S+)", header) == "CIF-file", "charge source")
    check("Ewald precision:" in header, "missing Ewald")
    for label, target in [("Temperature", c["temperature_K"]), ("Pressure", job["Pa"] or 0),
                          ("Cutoff Framework-Molecule VDW", c["cutoff_A"]),
                          ("Cutoff Molecule-Molecule VDW", c["cutoff_A"])]:
        actual = float(once("^" + label + r":\s+(\S+)", header))
        check(math.isclose(actual, target, rel_tol=1e-8, abs_tol=5.01e-6),
              f"{label} {actual} vs {target}")
    widths = once(r"^Perpendicular widths:\s+(\S+)\s+(\S+)\s+(\S+)", header.split("Component definitions")[0])
    check(all(number(float(x), "box width") + 5.01e-6 >= 2*c["cutoff_A"] for x in widths), "box too small")
    framework, *components = re.split(r"^Component \d+ \[(\S+)\]\s*$", header, flags=re.M)
    observed = positions(framework)
    check(len(observed) == len(sites), "framework site count")
    for i, ((s, x, q), (name, pos, charge)) in enumerate(zip(observed, sites)):
        check(s == name and all(abs(a-b) <= 5.01e-6 for a, b in zip(x+[q], pos+[charge])),
              f"CIF position or charge mismatch at site {i}")
    gases = [job["widom"]] if job["widom"] else list(c["feed"])
    check(components[::2] == gases, "guest list")
    for gas, block in zip(gases, components[1::2]):
        if not job["widom"]:
            y = float(once(r"Mol-fraction:\s+(\S+)", block))
            check(math.isclose(y, c["feed"][gas]), gas + " feed")
        atoms = positions(block)
        geometry(gas, [(s, x) for s, x, q in atoms], c["models"][gas], 2e-5)
        check(all(abs(q-types[s]["charge"]) <= 5.01e-6 for s, x, q in atoms),
              gas + " output charges")


def verify(text, c, job, sites, types):
    header, done, tail = text.partition("Simulation finished!")
    check(done and once(r"Final state after (\d+) cycles", tail) == str(c["cycles"]),
          "incomplete production")
    actual_settings(header, c, job, sites, types)
    results, flags = {}, []

    def measure(block, name, label, unit, signed=False):
        pattern = label + r"\s+(\S+)\s+\+/-\s+(\S+) \[" + re.escape(unit) + r"\]"
        value, error = [number(float(x), name) for x in once(pattern, block)]
        check(error >= 0 and (signed or value >= 0), name + " sign")
        results[name] = dict(value=value, error=error, unit=unit)
        if value == 0 or error > abs(value)*c["max_relative_error"]:
            flags.append(name + ": unresolved or high relative error")
        if signed:
            return
        prefix = re.split(label, block, maxsplit=1)[0]
        rows = re.findall(r"Block\[\s*(\d+)\]\s+(\S+)", prefix)
        values = [number(float(x), name) for i, x in rows]
        check([int(i) for i, x in rows] == list(range(len(rows))) and len(rows) >= 4,
              name + " incomplete block series")
        check(min(values) >= 0, name + " negative block")
        n = len(values)//2
        mean = sum(values)/len(values)
        if abs(sum(values[:n])-sum(values[-n:])) > n*mean*c["max_relative_error"]:
            flags.append(name + ": early/late blocks differ")

    if job["widom"]:
        henry = tail.split("Henry coefficient based on Rosenbluth weight:")[-1]
        measure(henry, "Henry", "Average Henry coefficient:", "mol/kg/Pa")
        check(results["Henry"]["value"] > 0, "nonpositive Henry coefficient")
        measure(tail, "mu_ex", "Excess chemical potential:", "kJ/mol", True)
    else:
        loadings = tail.split("\nLoadings\n")[-1]
        parts = re.split(r"^Component +\d+ \((\S+)\)", loadings, flags=re.M)
        for name in c["feed"]:
            check(parts[1::2].count(name) == 1, name + " loading")
            block = parts[2::2][parts[1::2].index(name)]
            measure(block, name, r"Abs\. loading average", "mol/kg-framework")
    return dict(seed=int(once(r"^Random seed: (\d+)", header)), state="review" if flags else "checked", flags=flags, metrics=results)
