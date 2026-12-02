"""
Play the scene transition sound (sounds/scene_overgang.wav, 5.5 s) at the start of every main scene
except the first: the children hear that the story moves on (to the next character), with a short pause.

    python utils/add_scene_transitions.py       # the full episode JSONs (changed in place)

Main scenes are the ones the launcher lists (not the chitchat/interview/closing parts of a scene).
Safe to run again: a scene that already starts with the sound is skipped. Afterwards, run
utils/make_short_episodes.py to update the short versions.
"""
import json
from pathlib import Path

JSON_DIR = Path(__file__).resolve().parent.parent / "RobotDetective_Narrative_Jsons"
TRANSITION = {"type": "play", "audio": "sounds/scene_overgang.wav"}
SUB_SCENES = ("_RAG_Chitchat", "_After_Chitchat", "_RAG_Interview", "_Interview_Laatste_RAG",
              "_RAG_Interview_Laatste_Vraag", "_Interview_Afsluiten", "_After_Interview", "_Oefenvragen",
              "_RAG_Vragen", "_Afsluiten", "_Spelregels")


def main():
    for path in sorted(JSON_DIR.glob("Episode_*_all_dialogs.json")):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        added = []
        for scene in data:
            sid = scene.get("id", "")
            moves = scene.get("moves")
            if moves is None or sid.endswith(SUB_SCENES) or "_Scene_1_" in sid:
                continue
            if moves and moves[0].get("audio") == TRANSITION["audio"]:
                continue
            moves.insert(0, dict(TRANSITION))
            added.append(sid.split("_Scene_")[-1])
        with open(path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        print(f"{path.name}: {', '.join(added) or 'nothing to add'}")


if __name__ == "__main__":
    main()
