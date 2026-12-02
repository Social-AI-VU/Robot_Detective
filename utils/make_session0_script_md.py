"""
A human-readable script (Markdown) of the session 0 demo, made from the demo itself.

    python utils/make_session0_script_md.py

Writes "Detective_Data/Episode Scripts/Sessie 0 - script.md": every block with Robin's lines, the
moments Robin listens, what the researcher does, and (in the appendix) what Robin knows when he
answers with the language model. Rerun it after changing utils/make_session0_demo.py.
"""
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "utils"))
import make_session0_demo as demo  # noqa: E402

SOURCE = REPO / "RobotDetective_Narrative_Jsons" / "Episode_0_demo_all_dialogs.json"
OUT = REPO / "Detective_Data" / "Episode Scripts" / "Sessie 0 - script.md"

BLOCKS = {  # scene -> (title, minutes, lead)
    "Ep0_Scene_1_Welkom": ("Welkom", "0–5", "Onderzoeker"),
    "Ep0_Scene_2_Wat_Is_Een_Robot": ("Wat is een robot?", "5–12", "Onderzoeker + Robin"),
    "Ep0_Scene_3_Hoe_Robin_Luistert": ("Hoe Robin luistert", "12–20", "Robin"),
    "Ep0_Scene_4_De_Verhalenwereld": ("De verhalenwereld", "20–27", "Robin"),
    "Ep0_Scene_5_Oefenzaak": ("Oefenzaak: het mysterie van het verdwenen vergrootglas", "27–37", "Robin + groep"),
    "Ep0_Scene_6_Volgende_Keer": ("Wat gebeurt er de volgende keer?", "37–40", "Onderzoeker + Robin"),
}
# What Robin does with the language model after an open question (by the move's set_variable).
REPLY = {
    "vraag_": "Robin beantwoordt de vraag kort en vrolijk, met zijn eigen kennis (zie bijlage A).",
    "zaak_vraag_": "Robin antwoordt uit zijn feitenlijst over het vergrootglas (zie bijlage B), zonder te verklappen "
                   "waar het ligt.",
    "wat_doet_detective": "Robin reageert enthousiast en noemt wat de kinderen goed zeiden.",
    "case_conclusie": "Robin geeft een compliment voor hun redenering (het 'want'-deel), maar zegt nog niet of ze "
                      "gelijk hebben.",
}
SOUNDS = {"sounds/scene_overgang.wav": "overgangsgeluid naar het volgende blok"}
ANIMATIONS = {"animations/Stand/Gestures/Hey_1": "Robin zwaait"}


def names(text):
    return re.sub(r"%user_kind_(\d)%", r"**[kind \1]**", text)


def reply_for(move):
    variable = move.get("set_variable", "")
    return next((text for prefix, text in REPLY.items() if variable.startswith(prefix)), None)


def render(moves, out, indent=""):
    for m in moves:
        kind = m.get("type")
        if kind == "say":
            out.append(f"{indent}**Robin:** {names(m['text'])}\n")
        elif kind in ("ask_open", "ask_yesno"):
            out.append(f"{indent}**Robin:** {names(m['text'])}  \n{indent}*(piepje, groene ogen: Robin luistert)*\n")
            reply = reply_for(m) if m.get("llm_followup") else None
            if reply:
                out.append(f"{indent}*→ {reply}*\n")
        elif kind == "branch":
            for case, sub in m["cases"].items():
                label = {"gehoord": "Als Robin iets hoort", "niet_gehoord": "Als Robin niets hoort"}.get(case, case)
                out.append(f"{indent}- *{label}:*\n")
                render(sub, out, indent + "  ")
        elif kind == "ask_llm":
            out.append(f"{indent}*(piepje, groene ogen: de groep vertelt wat ze weten)*  \n"
                       f"{indent}*→ Robin begint met een compliment voor hoe hard ze speuren, en vult aan wat ze nog "
                       f"niet noemden. Hij verklapt niet waar het vergrootglas ligt.*\n")
        elif kind == "timed_wait":
            note = names(m.get("researcher_note") or "")
            seconds = m.get("duration", 0)
            length = f"{seconds / 60:g} min" if seconds >= 60 and seconds % 30 == 0 else f"{seconds:g} sec"
            head, *rest = note.split("\n")
            out.append(f"{indent}> **Onderzoeker** (ca. {length}; Robin is stil): {head.strip()}  ")
            for line in rest:
                out.append(f"{indent}> {line.strip()}  ")
            if "spatie" not in note:
                out.append(f"{indent}> *Druk op spatie om verder te gaan.*")
            out.append("")
        elif kind == "play":
            out.append(f"{indent}*[{SOUNDS.get(m['audio'], m['audio'])}]*\n")
        elif kind == "animation":
            out.append(f"{indent}*[{ANIMATIONS.get(m['animation_name'], m['animation_name'])}]*\n")


