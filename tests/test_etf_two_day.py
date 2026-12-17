"""End-to-end tests; no third-party test framework required."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "etf_two_day.py"
EX = ROOT / "examples" / "two_day"


class AuditTests(unittest.TestCase):
    def cli(self, a=None, b=None, *opts):
        return subprocess.run([sys.executable, str(CLI), str(a or EX/"previous.csv"),
                               str(b or EX/"current.csv"), "--json", *opts],capture_output=True,text=True)

    def test_all_nine(self):
        p=self.cli(None,None,"--roster",str(EX/"roster.json"),"--sample")
        self.assertEqual(p.returncode,0,p.stderr)
        out=json.loads(p.stdout)
        self.assertEqual(out["source"],"虚构样例")
        self.assertEqual(len(out["cards"]),9)
        for c in out["cards"]:
            self.assertEqual(c["status"],"ROSTER_MATCH")
            self.assertEqual(c["pcr"]["volume"]["previous"]["call"],60)
            self.assertEqual(c["pcr"]["volume"]["current"]["put"],40)
            self.assertAlmostEqual(float(c["iv_pp"]["weights"]),2.4)
            self.assertAlmostEqual(float(c["iv_pp"]["within"]),0)
            self.assertEqual(len(c["adjusted"]),1)

    def changed(self, fn, *opts):
        with tempfile.TemporaryDirectory() as tmp:
            with (EX/"current.csv").open() as inp:
                reader=csv.DictReader(inp); rows=list(reader); fields=reader.fieldnames
            rows=fn(rows)
            target=Path(tmp)/"custom.csv"
            with target.open("w",newline="") as out:
                wr=csv.DictWriter(out,fieldnames=fields);wr.writeheader();wr.writerows(rows)
            return self.cli(None,target,"--symbol","510050",*opts)

    def test_missing(self):
        p=self.changed(lambda rows:rows[1:])
        self.assertEqual(p.returncode,2); c=json.loads(p.stdout)["cards"][0]
        self.assertEqual(c["status"],"BLOCKED"); self.assertIsNone(c["iv_pp"])

    def test_unverified(self):
        self.assertEqual(json.loads(self.cli().stdout)["cards"][0]["status"],"PROVISIONAL")

    def test_zero_denominator(self):
        p=self.changed(lambda rows:[dict(r,volume="0") if r["side"]=="C" else r for r in rows])
        c=json.loads(p.stdout)["cards"][0]
        self.assertIsNone(c["pcr"]["volume"]["current"]["ratio"])
        self.assertIsNone(c["pcr"]["volume"]["log_contributions"])

    def test_mixed_methods_or_optional_iv(self):
        for r in ["", "OTHER_V2"]:
            p=self.changed(lambda rows:[dict(rows[0],iv_method=r)]+rows[1:])
            self.assertIsNone(json.loads(p.stdout)["cards"][0]["iv_pp"])
        p=self.changed(lambda rows:[dict(r,iv_pct="") for r in rows])
        self.assertIsNone(json.loads(p.stdout)["cards"][0]["iv_pp"])

    def test_duplicate_nan_stale_gap(self):
        for change in (lambda rows:rows+[rows[0]],lambda rows:[dict(rows[0],volume="NaN")]+rows[1:],
                       lambda rows:[dict(rows[0],asof="2026-12-16")]+rows[1:],
                       lambda rows:[dict(r,date="2026-12-21") for r in rows]):
            self.assertEqual(self.changed(change).returncode,2)

    def test_quote_iv_and_timestamps(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location("audit_card",CLI)
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        from datetime import date,timedelta
        from math import erf,exp,sqrt
        dt=date(2026,12,17); expiry=dt+timedelta(days=30); t=30/365
        phi=lambda z:(1+erf(z/sqrt(2)))/2
        d1=(.02+.20**2/2)*t/(.2*sqrt(t));d2=d1-.2*sqrt(t)
        for side in ["C","P"]:
            mid=3*phi(d1)-3*exp(-.02*t)*phi(d2) if side=="C" else 3*exp(-.02*t)*phi(-d2)-3*phi(-d1)
            r=dict(side=side,bid=str(mid-.001),ask=str(mid+.001),spot="3",strike="3",
                   quote_ts="2026-12-17T15:00:00+08:00",spot_ts="2026-12-17T15:00:00+08:00")
            self.assertAlmostEqual(float(mod.quote_iv(r,dt,expiry)),20,places=7)
            self.assertIsNone(mod.quote_iv(dict(r,spot_ts="2026-12-17T14:30:00+08:00"),dt,expiry))
            self.assertIsNone(mod.quote_iv(dict(r,bid="4"),dt,expiry))

    def test_mix_and_new_month(self):
        def add(rows):
            return [dict(rows[0],iv_pct="14")]+rows[1:]+[dict(rows[0],code="99888888",expiry="2027-02-24",iv_pct="25")]
        p=self.changed(add)
        v=json.loads(p.stdout)["cards"][0]["iv_pp"]
        self.assertNotEqual(float(v["sample_entry_exit"]),0)
        self.assertAlmostEqual(float(v["delta"]),sum(float(v[k]) for k in ("within","weights","sample_entry_exit")))

    def test_roster_rejects_extra_contract(self):
        p=self.changed(lambda rows:rows+[dict(rows[0],code="99888888")],"--roster",str(EX/"roster.json"))
        self.assertEqual(p.returncode,2)

if __name__=="__main__": unittest.main()
