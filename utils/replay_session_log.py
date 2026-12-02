"""
Rebuild a session log (logs/sessions, see docs/session_log.md) from an older session, recorded before the
session log existed.

    python utils/replay_session_log.py 99          # participants/99.json
    python utils/replay_session_log.py groep2

Sources:
- participants/<id>.json: nardial's saved session (every turn, in order, but without times);
- logs/sic_<date>.log: the time of every speech recognition result. These are the anchors; the time of the
  other events is interpolated between them, so it is an estimate (marked "time_estimated": true);
- logs/llm_calls.log: the response time of every language-model call in the session.

Not available for old sessions: listen duration, recognition confidence, key presses and the knowledge
fragments. Output: logs/sessions/p<id>_..._replay.jsonl. Then run utils/analyze_session_log.py for the
language-model coding (clues per answer, summaries, questions), as for a live session.
"""
import argparse
import asyncio
import bisect
import datetime
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
JSON_DIR = REPO / "RobotDetective_Narrative_Jsons"
NAMES = {"robin": "Robin", "s_tegel": "Stoep Tegel", "kata": "DJ Kata", "eddy": "Professor Eddy"}


def norm(text):
    return " ".join(re.findall(r"\w+", (text or "").lower()))


def find_version(episode, agenda):
    """The dialog file of this episode that contains every scene of the session, with the fewest others."""
    # Older sessions used scenes that were renamed or removed since: the best overlap wins.
    best = None
    for path in JSON_DIR.glob(f"Episode_{episode}_*all_dialogs*.json"):
        if "demo" in path.name:
            continue
        scenes = {s["id"]: s for s in json.loads(path.read_text(encoding="utf-8"))}
        score = (len(set(agenda) & set(scenes)), -len(set(scenes) - set(agenda)))
        if best is None or score > best[0]:
            version = re.search(r"all_dialogs_?(\w*)\.json", path.name).group(1) or "vol"
            best = (score, version, scenes)
    if not best or not best[0][0]:
        return "onbekend", {}
    missing = sorted(set(agenda) - set(best[2]))
    if missing:
        print(f"[REPLAY] scenes not in today's {best[1]} version (no scene details): {', '.join(missing)}")
    return best[1], best[2]


def transcript_times(started, ended):
    """(local time, transcript) of every speech recognition result during the session."""
    local_start, local_end = started.astimezone().replace(tzinfo=None), ended.astimezone().replace(tzinfo=None)
    path = REPO / "logs" / f"sic_{local_start:%Y-%m-%d}.log"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"\[(\d\d:\d\d:\d\d)\].*Received transcript: ?(.*)$", line)
        if m:
            t = datetime.datetime.combine(local_start.date(), datetime.time.fromisoformat(m.group(1)))
            if local_start <= t <= local_end + datetime.timedelta(seconds=5):
                out.append((t, m.group(2).strip()))
    return out


def llm_calls(started, ended):
    local_start, local_end = started.astimezone().replace(tzinfo=None), ended.astimezone().replace(tzinfo=None)
    out = []
    path = REPO / "logs" / "llm_calls.log"
    for line in (path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []):
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+(\S+): ([\d.]+) s(.*)$", line)
        if m:
            t = datetime.datetime.fromisoformat(m.group(1))
            if local_start <= t <= local_end:
                out.append((t, m.group(2), float(m.group(3)), m.group(4).strip()))
    return out


def align(events, transcripts):
    """Time of each user event: the matching speech recognition result (in order, by text)."""
    # Fuzzy: older versions saved some answers differently ("ja ja" for "nee ja ja", None for an empty or
    # yes/no answer), and a log can hold each transcript twice. Only answers with text are anchored.
    from difflib import SequenceMatcher

    anchors, j = {}, 0
    for i, e in enumerate(events):
        text = norm(e.get("text"))
        if e.get("role") != "user" or not text:
            continue
        best = None
        for k in range(j, min(j + 15, len(transcripts))):
            heard = norm(transcripts[k][1])
            score = 1.0 if heard == text else SequenceMatcher(None, heard, text).ratio()
            if (text in heard or heard in text) and heard:
                score = max(score, 0.8)
            if best is None or score > best[0]:
                best = (score, k)
        if best and best[0] >= 0.6:
            anchors[i], j = transcripts[best[1]][0], best[1] + 1
    return anchors


