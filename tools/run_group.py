"""Runs the scrapers of a group side by side: they read different sites, so none has to wait.

    python tools/run_group.py "ashby,greenhouse,applicantpro+isolved"   (+ = one after the other)
"""
import glob
import os
import shutil
import subprocess
import sys
import time


def main(group):
    start, running, failed = time.time(), {}, []
    os.makedirs("output", exist_ok=True)
    for i, names in enumerate(group.split(",")):
        folder = f"output_{i}"
        log = open(f"{folder}.log", "w", encoding="utf-8")
        running[names] = (folder, subprocess.Popen(
            [sys.executable, "-u", "scrap.py", names.replace("+", ",")], stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "OUTPUT_DIR": folder, "COLUMNS": "100"}))
    number = 0
    while running:
        time.sleep(5)
        for names, (folder, process) in list(running.items()):
            if process.poll() is None:
                continue
            del running[names]
            print(f"\n######## {names}: {(time.time() - start) / 60:.0f} min, exit code {process.returncode}")
            with open(f"{folder}.log", encoding="utf-8", errors="replace") as f:
                # the live dashboard is left out of the log, its last state is in the summary
                print("".join(line for line in f if line[:1] not in "│┃┏┡└├╭╰ \n"), flush=True)
            chunks = sorted(glob.glob(os.path.join(folder, "chunk_*.json.gz")))
            if process.returncode or not chunks:
                failed.append(names)
            for chunk in chunks:
                number += 1
                shutil.move(chunk, f"output/chunk_{number:04d}.json.gz")
    if failed:
        print(f"NO JOBS FROM: {', '.join(failed)}")
    if not number:
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1])
