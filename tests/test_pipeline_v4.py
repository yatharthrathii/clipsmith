"""Pipeline v4 (Nov 11 2026): clip meta (labels/cuts/sfx), mini captions, import me fields ka bachna, lambai ka gate,
export naam, sfx library resolution. Koi Chrome/Blender/ffmpeg nahi chahiye. `python -m pytest -q`"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from studio import check, labels, sfxlib, subtitles  # noqa: E402
from studio.cli import export_name  # noqa: E402
from studio.script_parser import build_part  # noqa: E402
from studio.story import Character, Part, Story, load_part, save_part  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    from studio import config, story as story_mod
    monkeypatch.setattr(story_mod, "STORIES_DIR", tmp_path)
    monkeypatch.setattr(config, "STORIES_DIR", tmp_path)


SCRIPT = """TITLE: Lift Ka Taar Toot Jaaye Toh? Neeche Giregi
NEW: Log sochte hain lift seedhi giregi; sach: safety brake rail pakad leta hai, ye naya hai.
HOOK: Taar toota, ab?

[SHOT clip] Lift cabin, cable snaps | motion: hard cut
[SFX wind_howl 0 v=0.3]
पहली लाइन यहाँ है और थोड़ी लंबी है। {bottom}
>> TAAR TOOTA | NEECHE? | *RUKEGI?*
[SHOT clip] Brake grabs the rail
दूसरी लाइन। {bottom}
>> *BRAKE* LAGA
"""


def story() -> Story:
    st = Story(slug="t", title="T", narrator="hero", kind="explainer", style="reel", text_style="comic", ai_visuals=False)
    st.characters["hero"] = Character(name="Narrator", aliases=["hero"])
    return st


def test_import_keeps_manual_fields():
    """Re-import pe haath se set fields (sim, watermark, title_until, upload tags/pinned, notes, extras) nahi udne chahiye."""
    st = story()
    p = build_part(st, 1, SCRIPT)
    p.sim = "ep99_x.py"
    p.watermark = False
    p.title_until = 0.0
    p.notes = "belief before/after"
    p.upload.synthetic_label = False
    p.upload.description = "desc + sources"
    p.upload.tags = ["lift", "cable"]
    p.upload.pinned_comment = "Tumhara guess?"
    save_part(st, p)
    raw = json.loads(st.part_json(1).read_text(encoding="utf-8"))
    raw["kuch_bhi_extra"] = {"a": 1}                       # model me nahi hai, phir bhi bachna chahiye
    raw["upload"]["insta_caption"] = "insta wala"
    st.part_json(1).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    p2 = build_part(st, 1, SCRIPT.replace("दूसरी लाइन।", "दूसरी लाइन बदली।"), existing=load_part(st, 1))
    save_part(st, p2)
    p3 = load_part(st, 1)
    assert p3.sim == "ep99_x.py" and p3.watermark is False and p3.title_until == 0.0
    assert p3.notes == "belief before/after"
    assert p3.upload.synthetic_label is False and p3.upload.tags == ["lift", "cable"]
    assert p3.upload.pinned_comment == "Tumhara guess?" and p3.upload.description == "desc + sources"
    assert p3.model_extra["kuch_bhi_extra"] == {"a": 1}
    assert p3.upload.model_extra["insta_caption"] == "insta wala"
    assert p3.segments[1].text == "दूसरी लाइन बदली।"


def test_export_name_is_title_only():
    assert export_name("Burj Khalifa Pe 700 m Upar Crane Kaise Pahunchi? Aur Neeche Kaise Aayi?") == \
        "Burj Khalifa Pe 700 m Upar Crane Kaise Pahunchi"
    assert export_name("Car Pe 11,000 Volt Ka Taar Gire Toh Andar Wale Bachenge? Bahar Nikalte Hi Maut") == \
        "Car Pe 11000 Volt Ka Taar Gire Toh Andar Wale Bachenge"
    assert export_name("Taj Mahal Zameen Pe Nahi, 42 Kuon Pe Khada Hai. Yamuna Sookhi Toh?") == \
        "Taj Mahal Zameen Pe Nahi 42 Kuon Pe Khada Hai"
    assert "reel" not in export_name("Kuch Bhi").lower()
    assert export_name("2.5 bar: kya hoga") == "2.5 bar kya hoga"      # number ka dot bachta hai, ':' Windows me galat


def test_mini_caption_words_and_separator():
    small = "HELICOPTER? | BADI CRANE? | YA KHUD?"
    assert subtitles.doc_word_count(small, mini=True) == 5          # '|' shabd nahi
    assert subtitles.doc_word_count(small, mini=False) == 7
    h0 = subtitles._doc_words(small, 0, False, mini=True)
    assert h0.count('class="w hid"') == 5 and h0.count("sep hid") == 2     # head-only state: sab chhupe
    h2 = subtitles._doc_words(small, 2, True, mini=True)                   # "HELICOPTER?" + "BADI" dikhe
    assert h2.count("sep hid") == 1 and 'class="w new"' in h2
    hh = subtitles._doc_words("JACK NE *6 m UPAR* DHAKELA", 5, False, mini=True)
    assert hh.count('class="hl"') == 3 and "*" not in hh


def test_meta_remap_for_recut():
    """Cold open: clip ke tukde naye order me -> labels/cuts/sfx ke frames bhi naye."""
    meta = {"v": 1, "fps": 30, "frames": 240, "cuts": [61, 132], "sfx": [{"f": 70, "name": "x", "vol": 0.5}],
            "labels": [{"id": "a", "text": "700 m", "kind": "num", "f0": 61, "f1": 131, "fx": 0.3, "fy": 0.3,
                        "track": {"61": [0.5, 0.5], "100": [0.6, 0.5]}}]}
    out = labels.remap_meta(meta, [[2.0, 4.0], [0.0, 2.0], [4.0, 8.0]])      # 2-4 s wala hissa sabse pehle
    assert out["frames"] == 240
    lab = out["labels"][0]
    assert lab["f0"] == 1 and lab["f1"] == 60                 # label ab shuru me (frame 61-120 -> 1-60), 121+ wala hissa alag tukda
    assert lab["track"]["1"] == [0.5, 0.5] and lab["track"]["40"] == [0.6, 0.5]
    assert out["sfx"][0]["f"] == 10
    assert 61 in out["cuts"] and 121 in out["cuts"]          # tukdon ki seemayein = naye cuts


def test_meta_merge_tracks():
    a = {"fps": 30, "labels": [{"id": "t", "text": "TIE", "track": {"1": [0.1, 0.1]}}], "cuts": [40]}
    b = {"fps": 30, "labels": [{"id": "t", "text": "TIE", "track": {"21": [0.2, 0.2]}}], "cuts": [40]}
    m = labels.merge_meta([a, b])
    assert m["labels"][0]["track"] == {"1": [0.1, 0.1], "21": [0.2, 0.2]}


def test_label_target_interpolates():
    from PIL import Image
    li = labels.LabelInst(id="x", kind="txt", text="X", t0=1.0, t1=3.0, img=Image.new("RGBA", (10, 10)), xy=(0, 0),
                          clip_t0=1.0, rate=1.0, fps=30.0, track={1: (0.0, 0.0), 31: (1.0, 0.5)})
    x, y = li.target(1.5, 1000, 1000)                     # 0.5 s = frame 16 = aadha raasta
    assert abs(x - 500) < 2 and abs(y - 250) < 2
    li2 = labels.LabelInst(id="y", kind="txt", text="Y", t0=0.0, t1=1.0, img=Image.new("RGBA", (10, 10)), xy=(0, 0),
                           clip_t0=0.0, rate=1.0, fps=30.0)
    assert li2.target(0.5, 100, 100) is None


def test_length_gate_predicts_and_flags():
    st = story()
    st.defaults.max_sec = 45.0
    st.defaults.voice_gap = 0.15
    p = Part(part=1)
    from studio.story import Segment
    p.segments = [Segment(id=f"l{i}", text=" ".join(["शब्द"] * 30)) for i in range(1, 8)]     # 210 shabd
    d = check.predict_seconds(st, p, rate=3.7)
    assert 57 < d["seconds"] < 59 and d["over"] > 12 and d["cut_words"] > 40
    assert "TOO LONG" in check.format_length(d)
    p.segments = p.segments[:4]
    d2 = check.predict_seconds(st, p, rate=3.7)
    assert "over" not in d2


def test_sfx_resolve_prefers_real_then_lib_then_synth(tmp_path, monkeypatch):
    st = story()
    st.ensure_dirs()
    d = st.dir / "06-sfx-music"
    d.mkdir(parents=True, exist_ok=True)
    (d / "wind_howl.wav").write_bytes(b"synth")
    (d / "low_drone.wav").write_bytes(b"synth")
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "wind_strong.wav").write_bytes(b"real")
    monkeypatch.setattr(sfxlib, "LIB_DIR", lib)
    monkeypatch.setattr(sfxlib, "_MAP", {"alias": {"wind_howl": "wind_strong", "low_drone": ""}, "catalog": {}})
    assert sfxlib.resolve(st, "wind_howl").read_bytes() == b"real"          # alias -> asli recording
    assert sfxlib.source_of(st, "wind_howl") == "lib"
    assert sfxlib.resolve(st, "wind_howl", use_lib=False).read_bytes() == b"synth"
    assert sfxlib.resolve(st, "low_drone").read_bytes() == b"synth"         # alias "" = jaan-boojh ke synth
    (d / "real").mkdir()
    (d / "real" / "wind_howl.wav").write_bytes(b"mine")
    assert sfxlib.resolve(st, "wind_howl").read_bytes() == b"mine"          # story ka apna sabse upar
    assert sfxlib.resolve(st, "nahi_hai") is None and sfxlib.source_of(st, "nahi_hai") == "missing"
