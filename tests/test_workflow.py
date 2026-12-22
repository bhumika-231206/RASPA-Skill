import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit
import validation
import workflow


def output(widom=False):
    header = """RASPA 3.0.18
Random seed: 123
Temperature: 298 [K]
Pressure: PRESSURE [Pa]
Perpendicular widths: 22 22 22
Cutoff Framework-Molecule VDW: 10 [Å]
Cutoff Molecule-Molecule VDW: 10 [Å]
Ewald precision: 1e-06
Component definitions
  0: C position 0.2 0.2 0.2, charge 0.2
  1: O position 0.3 0.2 0.2, charge -0.2
  2: C position 0.8 0.8 0.8, charge 0.2
  3: O position 0.7 0.8 0.8, charge -0.2
  use charge from: CIF-file
Component 0 [CO2]
 Mol-fraction: 0.2
  0: Ot position 0 0 1.16, charge -0.3
  1: Cc position 0 0 0, charge 0.6
  2: Ot position 0 0 -1.16, charge -0.3
""".replace("PRESSURE", "0" if widom else "100000")
    if not widom:
        header += """Component 1 [Xe]
 Mol-fraction: 0.7
  0: Xg position 0 0 0, charge 0
Component 2 [N2]
 Mol-fraction: 0.1
  0: Nt position 0 0 0.55, charge -0.4
  1: Nc position 0 0 0, charge 0.8
  2: Nt position 0 0 -0.55, charge -0.4
"""
    header += "Simulation finished!\nFinal state after 100 cycles\n"
    blocks = "".join(f" Block[ {i}] 1.0\n" for i in range(5))
    if widom:
        return (header + "Henry coefficient based on Rosenbluth weight:\n" + blocks +
                "Average Henry coefficient: 1.0 +/- 0.01 [mol/kg/Pa]\n"
                "Excess chemical potential: -5.0 +/- 0.2 [kJ/mol]\n")
    return header + "Loadings\n" + "".join(
        f"Component {i} ({gas})\n" + blocks +
        "Abs. loading average 1.0 +/- 0.01 [mol/kg-framework]\n"
        for i, gas in enumerate(("CO2", "Xe", "N2")))


