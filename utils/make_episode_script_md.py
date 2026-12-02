"""
A human-readable script (Markdown) of an episode, made from its dialog JSON.

    python utils/make_episode_script_md.py              # episode 1, all four versions
    python utils/make_episode_script_md.py 1 _3         # episode 1, only the 3-interviewer version

Writes "Detective_Data/Episode Scripts/Aflevering <n> - script (<version>).md" with every scene, who says
what, the moments a character listens, the language-model conversations (with the clues each character
has, in an appendix), and the pauses for the researcher. Rerun it after changing the episode JSONs.
Turn a script into Word with utils/make_session0_script_docx.py "<path to the .md>".
"""
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JSON_DIR = REPO / "RobotDetective_Narrative_Jsons"
OUT_DIR = REPO / "Detective_Data" / "Episode Scripts"

VERSIONS = {  # file suffix -> (label in the file name, description)
    "": ("volledig", "de volledige versie: vijf interviewers, met kennismakingspraatjes"),
    "_kort": ("kort", "de korte versie: vijf interviewers"),
    "_3": ("3 interviewers", "drie interviewers en twee notulisten"),
    "_4": ("4 interviewers", "vier interviewers en één notulist, zonder kennismakingspraatjes"),
}
NAMES = {
    "robin": "Robin", "s_tegel": "Stoep Tegel", "hazel": "Hazel", "kata": "DJ Kata", "trudy": "Trudy",
    "yoyo": "Yoyo", "toon": "Toon", "rami": "Rami", "eddy": "Professor Eddy", "jennifer": "Jennifer",
}
TITLES = {  # last part of the main scene id -> chapter title
    "Intro": "Intro: de radio-uitzending", "Toon_Rami": "Toon en Rami", "Trudy": "Trudy",
    "Eddy": "Professor Eddy", "Yoyo": "Yoyo", "Jennifer": "Jennifer", "Dj_Kata": "DJ Kata",
    "Ontknoping": "De ontknoping", "Trilling": "De trilling", "Kelder_Disco": "De kelderdisco",
}
PARTS = {  # sub-scene suffix -> sub-heading
    "RAG_Chitchat": "Kennismaken (taalmodel)",
    "After_Chitchat": "Na het kennismaken",
    "RAG_Interview": "Verhoor (taalmodel)",
    "Interview_Laatste_RAG": "Nog één vraag",
    "RAG_Interview_Laatste_Vraag": "De laatste vraag (taalmodel)",
    "Interview_Afsluiten": "Afsluiting en overleg",
    "After_Interview": "Afsluiting en overleg",
}
SOUNDS = {
    "deurbel": "deurbel", "glijbaan": "glijbaan", "intercom_ruis": "ruis op de intercom",
    "kata_feest": "feestmuziek van DJ Kata", "leenauto_opstijgen": "de leenauto stijgt op",
    "party_horn": "feesttoeter", "radio_bleep": "radiopiep", "scene_overgang": "overgangsgeluid naar de volgende scène",
    "techno_intercom": "technomuziek door de intercom", "techno_kelder": "technomuziek uit de kelder",
    "telefoon": "telefoon gaat over", "trilling": "het gebouw trilt", "voetstappen": "voetstappen",
}
ANIMATIONS = {"animations/Stand/Gestures/Hey_1": "Robin zwaait", "robin_dance": "Robin danst"}
LISTEN = "*(piepje, groene ogen: er wordt geluisterd)*"


def person(variable):
    """%user_yoyo% -> [interviewer Yoyo], %user_notulist_1% -> [notulist 1]."""
    name = variable.group(1)
    if name == "teacher":
        return "**[begeleider]**"
    if name.startswith("notulist"):
        return f"**[notulist {name.rsplit('_', 1)[1]}]**"
    return f"**[interviewer {NAMES.get(name, name.title())}]**"


def names(text):
    return re.sub(r"%user_([a-z_0-9]+)%", person, text or "")


def speaker(move):
    return NAMES.get(move.get("character") or "robin", (move.get("character") or "").title())


def seconds(value):
    return f"{value / 60:g} min" if value >= 60 and value % 30 == 0 else f"{value:g} sec"


def answers_for(outcomes, default):
    """For an ask_yesno: case name -> 'ja', 'nee of geen antwoord', ..."""
    words = {"yes": "ja", "no": "nee", "dontknow": "weet niet"}
    cases = {}
    for answer, case in (outcomes or {}).items():
        cases.setdefault(case, []).append(words.get(answer, answer))
    if default:
        cases.setdefault(default, []).append("geen duidelijk antwoord")
    return {case: (", ".join(said[:-1]) + " of " + said[-1]) if len(said) > 1 else said[0]
            for case, said in cases.items()}


