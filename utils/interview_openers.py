"""
Before every interview, the interviewed character opens with a short quip that fits them
("Oh, wat spannend! Stel je vragen maar hoor, schat."), so the child knows the interview starts.

    python utils/interview_openers.py       # the full episode JSONs (changed in place)

The quip is the last line of the scene right before the interview. Safe to run again: a quip that
is already there is replaced. Afterwards, run utils/make_short_episodes.py for the short versions.
"""
import json
from pathlib import Path

JSON_DIR = Path(__file__).resolve().parent.parent / "RobotDetective_Narrative_Jsons"

# Per character one or more quips: the first one the first time the character is interviewed
# (by episode number, wrapping round), so they vary a bit.
OPENERS = {
    "yoyo": ["Oké detectives, vuur maar af! Ik heb niks te verbergen. Nou ja, bijna niks.",
             "Daar gaan we weer! Vraag maar raak, ik weet heel wat in deze flat."],
    "jennifer": ["Oh, wat spannend! Stel je vragen maar hoor, schat.",
                 "Een verhoor, wat mysterieus! Vraag maar, lieverd."],
    "kata": ["Yo, de microfoon is van jou! Vuur je vragen maar af!",
             "Yes, interview time! Kom maar op met je vragen!"],
    "trudy": ["Oh, een echt verhoor, wat dramatisch! Vraag maar raak, kinders.",
              "Tjonge, daar zijn de detectives weer! Vraag maar wat je wilt weten."],
    "eddy": ["Ah, een ondervraging, fascinerend! Stel je vragen maar, ik antwoord zo precies mogelijk.",
             "Interessant! Vraag maar raak, ik heb mijn bril al op."],
    "heike": ["Kom maar op, ik heb niet de hele dag! Snel, vraag maar.",
              "Oké, kort en krachtig. Vraag maar!"],
    "choukri": ["Oh... vragen voor mij? Oké, ik doe mijn best.",
                "Eh, hoi... Vraag maar, hoor."],
    "hazel": ["Well, honey, in honderdtien jaar heb ik al heel wat vragen gehad. Kom maar op!",
              "Vraag maar raak, honey. Ik weet nog alles!"],
    "toon": ["Ja man, vraag maar wat je wilt weten.",
             "Oké, ik ben er klaar voor. Vraag maar!"],
    "rami": ["Oké oké, vraag maar. Ik ben benieuwd!"],
    "s_tegel": ["Een interview met de interviewer zelf, hoe spannend! Stel je vragen maar, detective.",
                "Microfoon aan, detectives! Vraag maar raak."],
}
MARK = "interview_opener"  # tags the quip, so a rerun replaces it instead of adding a second one


def main():
    for path in sorted(JSON_DIR.glob("Episode_*_all_dialogs.json")):
        episode = int(path.name.split("_")[1])
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        by_position = sorted(data, key=lambda d: d.get("position", 0))
        added = []
        for k, scene in enumerate(by_position):
            if not scene["id"].endswith("_RAG_Interview"):
                continue
            character = scene.get("character")
            quips = OPENERS.get(character)
            before = next((d for d in reversed(by_position[:k]) if "moves" in d
                           and d.get("thread") == scene.get("thread")), None)
            if not quips or before is None:
                print(f"  {scene['id']}: no quip ({'no quips for ' + str(character) if not quips else 'no scene before it'})")
                continue
            before["moves"] = [m for m in before["moves"] if not m.get(MARK)]
            before["moves"].append({"type": "say", "character": character,
                                    "text": quips[(episode - 1) % len(quips)], MARK: True})
            if character not in before.get("characters", {}):
                before.setdefault("characters", {})[character] = scene["characters"][character]
            added.append(f"{character} (in {before['id'].split('_Scene_')[-1]})")
        with open(path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        print(f"{path.name}: {', '.join(added) or 'none'}")


if __name__ == "__main__":
    main()
