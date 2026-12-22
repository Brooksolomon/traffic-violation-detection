"""Build the read-only demo: the dashboard plus saved results, as a folder ready to deploy.

  python tools/build_demo.py            # writes data/demo/ (not in git: it contains footage)

Needs data/jobs and data/evidence from earlier runs, and `npm install` done in web/.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from tvd.api.job_store import job_checks

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo"
SITE = OUT / "site"

# Finished jobs to show. Left out: duplicates and scans that flagged nothing because no rule applied.
JOBS = [
    "20261220-153909-5c83", "20261220-153912-f6c9", "20261220-153913-12da",   # Pensacola red light
    "20261220-153917-7bb6", "20261220-153918-e984", "20261220-181358-206f",
    "20261220-181400-e21b", "20261220-181401-b3c1",
    "20261220-185549-dd24", "20261220-185550-9619", "20261220-185552-94a8",   # Irving wrong way
    "20261220-185553-77dc",
    "20261220-224400-e7fc",                                                   # roundabout illegal turn
    "20261221-115801-1ba4", "20261221-115801-236b", "20261221-115801-bb06",   # yellow box illegal stop
    "20261104-014147-c4db", "20261104-015018-2316", "20261217-133321-d0dd",   # AGH plates
    "20261221-131108-263c",                                                   # Addis plates, own footage
]
PRIVATE = ("video_path", "trace")  # server paths


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False))


def main() -> None:
    os.chdir(ROOT)  # job_checks reads calibrations/ relative to here
    for name in ("site", "Dockerfile", "Caddyfile", "start.sh", "README.md"):  # keeps data/demo/.git
        p = OUT / name
        shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run(["npm", "run", "build", "--", "--outDir", str(SITE), "--emptyOutDir"], cwd=ROOT / "web",
                   env={**os.environ, "VITE_DEMO": "1"}, check=True)

    listing, violations = [], []
    for jid in JOBS:
        src = ROOT / "data" / "jobs" / jid
        job = {k: v for k, v in json.loads((src / "job.json").read_text()).items() if k not in PRIVATE}
        if job["status"] != "done":
            raise SystemExit(f"{jid} is {job['status']}, not done")
        job["options"] = {k: job["options"].get(k) for k in ("calibration", "stride", "ethiopian_format")}
        res = job["result"]
        if "video" in res:
            res["video"] = job["filename"]
        dst = SITE / "demo" / "jobs" / jid
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("job.json*"))
        write(dst / "job.json", job)
        listing.append({**{k: v for k, v in job.items() if k != "result"}, "checks": job_checks(job),
                        "flagged": res.get("candidates") if job["mode"] == "violations" else None})
        for p in sorted((ROOT / "data" / "evidence" / jid).glob("*/candidate.json")):
            c = json.loads(p.read_text())
            violations.append(c)
            for a in c["assets"]:
                to = SITE / "demo" / "evidence" / c["id"] / a["file"]
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p.parent / a["file"], to)

    write(SITE / "demo" / "jobs.json", sorted(listing, key=lambda j: j["created"], reverse=True))
    write(SITE / "demo" / "violations.json", sorted(violations, key=lambda c: -c["confidence"]))
    for f in (ROOT / "demo").iterdir():
        shutil.copy2(f, OUT / f.name)
    mb = sum(f.stat().st_size for f in SITE.rglob("*") if f.is_file()) / 1e6
    print(f"{len(listing)} jobs, {len(violations)} violations, {mb:.0f} MB in {OUT}")


if __name__ == "__main__":
    main()