def interpolate(n, anchors, start, end):
    """A time for every event index: anchors as given, the rest spread evenly between them."""
    known = sorted(anchors.items())
    points = [(-1, start)] + known + [(n, end)]
    times = []
    for i in range(n):
        if i in anchors:
            times.append((anchors[i], False))
            continue
        pos = bisect.bisect_left([p[0] for p in points], i)
        (i0, t0), (i1, t1) = points[pos - 1], points[pos]
        times.append((t0 + (t1 - t0) * ((i - i0) / (i1 - i0)), True))
    return times


def ask_speaker(scene_doc, text):
    """Who asks this scripted question: nardial saves no character for questions, the episode file does."""
    def walk(moves):
        for m in moves or []:
            yield m
            for sub in (m.get("cases") or {}).values():
                yield from walk(sub)

    for m in walk(scene_doc.get("moves")):
        if m.get("type", "").startswith("ask_") and m.get("text"):
            pattern = re.escape(m["text"]).replace(r"\%", "%")
            pattern = re.sub(r"%user_\w+%", ".+?", pattern)
            if re.fullmatch(pattern, text or "", re.S):
                return m.get("character") or "robin"
    return None


async def replay(participant):
    from dotenv import load_dotenv

    load_dotenv(REPO / "conf" / ".env")
    os.environ.setdefault("LLM_BACKEND", "openai_direct")
    if os.environ["LLM_BACKEND"] == "openai":
        os.environ["LLM_BACKEND"] = "openai_direct"
    import session_log

    data = json.loads((REPO / "participants" / f"{participant}.json").read_text(encoding="utf-8"))
    session = data["sessions"][-1]
    events = session["events"]
    agenda = session["dialog_ids"]
    user_model = session.get("summary", {}).get("user_model", {})
    started = datetime.datetime.fromisoformat(session["started_at"])
    ended = datetime.datetime.fromisoformat(session["ended_at"]) if session.get("ended_at") else started
    episode = int(re.match(r"Ep(\d+)_", agenda[0]).group(1))
    version, scenes = find_version(episode, agenda)
    local_start = started.astimezone().replace(tzinfo=None)
    local_end = ended.astimezone().replace(tzinfo=None)

    transcripts = transcript_times(started, ended)
    anchors = align(events, transcripts)
    times = interpolate(len(events), anchors, local_start, local_end)
    print(f"[REPLAY] participant {participant}: episode {episode}, version {version}, {len(events)} events, "
          f"{len(anchors)} of {sum(e.get('role') == 'user' for e in events)} answers timed from the SIC log")

    session_log._state.update(user_model=user_model, episode=episode,
                              witness_intros={a.split("_RAG_")[0] for a in agenda if "_RAG_" in a})
    out = []
    now = {"t": local_start}

    def emit(event, scene=None, step=None, estimated=None, **fields):
        t = now["t"]
        entry = {"t": t.isoformat(timespec="milliseconds"), "s": round((t - local_start).total_seconds(), 2),
                 "event": event, "scene": scene, "step": step}
        for key, value in fields.items():
            entry[key] = session_log.pseudonymize(value) if key in session_log.TEXT_FIELDS else value
        if estimated:
            entry["time_estimated"] = True
        out.append(entry)


    emit("session_start", schema=session_log.SCHEMA_VERSION, participant=str(participant), episode=episode,
         version=version, replay=True, source=f"participants/{participant}.json", roles=sorted(
             k for k in user_model if k.startswith("user_")), agenda=agenda)
    scene, scene_step, step, scene_start, scene_lines, last_ask = None, None, None, None, [], None
    pending_step = None
    for i, e in enumerate(events):
        now["t"], estimated = times[i]
        role, kind = e.get("role"), e.get("type")
        if kind == "dialog_start":
            scene = e.get("dialog_id")
            doc = scenes.get(scene, {})
            scene_step = session_log._scene_step(scene)
            if scene_step != step:
                emit("step", scene, scene_step, estimated, previous=step)
                step = scene_step
            scene_start, scene_lines, last_ask = now["t"], [], None
            emit("scene_start", scene, step, estimated, kind=doc.get("type"), character=doc.get("character"),
                 duration_limit_s=doc.get("duration"), max_turns=doc.get("max_turns"), rag=doc.get("rag_enabled"),
                 index=doc.get("index_name"))
            continue
        doc = scenes.get(scene, {})
        if kind == "dialog_end":
            emit("scene_end", scene, step, estimated, duration_s=round((now["t"] - scene_start).total_seconds(), 1))
            continue
        if kind == "timed_wait":
            wait_step = "discussion" if scene_step == "wrap_up" else "pause"
            emit("step", scene, wait_step, estimated, previous=step)
            planned = e.get("duration_seconds")
            following = times[i + 1][0] if i + 1 < len(times) else local_end
            emit("wait", scene, wait_step, estimated, planned_s=planned,
                 waited_s=round((following - now["t"]).total_seconds(), 1),
                 skipped=str(e.get("text", "")).startswith("Skipped"), paused_s=None)
            emit("step", scene, scene_step, times[i + 1][1] if i + 1 < len(times) else True, previous=wait_step)
            step = scene_step
            continue
        if kind == "play":
            emit("sound", scene, step, estimated, file=e.get("audio_file"))
            continue
        if role == "robot" and kind != "animation":
            text = e.get("text") or ""
            generated = kind in ("ask_llm", "llm_followup")
            speaker = e.get("character") or (ask_speaker(doc, text) if kind.startswith("ask_") else None) \
                or doc.get("character") or "robin"
            emit("robot_turn", scene, step, estimated, speaker=speaker, move=kind, generated=generated, text=text,
                 words=len(re.findall(r"\w+", text)), not_understood=bool(session_log.NOT_UNDERSTOOD.search(text)))
            if kind.startswith("ask_") and kind != "ask_llm":
                last_ask = text
            if generated and doc.get("type") == "llm_based":
                scene_lines.append(text)
            if pending_step and generated:  # Robin's response to the summary ends the summary step
                emit("step", scene, scene_step, estimated, previous=pending_step)
                step, pending_step = scene_step, None
            continue
        if role == "user":
            text = e.get("text") or ""
            if doc.get("type") == "llm_based":
                found = re.search(r"Detective %(user_\w+)%", doc.get("prompt") or "")
                expected = found.group(1) if found else "group"
            else:
                expected = "group"
                moves = [m for m in doc.get("moves", []) if m.get("type") == "ask_llm"]
                summary_move = next((m for m in moves if "wat ze allemaal ontdekt" in (m.get("prompt") or "")), None)
                clues_move = next((m for m in moves if m.get("include_episode_clues")), None)
                if kind == "answer_llm" and (summary_move or clues_move):
                    new_step = "summary" if summary_move else "conclusion"
                    expected = "notulist" if summary_move else "group"
                    emit("step", scene, new_step, estimated, previous=step)
                    step = pending_step = new_step
                elif kind == "answer_open" and last_ask and re.search(r"Wat denken jullie\?$", last_ask) \
                        and "theorie" in json.dumps(doc.get("moves", []), ensure_ascii=False):
                    emit("step", scene, "conclusion", estimated, previous=step)
                    step = pending_step = "conclusion"
            emit("child_turn", scene, step, estimated, move=kind, expected=expected, text=text,
                 words=len(re.findall(r"\w+", text)), empty=not text.strip())
            if pending_step == "conclusion" and kind == "answer_open":
                emit("step", scene, scene_step, estimated, previous=step)
                step, pending_step = scene_step, None
    for t, model, latency, note in llm_calls(started, ended):
        now["t"] = t
        emit("llm_call", None, None, None, purpose="reply", model=model, latency_s=latency,
             ok="error" not in note.lower() and "failed" not in note.lower(), note=note or None)
    now["t"] = local_end
    emit("session_end", None, None, None, duration_s=round((local_end - local_start).total_seconds(), 1))

    # llm_call lines come from another log: put everything in time order, and fill in their scene and step.
    out.sort(key=lambda entry: (entry["t"], entry["event"] == "session_end"))
    last = (None, None)
    for entry in out:
        if entry["event"] == "llm_call":
            entry["scene"], entry["step"] = last
        elif entry["scene"]:
            last = (entry["scene"], entry["step"])
    session_log.LOG_DIR.mkdir(parents=True, exist_ok=True)
    target = session_log.LOG_DIR / f"p{participant}_ep{episode}_{version}_{local_start:%Y%m%d-%H%M%S}_replay.jsonl"
    target.write_text("".join(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in out), encoding="utf-8")
    print(f"[REPLAY] written: {target.relative_to(REPO)} ({len(out)} events)")
    return target


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("participant", nargs="?", default="99")
    a = p.parse_args()
    asyncio.run(replay(a.participant))


if __name__ == "__main__":
    main()
