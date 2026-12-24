"""Read RASPA 3.0.18 text output. Separate execution from precision checks."""
import math
import re

from audit import check, geometry, number, positive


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
    metrics, flags = statistics(tail, c, job)
    return dict(seed=int(once(r"^Random seed: (\d+)", header)),
                state="review" if flags else "checked", flags=flags, metrics=metrics)


def widom_mean(values, temperature):
    # Equal-weight blocks of mu_ex/kB in K. Average the insertion weights.
    lowest = min(values)
    weights = [math.exp((lowest-x)/temperature) for x in values]
    return lowest - temperature * math.log(math.fsum(weights)/len(weights))


def statistics(tail, c, job):
    """Evaluate selected final statistics independently of run completion checks."""
    results, flags = {}, []

    def measure(block, name, label, unit, signed=False):
        pattern = label + r"\s+(\S+)\s+\+/-\s+(\S+) \[" + re.escape(unit) + r"\]"
        value, error = [number(float(x), name) for x in once(pattern, block)]
        check(error >= 0 and (signed or value >= 0), name + " sign")
        results[name] = dict(value=value, error=error, unit=unit)
        if value == 0 or error > abs(value)*c["max_relative_error"]:
            flags.append(name + ": unresolved or high relative error")
        metric = results[name]
        metric["relative_error"] = error/abs(value) if value else None
        if signed:
            if "Widom insertion chemical potential" not in block:
                return
            block = block.split("Widom insertion chemical potential")[-1]
        prefix = re.split(label, block, maxsplit=1)[0]
        rows = re.findall(r"Block\[\s*(\d+)\]\s+(\S+)", prefix)
        values = [number(float(x), name) for i, x in rows]
        check([int(i) for i, x in rows] == list(range(len(rows))) and len(rows) >= 4,
              name + " incomplete block series")
        check(signed or min(values) >= 0, name + " negative block")
        n = len(values)//2
        def average(seq):
            if signed:
                return widom_mean(seq, c["temperature_K"])
            return math.fsum(seq)/len(seq)

        mean = average(values)
        # Block series are in native units, unlike some reported averages.
        target = value
        if signed:
            target = float(once(r"Excess chemical potential:\s+(\S+)\s+\+/-\s+\S+ \[K\]", block))
            if not math.isclose(target*0.008314462618, value, rel_tol=1e-5, abs_tol=1e-10):
                flags.append(name + ": inconsistent K and kJ/mol")
        elif unit == "mol/kg-framework":
            raw = re.findall(r"Abs\. loading average\s+(\S+)\s+\+/-\s+\S+ \[molecules/cell\]", block)
            target = float(raw[0]) if raw else None
        if target is not None and not math.isclose(mean, target, rel_tol=5e-6, abs_tol=1e-14):
            flags.append(name + ": block mean mismatch")
        delta = abs(average(values[:n])-average(values[-n:]))
        metric.update(blocks=len(values), relative_drift=delta/abs(mean) if mean else None)
        if delta > abs(mean)*c["max_relative_error"]:
            flags.append(name + ": early/late blocks differ")
        if len(set(values)) == 1 and error == 0:
            flags.append(name + ": no observed variation")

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
    return results, flags


def mixture_selectivity(row, feed):
    """CO2/Xe selectivity for one status row and its corresponding audited feed."""
    check("widom" in row and row["widom"] is None, "expected a GCMC task, not Widom")
    check(row.get("state") in ("checked", "review"), "expected checked or review state")
    pressure = positive(row.get("Pa"), "pressure Pa")
    flags = row.get("flags")
    check(isinstance(flags, list), "missing task review flags")
    metrics = row.get("metrics")
    check(isinstance(metrics, dict) and isinstance(feed, dict), "missing loadings or feed")

    loadings = {}
    for gas in ("CO2", "Xe"):
        check(gas in metrics and gas in feed, f"missing {gas} loading or feed fraction")
        metric = metrics[gas]
        check(isinstance(metric, dict) and metric.get("unit") == "mol/kg-framework",
              f"{gas} loading unit must be mol/kg-framework")
        loadings[gas] = positive(metric.get("value"), gas + " absolute loading")
    check(set(feed) == set(metrics), "feed and loading guest sets differ")
    check(abs(sum(positive(y, gas + " feed fraction") for gas, y in feed.items()) - 1) < 1e-9,
          "feed must sum to 1")

    value = (loadings["CO2"] / loadings["Xe"]) / (feed["CO2"] / feed["Xe"])
    return dict(value=positive(value, "CO2/Xe selectivity"), unit="dimensionless",
                Pa=pressure, state=row["state"], flags=list(flags))
