"""Chhote, tez tests: parser, prompts, policy, subtitles chunking. `python -m pytest -q`"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from studio import policy, prompts, subtitles  # noqa: E402
from studio.script_parser import build_part, parse_script  # noqa: E402
from studio.story import Character, Location, Part, Segment, Story  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_stories_dir(tmp_path, monkeypatch):
    """Har test ke liye STORIES_DIR tmp me: asli stories/ me 't' jaisa kachra na bane."""
    from studio import config, story as story_mod
    monkeypatch.setattr(story_mod, "STORIES_DIR", tmp_path)
    monkeypatch.setattr(config, "STORIES_DIR", tmp_path)

SCRIPT = """TITLE: टेस्ट
NEW: Hero ko pehli baar phone aata hai aur woh jhooth bolta hai, ye naya hai.
END: Kya karta tum?
HOOK: Pehli line.

[SHOT clip] Close-up of Hero's eyes, dark room | motion: eyes open slowly
[SFX ring]
[HOLD 1.0]
पहली लाइन यहाँ है।
[SHOT image] Wide shot of the room
VILLAIN (phone): "दूसरी लाइन।"
तीसरी [SFX zip] लाइन।
[OVERLAY sms] Test SMS
(pause)
"""


def story() -> Story:
    st = Story(slug="t", title="T", narrator="hero")
    st.characters["hero"] = Character(name="Hero", aliases=["hero"], look="young man")
    st.characters["villain"] = Character(name="Villain", aliases=["villain"], face_visible=False,
                                         voice={"source": "sarvam", "speaker": "x", "filter": "telephone"})
    st.locations["room"] = Location(name="Room", aliases=["room"])
    st.style_lock = "LOCK"
    return st


def test_parse_basic():
    st = story()
    headers, shots, lines = parse_script(st, SCRIPT)
    assert headers["TITLE"] == "टेस्ट"
    assert [s.type for s in shots] == ["clip", "image"]
    assert shots[0].motion == "eyes open slowly"
    assert shots[0].characters == ["hero"] and shots[1].location == "room"
    assert len(lines) == 4  # hold + 3 lines
    assert lines[2].speaker == "villain" and "phone" in lines[2].mods


def test_build_part_ids_and_merge():
    st = story()
    p = build_part(st, 1, SCRIPT)
    ids = [s.id for s in p.segments]
    assert ids == ["h1", "l1", "l2", "l3"]
    assert p.segments[0].sfx[0].name == "ring" and p.segments[0].subtitle is False
    assert p.segments[3].sfx[0].name == "zip" and 0 < p.segments[3].sfx[0].at < p.segments[3].dur
    assert p.segments[3].overlays[0].kind == "sms" and p.segments[3].pause_after == 0.6
    assert p.segments[2].desat == 0.3  # villain face hidden -> desat
    # user ne zoom set kiya, re-import pe bachna chahiye
    p.segments[1].zoom = [1.2, 1.4]
    p.segments[1].image = "x.png"
    p2 = build_part(st, 1, SCRIPT, existing=p)
    assert p2.segments[1].zoom == [1.2, 1.4] and p2.segments[1].image == "x.png"


def test_prompts_have_style_lock_and_refs():
    st = story()
    p = build_part(st, 1, SCRIPT)
    packs = prompts.part_prompts(st, p)
    assert packs[0].image_prompt.endswith("LOCK")
    assert "Hero" in packs[0].image_prompt and packs[0].motion_prompt.startswith("eyes open slowly")
    assert packs[0].filename_image == "p01_shot01.png" and packs[0].filename_clip == "p01_shot01.mp4"


def test_chunking():
    ch = subtitles.chunk_text("सुबह 4 बजकर 7 मिनट... मेरी आँख एक चलती ट्रेन में खुली।")
    assert all(len(c.split()) <= 3 for c in ch)
    assert ch[-1].endswith("।")


def test_policy_banned_and_disclosure(tmp_path, monkeypatch):
    from studio import config, story as story_mod
    monkeypatch.setattr(story_mod, "STORIES_DIR", tmp_path)
    monkeypatch.setattr(config, "STORIES_DIR", tmp_path)
    st = story()
    st.ensure_dirs()
    st.save()
    p = build_part(st, 1, SCRIPT.replace("पहली लाइन यहाँ है।", "Dream11 pe haara।"))
    p.upload.synthetic_label = False
    rep = policy.evaluate(st, p)
    keys = {c.key: c for c in rep.checks}
    assert keys["banned_terms"].level == "red" and "dream11" in keys["banned_terms"].detail
    assert keys["disclosure"].level == "red"
    assert keys["motion_clips"].level == "red"
    assert rep.band == "red"
    assert "guarantee" in rep.disclaimer


def test_policy_distinct_episode_short_new():
    st = story()
    p = Part(part=1, new_event="chhota", segments=[Segment(id="l1", text="x")])
    import studio.policy as pol
    # story dir nahi hai, list_parts khaali -> others []
    rep = pol.evaluate(st, p)
    k = {c.key: c for c in rep.checks}
    assert k["distinct_episode"].level == "yellow"


def test_lint_catches_em_dash_and_long_lines():
    from studio import lint
    st = story()
    bad = SCRIPT.replace("पहली लाइन यहाँ है।", "Pehli line — yahan hai " + "bahut " * 20)
    issues = lint.lint_part(st, 1, bad)
    msgs = " | ".join(i.msg for i in issues)
    assert "em dash" in msgs and "words" in msgs
    assert any(i.level == "red" for i in issues)


def test_sticky_overlay_covers_rest_of_shot():
    st = story()
    sc = SCRIPT.replace("[OVERLAY sms] Test SMS", "[OVERLAY ticket+] A | B")
    sc += "Chauthi line." + chr(10) + "[SHOT image] Another room" + chr(10) + "Paanchvi line." + chr(10)
    p = build_part(st, 1, sc)
    kinds = [[o.kind for o in sg.overlays] for sg in p.segments]
    # l3 (overlay wali), l4 (same shot) = ticket; l5 (naya shot) = nahi
    assert kinds[-3] == ["ticket"] and kinds[-2] == ["ticket"] and kinds[-1] == []


def test_shot_reuse_and_punch():
    st = story()
    sc = SCRIPT + "[SHOT 1]" + chr(10) + "Wapas pehle shot pe. {punch}" + chr(10)
    p = build_part(st, 1, sc)
    last = p.segments[-1]
    assert last.shot == 1 and last.fx.get("punch") == 1.0 and "{punch}" not in last.text
    assert len(p.shots) == 2  # koi naya shot nahi bana


def test_overlay_pos_parsed():
    st = story()
    sc = SCRIPT.replace("[OVERLAY sms] Test SMS", "[OVERLAY sms bottom] Test SMS")
    p = build_part(st, 1, sc)
    ov = p.segments[3].overlays[0]
    assert ov.kind == "sms" and ov.pos == "bottom" and ov.text == "Test SMS"


def test_reimport_does_not_inherit_by_shifted_id():
    st = story()
    p1 = build_part(st, 1, SCRIPT)
    assert p1.segments[3].overlays and p1.segments[3].overlays[0].kind == "sms"
    # pehli line ke pehle nayi line judi -> IDs shift; sms overlay ab l4 (purani l3 wali text) pe hi rahe
    sc = SCRIPT.replace("[HOLD 1.0]", "[HOLD 1.0]" + chr(10) + "Nayi line.")
    p2 = build_part(st, 1, sc, existing=p1)
    kinds = {s.text: [o.kind for o in s.overlays] for s in p2.segments}
    assert kinds["Nayi line."] == [] and kinds["पहली लाइन यहाँ है।"] == []
    assert any(k == ["sms"] for k in kinds.values())


def test_standalone_cards():
    from studio import overlays
    html = overlays.tpl_title("Demo", 1, "Howrah Bridge", standalone=True)
    assert "Howrah Bridge" in html and "Part 1" not in html
    end = overlays.tpl_endcard("Q?", standalone=True)
    assert "agla part" not in end
    assert "agla part" in overlays.tpl_endcard("Q?")
