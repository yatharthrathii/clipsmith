"""ffmpeg wrappers: duration, probe, frame streaming, silence detect, audio filters."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Iterator

from PIL import Image

from .config import ffmpeg_exe

FFMPEG = ffmpeg_exe()
_DUR_RE = re.compile(r"Duration: (\d+):(\d+):([\d.]+)")
_VID_RE = re.compile(r"Video: .*?(\d{2,5})x(\d{2,5}).*?([\d.]+) fps")


def _run(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run([FFMPEG, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="ignore", timeout=timeout)


def duration(path: Path | str) -> float | None:
    r = _run(["-i", str(path)])
    m = _DUR_RE.search(r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


def probe_video(path: Path | str) -> dict:
    r = _run(["-i", str(path)])
    d = _DUR_RE.search(r.stderr)
    v = _VID_RE.search(r.stderr)
    return {
        "duration": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else None,
        "width": int(v[1]) if v else None,
        "height": int(v[2]) if v else None,
        "fps": float(v[3]) if v else None,
        "has_audio": "Audio:" in r.stderr,
    }


def iter_frames(path: Path | str, fps: int, w: int, h: int, start: float = 0.0,
                max_dur: float | None = None, rate: float = 1.0) -> Iterator[Image.Image]:
    """Video ko cover-fit karke w x h RGB frames stream karo. rate < 1 = slow motion."""
    pts = f"setpts=PTS/{rate:.4f}," if rate and abs(rate - 1.0) > 0.01 else ""
    vf = (f"{pts}scale={w}:{h}:force_original_aspect_ratio=increase,"
          f"crop={w}:{h},fps={fps},format=rgb24")
    args = [FFMPEG, "-v", "error"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(path)]
    if max_dur:
        args += ["-t", f"{max_dur:.3f}"]
    args += ["-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = w * h * 3
    try:
        while True:
            buf = proc.stdout.read(n)
            if len(buf) < n:
                break
            yield Image.frombytes("RGB", (w, h), buf)
    finally:
        proc.stdout.close()
        proc.wait()


def silence_split(path: Path | str, noise_db: float = -35.0, min_silence: float = 0.45,
                  pad: float = 0.12) -> list[tuple[float, float]]:
    """Ek lambi recording ko bolne wale tukdon me baanto -> [(start, end)]."""
    total = duration(path) or 0.0
    r = _run(["-i", str(path), "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
              "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    # speech = jo silence ke beech me hai
    segs, cur = [], 0.0
    for s, e in zip(starts, ends):
        if s - cur > 0.25:
            segs.append((max(0.0, cur - pad), min(total, s + pad)))
        cur = e
    if total - cur > 0.25:
        segs.append((max(0.0, cur - pad), total))
    return segs


def cut_audio(src: Path | str, dst: Path | str, start: float, end: float) -> None:
    _run(["-y", "-accurate_seek", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(src),
          "-af", "afade=t=in:d=0.02,afade=t=out:st=%.3f:d=0.03" % max(0.0, end - start - 0.03),
          "-c:a", "libmp3lame", "-q:a", "2", str(dst)])


AUDIO_FILTERS = {
    "telephone": "highpass=f=320,lowpass=f=3300,acompressor=threshold=-18dB:ratio=4:attack=5:release=60,"
                 "aecho=0.8:0.6:12:0.18,volume=1.4",
    "whisper": "highpass=f=200,lowpass=f=6000,acompressor=threshold=-24dB:ratio=3,volume=1.2",
    "radio": "highpass=f=400,lowpass=f=2800,acrusher=bits=8:mix=0.15,volume=1.4",
    "clean": "highpass=f=80,afftdn=nf=-25,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,"
             "loudnorm=I=-16:TP=-1.5:LRA=11",
}


def apply_audio_filter(src: Path | str, dst: Path | str, kind: str) -> None:
    af = AUDIO_FILTERS.get(kind)
    if not af:
        raise ValueError(f"Unknown audio filter: {kind}")
    r = _run(["-y", "-i", str(src), "-af", af, "-c:a", "libmp3lame", "-q:a", "2", str(dst)])
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])


def change_tempo(src: Path | str, dst: Path | str, tempo: float) -> None:
    """Pitch same, speed x tempo (0.5-2.0), halka silence trim shuru/aakhir me."""
    af = f"atempo={tempo:.3f},silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12,areverse"
    r = _run(["-y", "-i", str(src), "-af", af, "-c:a", "libmp3lame", "-q:a", "2", str(dst)])
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])


def finish_voice(src: Path | str, dst: Path | str, tempo: float = 1.0, gain_db: float = 0.0, trim: bool = True) -> None:
    """TTS line ka aakhri pass: aage/peeche ki chuppi kaato, tempo, gain (+ limiter). Ek hi encode."""
    af = []
    if abs(tempo - 1.0) > 0.01:
        af.append(f"atempo={tempo:.3f}")
    if trim:
        af += ["silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05", "areverse",
               "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.12", "areverse"]
    if abs(gain_db) > 0.05:
        af += [f"volume={gain_db:.2f}dB", "alimiter=limit=0.95"]
    args = ["-y", "-i", str(src)] + (["-af", ",".join(af)] if af else []) + ["-c:a", "libmp3lame", "-q:a", "2", str(dst)]
    r = _run(args)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])


def wav_to_mp3(src: Path | str, dst: Path | str) -> None:
    _run(["-y", "-i", str(src), "-c:a", "libmp3lame", "-q:a", "2", str(dst)])


def make_thumbnail_frame(video: Path | str, at: float, out: Path | str) -> None:
    _run(["-y", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(out)])


def recut_clip(src: Path | str, ranges: list[list[float]]) -> Path:
    """Clip ke tukde [[start, end], ...] (seconds) naye order me jodo (cold open: ghatna pehle), bina Blender re-render.
    Cache .cache/recut/. Clip ka meta (labels/cuts/sfx) bhi naye frames pe remap hota hai."""
    import hashlib
    import json
    from .config import CACHE_DIR
    src = Path(src)
    st = src.stat()
    sig = hashlib.sha1(f"{src}|{st.st_size}|{int(st.st_mtime)}|{ranges}".encode("utf-8")).hexdigest()[:12]
    out = CACHE_DIR / "recut" / f"{src.stem}_{sig}.mp4"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        fc = "".join(f"[0:v]trim=start={a:.4f}:end={b:.4f},setpts=PTS-STARTPTS[v{i}];" for i, (a, b) in enumerate(ranges))
        fc += "".join(f"[v{i}]" for i in range(len(ranges))) + f"concat=n={len(ranges)}:v=1:a=0[v]"
        r = _run(["-y", "-i", str(src), "-filter_complex", fc, "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "16",
                  "-pix_fmt", "yuv420p", str(out)])
        if r.returncode != 0 or not out.exists():
            raise RuntimeError("recut fail: " + r.stderr[-600:])
    mp = src.with_suffix(".meta.json")
    if mp.exists():
        from .labels import remap_meta
        try:
            out.with_suffix(".meta.json").write_text(
                json.dumps(remap_meta(json.loads(mp.read_text(encoding="utf-8")), ranges)), encoding="utf-8")
        except (OSError, ValueError):
            pass
    return out


def loudness(path: Path | str) -> float | None:
    """Integrated loudness (LUFS, EBU R128)."""
    r = _run(["-hide_banner", "-i", str(path), "-af", "ebur128=framelog=quiet", "-f", "null", "-"])
    m = re.findall(r"I:\s+([\-\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None
