"""
Launcher questions before an episode: the participant number, the children's names, and from which
scene to start.

    python utils/session_setup.py --episode 1 --version 3 --runner Episode_1_NAO --out <file.bat>

- Participant number: under this number nardial saves the session (participants/<number>.json and
  Redis). Enter = the number used last time (kept in conf/last_participant.txt).
- Names: shows the name of every child in the chosen episode and version (and the teacher), with
  their role, and lets you change them. Changed names are saved in conf/participant_names.json
  (per episode) and used from then on, by every runner (robot, laptop microphone, laptop only).
  The names in the runner files are only the defaults.
- Scene: lists the main scenes of the episode; pick one to start there (for testing). The earlier
  scenes are then left out completely.

Writes a small .bat file with SET lines (PARTICIPANT_ID, PARTICIPANT_NAMES_FILE, START_SCENE) for the launcher.
"""
import argparse
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "RobotDetectiveEpisodeScripts"
JSON_DIR = REPO / "RobotDetective_Narrative_Jsons"
NAMES_FILE = REPO / "conf" / "participant_names.json"
LAST_PARTICIPANT_FILE = REPO / "conf" / "last_participant.txt"
ROBOT_RUNNERS = {0: "Episode_0_NAO", 1: "Episode_1_NAO", 2: "Episode_2_gigagiebels",
                 3: "Episode_3_kapotte_intercom", 4: "Episode_4_parkietenplaag"}
VERSION_SUFFIX = {"vol": "_all_dialogs.json", "kort": "_all_dialogs_kort.json", "3": "_all_dialogs_3.json", "4": "_all_dialogs_4.json", "demo": "_demo_all_dialogs.json"}
SUB_SCENES = ("_RAG_Chitchat", "_After_Chitchat", "_RAG_Interview", "_Interview_Laatste_RAG",
              "_RAG_Interview_Laatste_Vraag", "_Interview_Afsluiten", "_After_Interview", "_Oefenvragen",
              "_RAG_Vragen", "_Afsluiten", "_Spelregels")
CHARACTER_NAMES = {"choukri": "Shukri", "hazel": "Hezel", "kata": "DJ Kata", "s_tegel": "Stoep Tegel",
                   "eddy": "professor Eddy"}


def ask(prompt, default=""):
    try:
        answer = input(prompt).strip().lstrip("﻿").strip()
    except EOFError:
        return default
    return answer or default


