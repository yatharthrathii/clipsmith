"""Chunked Blender render (GPU crash/leak se bachne ke liye): har shot ko N-frame chunks me alag Blender process se render karo,
frames ek jagah jodo, ffmpeg se mp4, phir 05-clips me copy. Resume: jo chunk ke frames pehle se hain, skip.

    python -m studio.render_chunks <slug> <part> [--chunk 40] [--shots a,b] [--extra "--lowmem"]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import blender
from .story import load_part, load_story


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("part", type=int)
    ap.add_argument("--chunk", type=int, default=40)
    ap.add_argument("--shots", default="")
    ap.add_argument("--extra", default="--lowmem")
    ap.add_argument("--retries", type=int, default=3)
    a = ap.parse_args()
    st = load_story(a.slug)
    p = load_part(st, a.part)
    script = p.sim
    out = blender.out_dir(st, p, "final")
    out.mkdir(parents=True, exist_ok=True)
    tm = blender.shot_timing(st, p)
    frames = {d["i"]: d["frames"] for d in tm["shots"]}
    shots = blender.sim_shots(script)
    want = [x for x in a.shots.split(",") if x]
    ffmpeg = blender.ffmpeg_exe()
    t_all = time.time()
    for i, (name, _f) in enumerate(shots, start=1):
        if want and name not in want:
            continue
        n = frames.get(i)
        if not n:
            print(f"[chunks] {name}: no timing, skipped", flush=True)
            continue
        fdir = out / f"{name}_frames"
        fdir.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        def render_chunk(a0, b0):
            cdir = out / f"_chunk_{name}"
            for attempt in range(1, a.retries + 1):
                if cdir.exists():
                    shutil.rmtree(cdir, ignore_errors=True)
                t1 = time.time()
                rc = blender.run_sim(script, cdir, quality="final", shots=[name], stills=False,
                                     log=lambda s: print(s, flush=True) if (s.startswith("[mem]") or "Traceback" in s or "Error" in s) else None,
                                     extra=["--range", f"{a0},{b0}"] + a.extra.split())
                src = cdir / f"{name}_frames"
                got = sorted(src.glob("f_*.png")) if src.exists() else []
                ok = rc == 0 and len(got) >= (b0 - a0 + 1)
                for f in got:
                    shutil.move(str(f), str(fdir / f.name))
                hint = " (137 = killed by the RAM watchdog: close other apps)" if rc == 137 and attempt == 1 else ""
                print(f"[chunks] {name} {a0}-{b0}: rc={rc} frames={len(got)} {time.time() - t1:.0f}s"
                      f"{'' if ok else f' RETRY {attempt}'}{hint}", flush=True)
                if ok:
                    return True
            print(f"[chunks] {name} {a0}-{b0}: FAIL after {a.retries}", flush=True)
            return False

        def todo():
            return [(a0, min(n, a0 + a.chunk - 1)) for a0 in range(1, n + 1, a.chunk)
                    if not all((fdir / f"f_{f:04d}.png").exists() for f in range(a0, min(n, a0 + a.chunk - 1) + 1))]

        failed = [c for c in todo() if not render_chunk(*c)]
        if failed:                               # one more round after a pause (RAM / GPU often recovers)
            print(f"[chunks] {name}: {len(failed)} chunk(s) failed, retrying once more in 20 s", flush=True)
            time.sleep(20)
            for c in todo():
                render_chunk(*c)
        missing = [f for f in range(1, n + 1) if not (fdir / f"f_{f:04d}.png").exists()]
        if missing:
            print(f"[chunks] {name}: {len(missing)} frames missing, no mp4. Run the same command again: it resumes "
                  f"and renders only the missing frames.", flush=True)
            continue
        mp4 = out / f"{name}.mp4"
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", "30", "-i", str(fdir / "f_%04d.png"),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(mp4)], check=True)
        print(f"[chunks] {name}: encoded {mp4.name} ({n} f, {time.time() - t0:.0f}s)", flush=True)
    # labels / frame-sync sfx / cuts: a short Blender pass (no render), meta copied next to the clips
    try:
        mo = blender.out_dir(st, p, "meta")
        rc = blender.run_sim(script, mo, quality="test", shots=want or None, stills=False,
                             log=lambda s: print(s, flush=True) if s.startswith(("[ex] meta", "[mem]")) or "Traceback" in s or "Error" in s else None,
                             extra=["--metaonly", "--nosweep"])
        for mf in mo.glob("*.meta.json"):
            (out / mf.name).write_bytes(mf.read_bytes())
        print(f"[chunks] meta pass rc={rc}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[chunks] meta pass fail: {e}", flush=True)
    print("[chunks] clips:", blender.collect_clips(st, p, out, script), flush=True)
    print(f"[chunks] done {time.time() - t_all:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
