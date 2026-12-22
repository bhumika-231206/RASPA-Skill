import argparse
import copy
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import cluster
import observe
import replicas
import submit
import validation
import workflow


class Cluster(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.conf = dict(layout="claims", array=20, pilots=dict(gcmc=10, widom=11),
                         pilot_indices=[1], sample=3)
        (self.root/"manifest.csv").write_text("idx\n1\n2\n")
        (self.root/"queue.txt").write_text("gcmc_2\nwidom_2\n")
        self.claim = self.root/"claims/gcmc_2"
        self.claim.mkdir(parents=True)
        (self.claim/"worker").write_text("801")
        (self.root/"widom/1").mkdir(parents=True)
        (self.root/"widom/1/verified.txt").write_text("PASS widom 1 private_example")
        self.out = self.root/"gcmc/2/output"
        self.out.mkdir(parents=True)
        (self.out/"run.txt").write_text("Initialization: Current cycle: 40 out of 100\n")
        self.acct = "11_1|11|COMPLETED|0:0|10|60\n20_0|801|RUNNING|0:0|10|60\n"
        self.live = "10_1|10|RUNNING|1|1:00|59:00\n20_0|801|RUNNING|1|1:00|59:00\n"

    def scan(self):
        def fake(cmd, **kwargs):
            self.assertIn(cmd[0], ("squeue", "sacct"))
            data = self.live if cmd[0] == "squeue" else self.acct
            return subprocess.CompletedProcess(cmd, 0, data, "")
        with patch("observe.subprocess.run", side_effect=fake) as mock:
            report = observe.collect(self.root, self.conf)
            self.assertEqual(mock.call_count, 2)
        cluster.diagnostics(report, None, 120)
        return report

    def test_read_only_snapshot(self):
        def contents():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = contents()
        report = self.scan()
        self.assertEqual(before, contents())
        self.assertEqual(report["counts"]["widom"], {"verified": 1, "pending": 1})
        self.assertEqual(report["counts"]["gcmc"], {"running": 2})
        self.assertEqual(report["running_cpus"], 2)
        self.assertEqual(report["tasks"][1]["progress"]["cycle"], 40)
        self.assertNotIn("private_example", json.dumps(report))

    def test_timeout_and_disappeared_claim(self):
        self.live = ""
        self.acct = "20_0|801|TIMEOUT|1:0|3600|60\n"
        report = self.scan()
        self.assertEqual(report["tasks"][1]["cause"], "timeout")
        self.assertEqual(report["tasks"][0]["state"], "unconfirmed")
        self.assertIn("pending_without_visible_pool", report["warnings"])
        self.assertIn("TIMEOUT", [a["issue"] for a in report["alerts"]])
        self.acct = "20_0|801|RUNNING|0:0|10|60\n"
        self.assertEqual(self.scan()["tasks"][1]["state"], "unconfirmed")

    def test_failed_conflict_and_queue(self):
        (self.claim/"failed").write_text("TimeoutExpired(job)")
        self.assertEqual(self.scan()["tasks"][1]["cause"], "timeout")
        (self.claim/"pass").touch()
        self.assertEqual(self.scan()["tasks"][1]["state"], "conflict")
        (self.root/"queue.txt").write_text("gcmc_2\ngcmc_2\n")
        with self.assertRaisesRegex(ValueError, "coverage"):
            self.scan()

    def test_nonfinite_and_quiet_sample(self):
        (self.out/"run.txt").write_text("Ideal chemical potential: -inf +/- -nan [K]\n")
        self.assertNotIn("observation", observe.sample(self.out.parent))
        (self.out/"run.txt").write_text("Average Henry coefficient: nan +/- nan [mol/kg/Pa]\n")
        self.assertEqual(observe.sample(self.out.parent)["observation"], "nonfinite_target_metric")
        old = self.scan()
        new = copy.deepcopy(old)
        new["tasks"][1]["progress"]["age_s"] += 3600
        cluster.diagnostics(new, old, 3600)
        self.assertIn("unchanged_output_check_buffering", [a["issue"] for a in new["alerts"]])

    def test_sacct_outage(self):
        with patch("observe.subprocess.run", side_effect=FileNotFoundError):
            report = observe.collect(self.root, self.conf)
        self.assertIn("sacct_unavailable", report["warnings"])
        self.assertEqual(report["counts"]["gcmc"], {"unconfirmed": 2})

    def test_native_and_submission(self):
        plan = self.root/"staged plan"
        args = argparse.Namespace(source=ROOT/"examples/toy", cpus=2, job_slots=1,
                                  minutes=15, run=plan, history=None)
        workflow.prepare(args, workflow.inventory(args.source, None))
        self.conf = dict(layout="native", array=20)
        spec = submit.inspect(plan)
        with patch("submit.subprocess.run") as sbatch:
            self.assertTrue(submit.dispatch(plan, spec, [], None)["preview"])
            with self.assertRaises(ValueError):
                submit.dispatch(plan, spec, [], "wrong")
            sbatch.assert_not_called()
            sbatch.return_value.stdout = "20;test\n"
            self.assertEqual(submit.dispatch(plan, spec, [], spec["manifest"])["array"], 20)
            with self.assertRaises(ValueError):
                submit.dispatch(plan, spec, [], spec["manifest"])
            sbatch.assert_called_once()
        self.root = plan
        task = plan/"tasks/0"
        task.mkdir()
        workflow.save(task/"start.json", dict(slurm="801"))
        self.assertEqual(self.scan()["counts"]["gcmc"], {"running": 1})
        (task/"retry-1").mkdir()
        workflow.save(task/"retry-1/result.json", dict(state="failed", reason="out of memory"))
        self.assertEqual(self.scan()["tasks"][0]["cause"], "memory")

    def test_remote_commands_without_ssh(self):
        bridge = self.root/"transport"
        bridge.write_text("#!/bin/sh\nexec python3 -I -B -\n")
        bridge.chmod(0o700)
        args = argparse.Namespace(host=None, bridge=bridge)
        self.assertEqual(cluster.remote(args, 'print("{}")'), {})
        plan = self.root/"demo"
        opts = argparse.Namespace(source=ROOT/"examples/toy", cpus=1, job_slots=2,
                                  minutes=15, run=plan, history=None)
        workflow.prepare(opts, workflow.inventory(opts.source, None))
        result = subprocess.check_output([sys.executable, "-B", ROOT/"scripts/submit.py",
                                          "--bridge", bridge, plan, plan], text=True)
        self.assertTrue(json.loads(result)["preview"])
        self.assertFalse((plan/"submission.lock").exists())


class Precision(unittest.TestCase):
    def test_weighted_widom(self):
        series = [0, -298*math.log(3)]*2
        expected = -298*math.log(2)
        self.assertAlmostEqual(validation.widom_mean(series, 298), expected)
        self.assertEqual(validation.widom_mean([-1e8]*4, 298), -1e8)
        blocks = "".join(f"Block[ {i}] 1.0\n" for i in range(4))
        mu = "".join(f"Block[ {i}] {x}\n" for i, x in enumerate(series))
        tail = (blocks + "Average Henry coefficient: 1 +/- 0.1 [mol/kg/Pa]\n"
                "Widom insertion chemical potential statistics:\n" + mu +
                f"Excess chemical potential: {expected} +/- 1 [K]\n"
                f"Excess chemical potential: {expected*0.008314462618} +/- 0.01 [kJ/mol]\n")
        c = dict(max_relative_error=0.2, temperature_K=298)
        metrics, flags = validation.statistics(tail, c, {"widom":"CO2"})
        self.assertEqual(flags, [])
        self.assertEqual(metrics["mu_ex"]["blocks"], 4)
        self.assertTrue(validation.statistics(tail.replace("1 +/-", "2 +/-"), c, {"widom":"CO2"})[1])

    def test_replica_flags(self):
        def row(seed, value):
            return dict(state="checked", seed=seed,
                        metrics=dict(Xe=dict(value=value, error=0.1, unit="mol/kg-framework")))
        self.assertEqual(replicas.compare([row(1, 2), row(2, 2.1)]), [])
        self.assertEqual(len(replicas.compare([row(1, 1), row(1, 2)])), 2)
        self.assertTrue(replicas.compare([row(1, 1), {"state":"failed"}]))