def role(var):
    if var == "user_teacher":
        return "leerkracht"
    if var.startswith("user_kind_"):  # session 0 demo
        return "kind " + var.rsplit("_", 1)[-1] + (" (schrijver in de oefenzaak)" if var.endswith("_5") else "")
    if var.startswith("user_notulist"):
        return "notulist"
    char = var[len("user_"):]
    return "interviewt " + CHARACTER_NAMES.get(char, char.capitalize())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--episode", type=int, required=True)
    p.add_argument("--version", default="kort")
    p.add_argument("--runner", default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    # ---- participant number
    try:
        last = LAST_PARTICIPANT_FILE.read_text(encoding="utf-8-sig").strip()
    except Exception:
        last = ""
    last = last or ("0" if a.episode == 0 else "3")
    while True:
        participant = ask("\n  Deelnemernummer [{}]: ".format(last), last)
        if re.fullmatch(r"[A-Za-z0-9_-]{1,20}", participant):
            break
        print("  Gebruik alleen cijfers en letters (bijvoorbeeld 12 of groep3).")
    LAST_PARTICIPANT_FILE.parent.mkdir(exist_ok=True)
    LAST_PARTICIPANT_FILE.write_text(participant + "\n", encoding="utf-8")

    runner = a.runner if a.runner and a.runner != "Episode_laptop" else ROBOT_RUNNERS[a.episode]
    src = (SCRIPTS / f"{runner}.py").read_text(encoding="utf-8")
    files = re.findall(r'"(Episode_\w+?\.json)"', src)
    dialog_file = next((f for f in files if f.endswith(VERSION_SUFFIX.get(a.version, ""))), files[0] if files else None)
    dialog_text = (JSON_DIR / dialog_file).read_text(encoding="utf-8") if dialog_file else ""
    used = sorted(set(re.findall(r"%(user_\w+)%", dialog_text)), key=lambda v: (v == "user_teacher", v))

    # ---- names
    defaults = dict(re.findall(r'"(user_\w+)":\s*"([^"]*)"', src))
    try:
        saved = json.loads(NAMES_FILE.read_text(encoding="utf-8-sig"))  # -sig: also when edited in Notepad
    except Exception:
        saved = {}
    names = {**defaults, **saved.get(str(a.episode), {})}
    def doubles():
        """Names given to more than one child role: Robin would then call one child by another's role."""
        by_name = {}
        for var in used:
            if var != "user_teacher" and names.get(var):
                by_name.setdefault(names[var].strip().lower(), []).append(var)
        return {names[vs[0]]: vs for vs in by_name.values() if len(vs) > 1}

    print("\n  Deelnemers (aflevering {}, versie {}):".format(a.episode, a.version))
    for var in used:
        print("    {:<12} {}".format(names.get(var, "?"), role(var)))
    while True:
        double = doubles()
        if double:
            print("\n  LET OP: dezelfde naam staat bij meer dan één rol:")
            for name, vs in double.items():
                print("    {:<12} {}".format(name, ", ".join(role(v) for v in vs)))
        answer = ask("\n  Namen aanpassen? [{}]: ".format("J/n" if double else "j/N"), "j" if double else "n")
        if not answer.lower().startswith("j"):
            break
        print("  Typ een nieuwe naam, of druk op Enter om de naam te houden.")
        for var in used:
            names[var] = ask("    {:<28} [{}]: ".format(role(var), names.get(var, "")), names.get(var, ""))
        saved[str(a.episode)] = {v: names[v] for v in used if names.get(v)}
        NAMES_FILE.parent.mkdir(exist_ok=True)
        NAMES_FILE.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("  Opgeslagen in conf/participant_names.json")
        if not doubles():
            break

    # ---- start scene
    in_file = set(re.findall(r'"id":\s*"(Ep\d_[^"]+)"', dialog_text))
    agenda = [s for s in re.findall(r'^\s*"(Ep\d+_[^"]+)"', src, re.M) if s in in_file]
    if not agenda:  # e.g. the session 0 demo: its own scenes, in file order
        agenda = re.findall(r'"id":\s*"(Ep\d_[^"]+)"', dialog_text)
    main_scenes = [s for s in agenda if not s.endswith(SUB_SCENES)]
    start_scene = ""
    if main_scenes:
        print("\n  Scènes:")
        for i, s in enumerate(main_scenes, 1):
            print("    {:>2}. {}".format(i, re.sub(r"^Ep\d_Scene_\d+_", "", s).replace("_", " ")))
        choice = ask("  Vanaf welke scène starten? [Enter = vanaf het begin]: ")
        if choice.isdigit() and 1 <= int(choice) <= len(main_scenes):
            start_scene = main_scenes[int(choice) - 1]
            if int(choice) > 1:
                print("  Start bij: " + start_scene)
                print("  (Een herstart na Ctrl+C? Dan gaat het spel verder met wat er in de gestopte sessie van\n"
                      "   deze groep is gezegd en gevonden, als die in de afgelopen 4 uur was.)")
            else:
                start_scene = ""

    with open(a.out, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
        f.write('SET "PARTICIPANT_ID={}"\n'.format(participant))
        f.write('SET "PARTICIPANT_NAMES_FILE={}"\n'.format(NAMES_FILE))
        f.write('SET "PARTICIPANT_NAMES_EPISODE={}"\n'.format(a.episode))
        f.write('SET "START_SCENE={}"\n'.format(start_scene))


if __name__ == "__main__":
    main()