def describe_ask_llm(move):
    who, prompt = speaker(move), move.get("prompt", "")
    if "Je vroeg de kinderen net wat ze allemaal ontdekt hebben" in prompt:
        return (f"{who} reageert met het taalmodel: eerst een compliment voor wat ze goed hadden, dan verbetert hij "
                f"vriendelijk wat niet klopte en vult hij hooguit twee clues aan die ze misten. Hij verklapt de "
                f"oplossing niet.")
    if "Vat nu kort samen" in prompt:
        return f"{who} vat met het taalmodel kort samen welke aanwijzingen de bewoner gaf."
    if "Stoep Tegel" in prompt and "theorie" in prompt:
        return ("Stoep Tegel vat met het taalmodel de theorie van de kinderen samen, noemt hooguit drie clues die ze "
                "vonden en geeft haar inschatting. Ze zegt niet of de theorie klopt.")
    return f"{who} reageert met het taalmodel op wat de kinderen zeiden."


def render(moves, out, indent="", last_ask=None):
    for m in moves:
        kind = m.get("type")
        text = names(m.get("text"))
        if kind == "say":
            out.append(f"{indent}**{speaker(m)}:** {text}\n")
        elif kind in ("ask_open", "ask_yesno"):
            out.append(f"{indent}**{speaker(m)}:** {text}  \n{indent}{LISTEN}\n")
            if kind == "ask_yesno" and m.get("open_answer"):
                out.append(f"{indent}*→ {speaker(m)} reageert eerst kort op wat het kind zegt; daarna volgt de tak "
                           f"bij ja of nee.*\n")
            last_ask = m
        elif kind == "branch":
            if last_ask and last_ask["type"] == "ask_yesno":
                labels = answers_for(last_ask.get("outcomes"), last_ask.get("default_outcome"))
                labels = {case: f"Bij {said}" for case, said in labels.items()}
            else:
                outcomes = (last_ask or {}).get("outcomes") or {}
                labels = {outcomes.get("*"): "Als er iets gezegd wordt",
                          (last_ask or {}).get("default_outcome"): "Als er niets gehoord wordt"}
            for case, sub in m["cases"].items():
                fallback = "Bij nee" if case.endswith("nee") else "Bij ja" if case.endswith("ja") else f"Bij {case}"
                out.append(f"{indent}- *{labels.get(case) or fallback}:*\n")
                render(sub, out, indent + "  ", last_ask)
        elif kind == "ask_llm":
            out.append(f"{indent}{LISTEN}  \n{indent}*→ {describe_ask_llm(m)}*\n")
        elif kind == "timed_wait":
            length = m.get("duration", 0)
            if length <= 5:
                out.append(f"{indent}*(korte stilte, {seconds(length)})*\n")
            else:
                out.append(f"{indent}> **Pauze** (ca. {seconds(length)}; iedereen is stil): de kinderen doen wat net "
                           f"gevraagd werd (overleggen, kijken of opschrijven).  ")
                out.append(f"{indent}> *Druk op spatie om de pauze over te slaan.*\n")
        elif kind == "play":
            name = Path(m["audio"]).stem
            out.append(f"{indent}*[geluid: {SOUNDS.get(name, name)}]*\n")
        elif kind == "animation" and m.get("animation_name") in ANIMATIONS:
            out.append(f"{indent}*[{ANIMATIONS[m['animation_name']]}]*\n")
    return last_ask


def clue_block(prompt):
    """The 'JOUW CLUES' list from an interview prompt: (clues, smoesje)."""
    start = prompt.find("\nJOUW CLUES")    # the heading, not the earlier "(zie JOUW CLUES)"
    if start < 0:
        return [], ""
    block = prompt[start:prompt.find("(einde clues)", start)]
    clues = [line[2:].strip() for line in block.splitlines() if line.startswith("- ")]
    smoesje = next((line.split(":", 1)[1].strip() for line in block.splitlines() if line.startswith("SMOESJE")), "")
    return clues, smoesje


