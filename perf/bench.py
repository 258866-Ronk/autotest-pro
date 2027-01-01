"""Run bounded, local-only JMeter comparisons. No login, API key or external DB."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from autotest.mock_server import MockAPI


def metrics(rows):
    if not rows:
        raise ValueError("No measured samples")
    elapsed = sorted(int(r["elapsed"]) for r in rows)
    start = min(int(r["timeStamp"]) for r in rows)
    end = max(int(r["timeStamp"]) + int(r["elapsed"]) for r in rows)
    good = sum(r["success"] == "true" and r["responseCode"] == "200" for r in rows)
    n = len(rows)
    if end <= start:
        raise ValueError("Sample window too short")
    return dict(samples=n, errors=n-good, error_pct=round((n-good)*100/n, 4),
                window_ms=end-start, tps=round(good*1000/(end-start), 2),
                mean_ms=round(sum(elapsed)/n, 3),
                **{f"p{k}_ms": elapsed[math.ceil(k*n/100)-1] for k in (50, 95, 99)})


def run(folder, users, samples, reuse, iteration):
    api = MockAPI()
    api.start()
    name = f"{iteration:02d}-{'reuse' if reuse else 'close'}-{users}"
    jtl = folder / (name + ".jtl")
    home = os.getenv("JMETER_HOME")
    exe = "jmeter.bat" if os.name == "nt" else "jmeter"
    cmd = str(Path(home) / "bin" / exe) if home else shutil.which(exe)
    try:
        if not cmd or not Path(cmd).is_file():
            raise RuntimeError("Set JMETER_HOME to Apache JMeter 5.6.3 or put its bin on PATH")
        args = [cmd, "-n", "-t", str(HERE/"orders.jmx"), "-l", str(jtl),
                "-j", str(folder/(name+".log")), f"-Jport={api.port}", f"-Jusers={users}",
                f"-Jloops={samples//users}", f"-Jreuse={str(reuse).lower()}",
                "-Jhttpclient4.retrycount=0", "-Jjmeter.save.saveservice.output_format=csv",
                "-Jjmeter.save.saveservice.timestamp_format=ms", "-Jsampleresult.timestamp.start=true",
                "-Jjmeter.save.saveservice.print_field_names=true", "-Jjmeter.save.saveservice.default_delimiter=,"]
        with (folder/(name+".txt")).open("w", encoding="utf-8") as log:
            subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180, cwd=folder)
        with jtl.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        warm = [r for r in rows if r["label"] == "warmup"]
        measured = [r for r in rows if r["label"] == "measure"]
        with api.orders.lock:
            count, keys, valid = api.orders.db.execute(
                """SELECT COUNT(*),COUNT(DISTINCT request_key),
                   SUM(amount=250 AND status='CREATED') FROM orders""").fetchone()
        data = metrics(measured)
        good = (len(rows) == samples + users*10 == count == keys == valid
                and len(measured) == samples and len(warm) == users*10
                and all(r["success"] == "true" and r["responseCode"] == "200" for r in warm)
                and data["errors"] == 0)
        return dict(file=jtl.name, users=users, reuse=reuse, iteration=iteration,
                    warmup=len(warm), db_rows=count, unique_keys=keys, valid_rows=valid, ok=good, **data)
    finally:
        api.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=HERE.parent/"reports"/datetime.now().strftime("load-%Y%m%d-%H%M%S"))
    p.add_argument("--rounds", type=int, choices=(1, 2, 3), default=1)
    p.add_argument("--quick", action="store_true", help="single smoke test only")
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    print("Reports:", out, flush=True)
    result = dict(utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                  os=platform.system(), cpu_visible=os.cpu_count(), runs=[])
    cases = [(10, True)] if args.quick else [(1, True), (10, True), (30, False), (30, True)]
    for i in range(1, args.rounds+1):
        for n, keep in (cases if i % 2 else cases[::-1]):
            row = run(out, n, 300 if args.quick else 3000, keep, i)
            result["runs"].append(row)
            (out/"summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(row, flush=True)
    return 0 if all(x["ok"] for x in result["runs"]) else 1


if __name__ == "__main__":
    sys.exit(main())