class Study(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        shutil.copytree(ROOT / "examples/toy", self.source)
        self.cif = self.source / "structures/toy.cif"
        self.run_dir = self.root / "run with spaces"
        self.args = SimpleNamespace(run=self.run_dir, source=self.source, cpus=4,
                                    job_slots=2, minutes=30, history=None)

    def plan(self):
        m = workflow.inventory(self.source, None)
        workflow.prepare(self.args, m)
        return m

    def edit(self, name, before, after):
        p = self.source / name
        text = p.read_text()
        self.assertIn(before, text)
        p.write_text(text.replace(before, after))

    def test_wrong_bond(self):
        self.edit("N2.json", "0.55", "1.149")
        with self.assertRaisesRegex(ValueError, "2.298"):
            self.plan()
        self.assertFalse(self.run_dir.exists())

    def test_missing_charge_column_and_zero_charge(self):
        original = self.cif.read_text()
        for bad in (original.replace("_atom_site_charge", "_atom_site_extra"),
                    original.replace("0.20\n", "0.00\n"),
                    original.replace("1 -0.20", "1 -0.19"),
                    original.replace("'P 1'", "'P 2'"),
                    original.replace("1 -0.20", "0.5 -0.20")):
            self.cif.write_text(bad)
            with self.assertRaises(ValueError):
                self.plan()

    def test_schema_and_physics(self):
        for name, before, after in [
            ("study.json", "100000", "-1"), ("study.json", "100000", "NaN"),
            ("study.json", '"Xe": 0.7', '"Xe": 0.6'),
            ("study.json", '"cycles": 100', '"cycles": 10, "cycles": 100'),
            ("force_field.json", "0.8", "0.9"),
            ("force_field.json", "lennard-jones", "unknown"),
        ]:
            with self.subTest(after=after):
                path = self.source / name
                old = path.read_bytes()
                self.edit(name, before, after)
                with self.assertRaises(ValueError):
                    self.plan()
                path.write_bytes(old)

    def test_skew_cell_isotherm_and_budget(self):
        self.edit("structures/toy.cif", "gamma 90", "gamma 30")
        self.edit("study.json", "[100000]", "[100000, 200000]")
        m = self.plan()
        self.assertEqual(len(m["jobs"]), 3)
        self.assertEqual(m["jobs"][0]["cells"], [2, 2, 1])
        self.assertEqual(m["core_hours_upper_bound"], 1)
        script = self.run_dir / "pool.sbatch"
        self.assertIn("--array=0-1", script.read_text())
        subprocess.run(["bash", "-n", script], check=True)
        with self.assertRaises(FileExistsError):
            self.plan()

    def test_pilot_filter_and_history(self):
        shutil.copyfile(self.cif, self.cif.with_name("pilot.cif"))
        pilot = workflow.inventory(self.source, ["pilot"])
        self.assertEqual([job["structure"] for job in pilot["jobs"]], ["pilot", "pilot"])
        with self.assertRaisesRegex(ValueError, "unknown pilot"):
            workflow.inventory(self.source, ["absent"])
        self.args.history = self.root / "status.json"
        workflow.save(self.args.history, {"tasks": [
            dict(pilot["jobs"][0], seconds=4, state="review"),
            dict(pilot["jobs"][1], seconds=15, state="checked")]})
        self.args.cpus = 1
        manifest = self.plan()
        self.assertEqual(manifest["queue"], [1, 0, 2, 3])
        self.assertEqual(manifest["workers"], 1)

    def test_claim_protection_and_limits(self):
        self.args.job_slots = 0
        with self.assertRaisesRegex(ValueError, "budgets"):
            self.plan()
        self.args.job_slots = 2
        self.plan()
        (self.run_dir / "tasks/0").mkdir()
        self.assertEqual(workflow.status(self.run_dir)["counts"], {"claimed": 1, "pending": 1})
        stub = self.root / "raspa3"
        stub.write_text("#!/bin/sh\nexit 1\n")
        stub.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root)+":"+os.environ["PATH"])
        log = self.finish(self.launch("retry", ".", "0", env=env), 1)
        self.assertIn("not eligible", log)
        self.assertFalse((self.run_dir / "tasks/0/retry-1").exists())

    def test_pair_consistency(self):
        manifest = self.plan()
        cases = []
        for job in manifest["jobs"]:
            case = self.root / str(job["id"])
            case.mkdir()
            workflow.materialize(self.run_dir, manifest, job, case)
            cases.append(case)
        self.assertTrue(audit.compare_pair(self.source, "toy", *cases)["matched"])
        path = cases[1] / "simulation.json"
        sim = audit.read(path)
        self.assertIsInstance(sim["Systems"][0]["CutOff"], float)
        del sim["Systems"][0]["UseChargesFrom"]
        workflow.save(path, sim)
        with self.assertRaisesRegex(ValueError, "UseChargesFrom"):
            audit.compare_pair(self.source, "toy", *cases)

    def test_validation(self):
        m = self.plan()
        c, types = audit.study(self.source)
        sites, _ = audit.framework(self.cif, types, 10)
        for i in range(2):
            data = output(i)
            def verify(text):
                return validation.verify(text, c, m["jobs"][i], sites, types)
            self.assertEqual(verify(data)["state"], "checked")
            for old, new in [("CIF-file", "pseudo-atoms"), ("charge 0.2", "charge 0.0"),
                             ("100 cycles", "99 cycles"), ("+/- 0.01", "+/- nan"),
                             ("VDW: 10", "VDW: 12"), ("1.16,", "1.19,"),
                             ("1.0 +/-", "-1.0 +/-")]:
                with self.assertRaises(ValueError, msg=old):
                    verify(data.replace(old, new))
            for text in [data.replace("0.01", "0.5"), data.replace("Block[ 0] 1", "Block[ 0] 3")]:
                self.assertEqual(verify(text)["state"], "review")

    def launch(self, *args, env=None):
        return subprocess.Popen([sys.executable, "-B", "scripts/workflow.py", *args],
                                cwd=self.run_dir, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)

    def finish(self, process, expected=0):
        log, _ = process.communicate(timeout=60)
        self.assertEqual(process.returncode, expected, log)
        return log

    def test_concurrent_workers_retry_and_tampering(self):
        for i in range(7):
            shutil.copyfile(self.cif, self.cif.with_name(f"{i}.cif"))
        self.plan()
        for mode in ("gcmc", "widom"):
            (self.root / mode).write_text(output(mode == "widom"))
        fake = self.root / "raspa3"
        fake.write_text("#!/bin/sh\nexit 42\n")
        fake.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root)+":"+os.environ["PATH"])
        self.finish(self.launch("worker", ".", env=env), 1)
        fake.write_text("""#!/bin/sh
set -eu
mkdir output
mode=gcmc
if grep -q WidomProbability simulation.json; then mode=widom; fi
cp "$(dirname "$0")/$mode" output/test.txt
""")
        pool = [self.launch("worker", ".", env=env) for _ in range(2)]
        logs = "".join(self.finish(p) for p in pool)
        self.assertEqual(logs.count("checked"), 15)
        self.assertEqual(workflow.status(self.run_dir)["counts"], {"failed": 1, "checked": 15})
        self.finish(self.launch("retry", ".", "0", env=env))
        self.finish(self.launch("retry", ".", "0", env=env), 1)
        self.assertEqual(workflow.status(self.run_dir, True)["counts"], {"checked": 16})
        self.assertTrue((self.run_dir / "tasks/0/result.json").exists())
        (self.run_dir / "tasks/0/retry-1/output/test.txt").write_text("changed")
        self.assertEqual(workflow.status(self.run_dir, True)["counts"]["invalid"], 1)

    def test_snapshot_change(self):
        m = self.plan()
        (self.run_dir / "inputs/N2.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed input"):
            workflow.materialize(self.run_dir, m, m["jobs"][0], self.root)
        (self.run_dir / "manifest.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            workflow.load(self.run_dir)

    @unittest.skipUnless(os.getenv("RASPA_SMOKE") == "1", "opt in with RASPA_SMOKE=1")
    def test_real_engine(self):
        self.plan()
        self.finish(self.launch("worker", "."))
        report = json.loads(self.finish(self.launch("status", ".", "--recheck")))
        self.assertEqual(len(report["tasks"]), 2)
        for task in report["tasks"]:
            self.assertIn(task["state"], ("review", "checked"))
            self.assertIn("Henry" if task["widom"] else "Xe", task["metrics"])
