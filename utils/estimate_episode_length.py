"""
Estimate how long each episode takes, per scene, from the dialog JSONs.

    python utils/estimate_episode_length.py            # the short versions (5 interviews)
    python utils/estimate_episode_length.py --full     # the full versions
    python utils/estimate_episode_length.py --three    # the 3-interview versions
    python utils/estimate_episode_length.py --four     # the 4-interview versions
    python utils/estimate_episode_length.py --scenes   # also list every scene

Rough model of a run on the robot:
- speech: SPEECH_CHARS_PER_SEC characters per second, plus LINE_OVERHEAD_SEC per line (TTS request,
  animation start, pause after speaking);
- a question to the children: the question, plus ANSWER_SEC for listening and the answer;
- a branch: the average of its cases (e.g. the 30 s extra time only counts half);
- chats and interviews: their "duration" limit (they often end a little earlier);
- an ask_llm summary: LLM_SUMMARY_SEC; sound effects: their real length; pauses: their length.
"""
import json
import re
import sys
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JSON_DIR = REPO / "RobotDetective_Narrative_Jsons"
RUNNERS = {
    1: "Episode_1_NAO.py",
    2: "Episode_2_gigagiebels.py",
    3: "Episode_3_kapotte_intercom.py",
    4: "Episode_4_parkietenplaag.py",
}
SPEECH_CHARS_PER_SEC = 14
LINE_OVERHEAD_SEC = 2.5
ANSWER_SEC = 6
LLM_SUMMARY_SEC = 12
LAST_QUESTION_SEC = 30


def runner_settings(episode):
    src = (REPO / "RobotDetectiveEpisodeScripts" / RUNNERS[episode]).read_text(encoding="utf-8")
    files = re.findall(r'"(Episode_\w+?\.json)"', src)
    short = True
    agenda_block = re.search(r"(?:session_agenda|SESSION_AGENDA) = \[(.*?)\n\s*\]", src, re.S).group(1)
    # Scenes commented out in the runner (e.g. while testing) are counted too, and reported.
    agenda = re.findall(r'^\s*#?\s*"(Ep\d+_[^"]+)"', agenda_block, re.M)
    commented = re.findall(r'^\s*#\s*"(Ep\d+_[^"]+)"', agenda_block, re.M)
    return files, short, agenda, commented


def sound_seconds(path):
    try:
        with wave.open(str(REPO / path)) as w:
            return w.getnframes() / w.getframerate()
    except Exception:
        return 3.0


def speech(text):
    return len(text or "") / SPEECH_CHARS_PER_SEC + LINE_OVERHEAD_SEC


def moves_seconds(moves):
    total = 0.0
    for m in moves:
        t = m.get("type")
        if t == "say":
            total += speech(m.get("text"))
        elif t in ("ask_open", "ask_yesno", "ask_options"):
            total += speech(m.get("text")) + ANSWER_SEC
        elif t == "branch":
            cases = list(m.get("cases", {}).values())
            if cases:
                total += sum(moves_seconds(c) for c in cases) / len(cases)
        elif t == "timed_wait":
            total += float(m.get("duration") or m.get("duration_seconds") or 0)
        elif t == "play":
            total += sound_seconds(m.get("audio", ""))
        elif t == "ask_llm":
            total += LLM_SUMMARY_SEC
    return total


def scene_seconds(dialog):
    if dialog.get("type") == "llm_based":
        if dialog.get("max_turns") == 1:
            return LAST_QUESTION_SEC
        return float(dialog.get("duration") or 120)
    return moves_seconds(dialog.get("moves", []))


def main():
    args = sys.argv[1:]
    suffix = ("_all_dialogs.json" if "--full" in args else
              "_all_dialogs_3.json" if "--three" in args else "_all_dialogs_4.json" if "--four" in args else "_all_dialogs_kort.json")
    show_scenes = "--scenes" in args
    for episode in RUNNERS:
        files, _, agenda, commented = runner_settings(episode)
        name = next(f for f in files if f.endswith(suffix))
        dialogs = {d["id"]: d for d in json.loads((JSON_DIR / name).read_text(encoding="utf-8"))}
        scenes = [(sid, scene_seconds(dialogs[sid])) for sid in agenda if sid in dialogs]
        total = sum(s for _, s in scenes)
        waits = sum(moves_seconds([m for m in dialogs[sid].get("moves", []) if m.get("type") == "timed_wait"])
                    for sid, _ in scenes)
        llm = sum(s for sid, s in scenes if dialogs[sid].get("type") == "llm_based")
        print(f"Episode {episode} ({name}): about {total / 60:.0f} min"
              f"  [chats + interviews {llm / 60:.0f} min, pauses {waits / 60:.0f} min, rest {(total - llm - waits) / 60:.0f} min]")
        skipped = [sid for sid in commented if sid in dialogs]
        if skipped:
            print(f"    note: {len(skipped)} of these scenes are commented out in {RUNNERS[episode]} (counted anyway)")
        if show_scenes:
            for sid, s in scenes:
                print(f"    {s / 60:5.1f} min  {sid}")


if __name__ == "__main__":
    main()