def bullets(text):
    return "\n".join(line for line in text.strip().splitlines() if line.strip())


def main():
    scenes = json.loads(SOURCE.read_text(encoding="utf-8"))
    out = [
        "# Sessie 0 – Kennismaken met Robin",
        "",
        "*Script van de demo-sessie (ca. 40 minuten), gemaakt uit `Episode_0_demo_all_dialogs.json`. "
        "Start in de launcher met aflevering 0 → **[D] demo**.*",
        "",
        "**Doel:** de kinderen weten na deze sessie hoe ze met Robin praten, wat ze doen als Robin ze niet verstaat, "
        "en hoe de echte mysteriesessie verloopt.",
        "",
        "**Groep:** dezelfde vijf kinderen als in de mysteriesessie, op vaste plekken, met naamkaartjes. "
        "In het script heten ze **[kind 1]** tot en met **[kind 5]**; de namen vul je in de launcher in. "
        "**[kind 5]** is in de oefenzaak de schrijver.",
        "",
        "**Nodig:** de NAO-robot (Robin), naamkaartjes, een plaat of kaart van de flat, oefenwerkbladen, potloden. "
        "Leg vooraf eventueel een echt vergrootglas in de vensterbank, achter een plantenpot.",
        "",
        "**Bediening:** in een onderzoekersblok staat jouw tekst in het consolevenster; druk op **spatie** om verder te "
        "gaan. **P** pauzeert of hervat de sessie, **S** stopt het luisteren meteen.",
        "",
        "| Tijd (min) | Blok | Wie leidt |",
        "|---|---|---|",
    ]
    for sid, (title, minutes, lead) in BLOCKS.items():
        out.append(f"| {minutes} | {title} | {lead} |")
    out.append("")
    for n, scene in enumerate(scenes, 1):
        title, minutes, lead = BLOCKS.get(scene["id"], (scene["id"], "", ""))
        out += [f"## {n}. {title} ({minutes} min)", "", f"*Leiding: {lead}*", ""]
        render(scene["moves"], out)
    out += [
        "---",
        "",
        "## Bijlage A – Wat Robin over zichzelf weet (vragenronde)",
        "",
        "Robin beantwoordt de vragen van de kinderen met het taalmodel. Hij weet het volgende over zichzelf "
        "(daarnaast gebruikt hij zijn kennis uit de kennisbank van aflevering 0). De tekst staat in de je-vorm, zoals Robin "
        "hem te horen krijgt:",
        "",
        bullets(demo.ROBIN_PROFILE.split("OVER JOU (Robin):", 1)[1].split("Staat het antwoord hier niet")[0]),
        "",
        "Vraagt een kind wat Robin voelt of denkt, dan zegt hij eerlijk dat hij een machine is die mensen hebben "
        "gebouwd en geprogrammeerd, en dat hij niet denkt en voelt zoals een mens.",
        "",
        "## Bijlage B – Wat Robin weet in de oefenzaak",
        "",
        "Robin antwoordt in de oefenzaak alleen uit deze feiten. Past er geen feit bij de vraag, dan zegt hij "
        "bijvoorbeeld *'daar heb ik niet op gelet'* en noemt hij een ander feit dat erbij hoort. De feiten staan in de "
        "je-vorm, zoals Robin ze te horen krijgt.",
        "",
        bullets(demo.CASE_FACTS.split("Dit is wat je weet:", 1)[1]).replace("\n- ", "\n- ").replace(
            "HET VERGROOTGLAS", "**Het vergrootglas**").replace(
            "VANOCHTEND, HIER IN DIT LOKAAL", "\n**Vanochtend, hier in dit lokaal**").replace("VERDER", "\n**Verder**"),
        "",
        "**De oplossing** (Robin verklapt die niet): hij legde het vergrootglas in de vensterbank neer, achter een "
        "plantenpot, omdat hij allebei zijn handen nodig had voor de zware gieter.",
        "",
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out), encoding="utf-8")
    print(f"written: {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