def llm_scene(scene, part, out):
    who = NAMES.get(scene.get("character"), scene.get("character"))
    turns = scene.get("max_turns")
    limit = f"ca. {seconds(scene.get('duration', 0))}, hooguit {turns} {'beurt' if turns == 1 else 'beurten'}"
    first = f"{who} begint" if scene.get("speak_first") else "het kind begint"
    knowledge = f"; kennisbank `{scene['index_name']}`" if scene.get("rag_enabled") and scene.get("index_name") else ""
    interviewer = re.search(r"Detective (%user_[a-z_0-9]+%)", scene.get("prompt", ""))
    if part == "RAG_Chitchat":
        what = f"Kennismakingspraatje tussen {who} en de groep, met het taalmodel."
    elif part == "RAG_Interview_Laatste_Vraag":
        what = f"{names(interviewer.group(1)) if interviewer else 'Het kind'} stelt {who} nog één laatste vraag."
    else:
        what = (f"{names(interviewer.group(1)) if interviewer else 'De kinderen'} ondervraagt {who}. {who} antwoordt "
                f"met het taalmodel en geeft per antwoord hooguit één clue (zie bijlage).")
    out.append(f"**Gesprek met het taalmodel.** {what} ({limit}; {first}{knowledge}.) Het gesprek stopt ook als het "
               f"kind zegt dat het klaar is.\n")


def build(episode, suffix):
    source = JSON_DIR / f"Episode_{episode}_all_dialogs{suffix}.json"
    scenes = json.loads(source.read_text(encoding="utf-8"))
    label, description = VERSIONS[suffix]
    out = [
        f"# Aflevering {episode} – script ({label})",
        "",
        f"*Script van aflevering {episode}, {description}. Gemaakt uit `{source.name}`; start in de launcher met "
        f"aflevering {episode} en versie **{ {'': 'V', '_kort': 'K', '_3': '3', '_4': '4'}[suffix] }**.*",
        "",
        "**Hoe je dit leest:** **Naam:** is wie er praat (de robot doet alle stemmen). "
        "**[interviewer Yoyo]** is het kind dat Yoyo ondervraagt, **[notulist 1]** een notulist en **[begeleider]** "
        "de leerkracht of begeleider; de namen vul je in de launcher in. Grijze regels zijn geluiden en wat er gebeurt. "
        "Bij *(piepje, groene ogen)* luistert de robot. Gesprekken met het taalmodel staan als een korte beschrijving: "
        "wat de bewoners precies zeggen verschilt per keer, maar hun clues staan in de bijlage.",
        "",
        "**Bediening:** in een pauze druk je op **spatie** om verder te gaan. **P** pauzeert of hervat de sessie, "
        "**S** stopt het luisteren meteen.",
        "",
    ]
    chapters, clues = [], {}
    for scene in scenes:
        match = re.match(rf"Ep{episode}_Scene_\d+_(.+)$", scene["id"])
        rest = match.group(1) if match else scene["id"]
        main = next((key for key in TITLES if rest == key or rest.startswith(key + "_")), rest)
        part = rest[len(main) + 1:] if rest != main else ""
        if not chapters or chapters[-1][0] != main:
            chapters.append((main, []))
        chapters[-1][1].append((part, scene))
    out += ["**Scènes:** " + " · ".join(f"{n}. {TITLES.get(main, main)}" for n, (main, _) in enumerate(chapters, 1)),
            ""]
    for n, (main, parts) in enumerate(chapters, 1):
        out += [f"## {n}. {TITLES.get(main, main)}", ""]
        for part, scene in parts:
            if part:
                out += [f"### {PARTS.get(part, part.replace('_', ' '))}", ""]
            if scene.get("type") == "llm_based":
                llm_scene(scene, part, out)
                if part == "RAG_Interview":
                    clues[NAMES.get(scene.get("character"), scene.get("character"))] = clue_block(scene["prompt"])
            else:
                render(scene.get("moves", []), out)
    if clues:
        out += ["---", "", "## Bijlage – De clues van de bewoners", "",
                "Dit zijn de clues en het smoesje die elke bewoner in het verhoor kan geven (één clue per antwoord, "
                "alleen als de vraag in de buurt komt). De tekst staat in de je-vorm, zoals de bewoner hem te horen "
                "krijgt.", ""]
        for who, (items, smoesje) in clues.items():
            out.append(f"**{who}**")
            out += [f"- {names(item)}" for item in items]
            if smoesje:
                out.append(f"- *Smoesje:* {names(smoesje)}")
            out.append("")
    target = OUT_DIR / f"Aflevering {episode} - script ({label}).md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"written: {target.relative_to(REPO)}")
    return target


def main():
    episode = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    suffixes = sys.argv[2:] or list(VERSIONS)
    for suffix in suffixes:
        suffix = "" if suffix in ("full", "volledig", "V") else suffix
        if (JSON_DIR / f"Episode_{episode}_all_dialogs{suffix}.json").exists():
            build(episode, suffix)


if __name__ == "__main__":
    main()
