"""
Turn the session logs (logs/sessions/*.jsonl) into CSV tables for analysis (SPSS, R, Excel).

    python utils/export_session_log.py                 # every session in logs/sessions
    python utils/export_session_log.py <file.jsonl>    # one or more sessions

Writes to logs/sessions/export/:
- events.csv    every event of every session, one row each (lists and dicts as JSON text);
- turns.csv     only robot_turn and child_turn: the transcript, with scene, step and speaker;
- steps.csv     one row per step of the flow: start, end and duration (for cutting audio and video);
- sessions.csv  one row per session with the summary measures (see docs/session_log.md).
CSV files use ";" as separator (Dutch Excel) and UTF-8 with BOM.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LOG_DIR = REPO / "logs" / "sessions"
OUT_DIR = LOG_DIR / "export"
FIRST = ["session", "participant", "episode", "version", "t", "s", "event", "scene", "step"]


def read(path):
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    start = next((e for e in events if e.get("event") == "session_start"), {})
    for e in events:
        e.update(session=path.stem, participant=start.get("participant"), episode=start.get("episode"),
                 version=start.get("version"))
    return events


def flat(value):
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value


def write(name, rows, first=FIRST):
    keys = list(first) + sorted({k for r in rows for k in r} - set(first))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / name, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: flat(row.get(k)) for k in keys})
    print(f"written: {(OUT_DIR / name).relative_to(REPO)} ({len(rows)} rows)")


def steps(events):
    """Consecutive stretches of one step: (step, scene of its start, start s, end s)."""
    rows, current = [], None
    for e in events:
        if e.get("event") in ("step", "session_end"):
            if current:
                current["end_s"] = e["s"]
                current["duration_s"] = round(e["s"] - current["start_s"], 2)
                rows.append(current)
            current = None if e["event"] == "session_end" else {
                k: e.get(k) for k in ("session", "participant", "episode", "version", "step", "scene")} | {
                "start_s": e["s"], "start_t": e["t"]}
    return rows


def summary(events):
    start = next((e for e in events if e.get("event") == "session_start"), {})
    end = next((e for e in events if e.get("event") == "session_end"), {})
    child = [e for e in events if e.get("event") == "child_turn"]
    robot = [e for e in events if e.get("event") == "robot_turn"]
    llm = [e for e in events if e.get("event") == "llm_call" and e.get("purpose") == "reply"]
    waits = [e for e in events if e.get("event") == "wait"]
    controls = Counter(e.get("action") for e in events if e.get("event") == "control")
    yesno = Counter(e.get("method") for e in events if e.get("event") == "yesno")
    words = defaultdict(int)
    for e in child:
        words[e.get("expected")] += e.get("words") or 0
    # The live per-conversation count (what Stoep Tegel used); the full clue coding is in analyze_session_log.py.
    counted = {}
    for e in events:
        if e.get("event") == "clue_count":
            counted[e.get("character")] = e.get("found_so_far") or []
    lat = sorted(e.get("latency_s") or 0 for e in llm)
    row = {
        "session": start.get("session"), "participant": start.get("participant"), "episode": start.get("episode"),
        "version": start.get("version"), "llm": start.get("llm"), "start": start.get("t"),
        # A restart that continued a stopped run: join the two files on this (one group, two runs).
        "restored_from": start.get("restored_from"), "start_scene": start.get("start_scene"),
        "duration_min": round((end.get("s") or (events[-1]["s"] if events else 0)) / 60, 1),
        # A stopped (Ctrl+C) or crashed session has session_end with completed=false; none at all = hard crash.
        "completed": bool(end) and end.get("completed", True) is not False,
        "stop_reason": end.get("reason") if end else "no session_end (crash or window closed)",
        "last_scene": end.get("last_scene") if end else (events[-1].get("scene") if events else None),
        "child_turns": len(child), "child_turns_empty": sum(1 for e in child if e.get("empty")),
        "listens_interrupted": sum(1 for e in child if e.get("interrupted")),
        "speech_confidence_mean": (lambda c: round(sum(c) / len(c), 3) if c else None)(
            [e["speech_confidence"] for e in child if e.get("speech_confidence") is not None]),
        "speech_confidence_below_0_6": sum(1 for e in child if (e.get("speech_confidence") or 1) < 0.6),
        "interview_questions": sum(1 for e in child if e.get("step") in ("interview", "last_question")
                                   and not e.get("empty")),
        "robot_not_understood": sum(1 for e in robot if e.get("not_understood")),
        "robot_generated_turns": sum(1 for e in robot if e.get("generated")),
        "llm_replies": len(llm), "llm_errors": sum(1 for e in llm if not e.get("ok")),
        "llm_latency_median_s": lat[len(lat) // 2] if lat else None, "llm_latency_max_s": lat[-1] if lat else None,
        "speaker_label_cleanups": sum(1 for e in events if e.get("event") == "cleanup"),
        "clues_counted_live": sum(len(v) for v in counted.values()),
        "clues_counted_live_per_witness": counted,
        "pauses": len(waits), "pauses_skipped": sum(1 for e in waits if e.get("skipped")),
        "pause_planned_s": sum(e.get("planned_s") or 0 for e in waits),
        "pause_waited_s": round(sum(e.get("waited_s") or 0 for e in waits), 1),
        "key_pause": controls.get("pause", 0), "key_skip_listen": controls.get("skip_listen", 0),
        "yesno_by_words": yesno.get("words", 0), "yesno_by_keyword": yesno.get("keyword", 0),
        "yesno_by_language_model": yesno.get("language_model", 0),
        "yesno_default_no": yesno.get("default", 0) + yesno.get("no_answer", 0),
        "words_per_role": dict(words),
    }
    return row


def main():
    paths = [Path(a) for a in sys.argv[1:]] or sorted(LOG_DIR.glob("*.jsonl"))
    if not paths:
        print(f"No session logs in {LOG_DIR}")
        return
    sessions = [read(p) for p in paths]
    events = [e for s in sessions for e in s]
    write("events.csv", events)
    write("turns.csv", [e for e in events if e.get("event") in ("robot_turn", "child_turn")])
    write("steps.csv", [r for s in sessions for r in steps(s)],
          first=["session", "participant", "episode", "version", "step", "scene", "start_s", "end_s", "duration_s",
                 "start_t"])
    rows = [summary(s) for s in sessions if s]
    write("sessions.csv", rows, first=list(rows[0]) if rows else FIRST)


if __name__ == "__main__":
    main()
