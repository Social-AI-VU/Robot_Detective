"""
Make the short versions of episodes 1–4 from the full episode JSONs.

    python utils/make_short_episodes.py

Writes two versions next to each full version (the full files are never changed):
- Episode_<n>_..._kort.json  the short version: 5 interviews (~60–65 min);
- Episode_<n>_..._3.json     3 interviews; the other characters give their clues in scripted lines,
                             and 2 children are note-keepers (THREE_INTERVIEWS, ~50 min).
Rerun it after editing a full episode. EPISODE_VERSION in an episode runner (or the launcher) picks
the version: "vol", "kort" or "3".

The 3-interview version also:
- puts the note-keepers (%user_notulist_1%, %user_notulist_2%) in the name lists, in place of the
  children whose characters are not interviewed, and lets Robin introduce them once;
- asks the note-keepers for the most important clue after every interview.

What the short version changes:
- Optionally fewer LLM interviews: for the characters listed in SCRIPT_INSTEAD_OF_INTERVIEW, the
  chitchat and interview scenes are removed (SCRIPTED holds the scripted replacement for each). Their scripted intro stays, and ends with a few scripted lines that give their key
  clues, plus a short writing break. Their scripted outro (packages, recordings, ...) stays.
  The children who would have interviewed them are left out of name lists and theory rounds.
- Kept interviews: no discussion pause before the interview. The block after the interview
  (discuss 1.5 min, share the most important clue, fill in the worksheet 1.5 min) stays as it is.
- Text trims from short_episode_trims.py: lines are shortened or dropped.
- Chitchats last at most CHITCHAT_SECONDS, interviews at most INTERVIEW_SECONDS, and the extra
  question rounds (Robin's practice questions, Yoyo's questions) at most EXTRA_LLM_SECONDS.
  Together that is about 20 minutes of chats + interviews per episode.
- Consecutive lines by the same speaker are merged into one line (same words, but each line
  costs ~2.5 s of overhead on the robot), up to MERGE_MAX_CHARS per line. Afterwards, lines longer
  than MAX_SAY_CHARS are split again at sentence ends (split_long_lines.py), so no line gets too long.
"""
import json
import re
from pathlib import Path

from short_episode_trims import TRIMS
from split_long_lines import split_long_lines

JSON_DIR = Path(__file__).resolve().parent.parent / "RobotDetective_Narrative_Jsons"
WRITE_SECONDS = 45
CHITCHAT_SECONDS = 60
INTERVIEW_SECONDS = 150
EXTRA_LLM_SECONDS = 60
EXTRA_LLM_IDS = ("Ep3_Scene_3_Robin_Oefenvragen", "Ep4_Scene_3_Yoyo_RAG_Vragen")
MERGE_MAX_CHARS = 300


def say(character, text):
    return {"type": "say", "character": character, "text": text}


def write_break(name):
    return [
        say("robin", f"Detectives, schrijf de clues van {name} op in jullie boekje."),
        {"type": "animation", "animation_name": "animations/Stand/Gestures/Thinking_3"},
        {"type": "timed_wait", "duration": WRITE_SECONDS},
    ]


# Per episode: scene-id prefix -> (display name, user variable, chitchat lines to drop from the end
# of the intro (matched by their start), scripted clue lines that replace chitchat + interview).
SCRIPTED = {
    "Episode_1_all_dialogs.json": {
        "Ep1_Scene_3_Trudy": ("Trudy", "user_trudy", ["Zeg %user_trudy%, welk liedje"], [
            say("robin", "Trudy, weet u misschien iets over de verdwenen achtbaan?"),
            say("trudy", "Oh jeetje! De nacht dat de achtbaan verdween, schrok ik me kapot. Er vloog een auto langs mijn "
                         "raam: de leenauto! En de volgende ochtend stond die gewoon weer in de garage."),
            say("trudy", "De achtbaan hoor ik niet meer rijden op het balkon. Maar uit de kelder dreunt steeds "
                         "harde muziek met een dikke bas. En vanavond zijn de jongens jarig: ik oefen al een liedje!"),
        ]),
        "Ep1_Scene_4_Eddy": ("Eddy", "user_eddy", ["%user_eddy%, hou jij ook van knutselen"], [
            say("robin", "Professor Eddy, deze detectives zijn op zoek naar de vermiste achtbaan!"),
            say("eddy", "Krijg nou! Die achtbaan heb ik samen met Toon en Rami gebouwd. Hij is van een bijzonder metaal: "
                        "stevig, maar veel lichter dan je denkt. We hebben alle onderdelen met een grote magneet op het balkon getakeld."),
            say("eddy", "Met zo'n magneet zou je hem dus ook zo weer kunnen meenemen... En nog iets fascinerends: mijn "
                        "aardbevingsapparaat meet sinds die nacht allemaal trillingen. Alsof er iets in de kelder beweegt!"),
        ]),
        "Ep1_Scene_5_Yoyo": ("Yoyo", "user_yoyo", ["Zeg %user_yoyo%"], [
            say("robin", "Yoyo, wij zoeken de verdwenen achtbaan van Toon en Rami. Weet jij er iets van?"),
            say("yoyo", "Nou... heel veel bewoners hadden last van het lawaai van die achtbaan. Misschien is er wel "
                        "iemand stiekem blij dat hij weg is."),
            say("yoyo", "En weet je wat ik nog weet? Professor Eddy heeft de achtbaan gebouwd met een hele grote "
                        "magneet. En volgens mij heeft Jennifer die magneet nu. Zij houdt van glimmende dingen."),
            say("yoyo", "Maar ik zou Toon en Rami nooit iets aandoen hoor, het zijn mijn beste vrienden. Ik zie jullie later!"),
        ]),
        "Ep1_Scene_7_Dj_Kata": ("Kata", "user_kata", ["Maar zeg, %user_kata%", "Wat voor muziek luister jij graag?"], [
            say("robin", "Maar Kata... Toon en Rami zijn erg verdrietig, want hun achtbaan is verdwenen. Weet jij er iets van?"),
            say("kata", "Oef... oké, oké, vooruit dan. Iemand heeft een mega groot cadeau voor het verjaardagsfeest van "
                        "Toon en Rami vanavond hier achtergelaten. Onder een doek. Ik heb niet gekeken hoor!"),
            say("kata", "En die nacht dat de achtbaan verdween, wilde ik boodschappen doen met de leenauto. Maar die was "
                        "bezet. Jennifer was er iets mee van plan."),
            say("kata", "En die achtbaan is toch van metaal? Ik hoorde dat ze hem met een magneet hebben gebouwd. Oké, ik moet weer draaien. Doeiii!"),
        ]),
    },
    "Episode_2_gigagiebels_all_dialogs.json": {
        "Ep2_Scene_6_Choukri": ("Shukri", "user_choukri", ["Wat is jullie lievelingstoetje?", "Houden jullie ook van toetjes"], [
            say("robin", "Shukri, er is iets vreemds aan de hand in de flat. Hezel en Heike hebben de Gigagiebels, door "
                         "een parfum uit een pakketje!"),
            say("choukri", "De Gigagiebels? Jeminee! Vanochtend lagen er heel veel pakketjes in de hal, zonder afzender, dus "
                           "zonder naam van wie ze kwamen, en zonder postzegels. De postbode was er niet eens. Ik heb Heike gevraagd ze rond te brengen."),
            say("choukri", "Weten jullie wie daar misschien meer van weet? Professor Eddy, die doet altijd rare proefjes. "
                           "Hij vertelde me dat zijn bijzondere cactus een paar dagen geleden is gestolen."),
        ]),
        "Ep2_Scene_7b_Jennifer": ("Jennifer", "user_jennifer", ["Zeg, zijn jullie weleens heel laat opgebleven"], [
            say("robin", "Jennifer, er is iets vreemds aan de hand. Hezel, Heike en Shukri hebben de Gigagiebels, door een "
                         "parfum uit een pakketje. En de cactus van professor Eddy is gestolen."),
            say("jennifer", "Een gestolen cactus? Wauw, wat mysterieus, schat! Weet je wat ik zag? Een paar nachten geleden, "
                            "rond drie uur, liep er iemand met een grote plant met een witte bloem de trap op, naar de "
                            "bovenste verdieping. Ik kon niet zien wie het was."),
            say("jennifer", "En de nacht daarna rook het daarboven heel vreemd en zoet, als een heldere nacht in de woestijn. "
                            "Dag schatten! Ik ga even bij mijn Heike kijken."),
        ]),
    },
    "Episode_3_kapotte_intercom_all_dialogs.json": {
        "Ep3_Scene_4_DJ_Kata": ("Kata", "user_kata", ["Zeg, als jullie zelf een track zouden maken"], [
            say("robin", "Mevrouw DJ Kata, we doen onderzoek naar de kapotte intercom. Weet u wat er mis was?"),
            say("kata", "Yes, boss. Hij is al een paar dagen kapot, en 's nachts is het gekraak het ergst. En check dit: "
                        "in het paneel was een draad losgehaald, en er zat een extra snoertje dat daar niet hoort."),
            say("kata", "Alsof iemand er iets op had aangesloten. Dat is echt geen ongelukje! Maar waarom zou iemand juist "
                        "de intercom willen gebruiken? Die hangt in de gangen van iedereen..."),
        ]),
        "Ep3_Scene_5_Trudy": ("Trudy", "user_trudy", ["Zeg kinders, wat doen jullie eigenlijk als jullie niet kunnen slapen?"], [
            say("robin", "Mevrouw Trudy, er is een opname van u, waarin u klaagt over de mixes van DJ Kata."),
            say("trudy", "Wat? Dat zei ik toch gewoon thuis, in mijn eigen keuken, tegen Hezel! Hoe kan iemand dat nou "
                         "gehoord hebben? Het enige wat daar in de buurt hangt, is het kastje van de intercom!"),
            say("trudy", "En weet je wat? Een paar nachten geleden kon ik niet slapen. Toen hoorde ik voetstappen in de "
                         "gang, bij de deur van mijn overburen. En daarna een zacht gekraak uit de intercom!"),
        ]),
        "Ep3_Scene_6_Heike": ("Heike", "user_heike", ["Wat is eigenlijk het"], [
            say("robin", "Heike, er is een opname van jou, waarin je zegt dat jullie de intercom vaker moeten slopen."),
            say("heike", "Haha, dat was een grapje! Dat zei ik thuis in de keuken tegen mijn vader, omdat hij zich steeds "
                         "rot schrok. Ik heb hem echt niet kapot gemaakt. Maar hoe kan iemand dat nou hebben opgenomen?"),
            say("heike", "Ik zie wel van alles als ik pakketjes bezorg. Stoep Tegel liep laatst met een koptelefoon op door "
                         "de gang, ze schreef steeds dingen op, en ze stond vlak bij het intercomkastje!"),
        ]),
    },
    "Episode_4_parkietenplaag_all_dialogs.json": {
        "Ep4_Scene_4_Trudy": ("Trudy", "user_trudy", ["Maar goed. Zeg kinders"], [
            say("robin", "Mevrouw Trudy, we willen uitzoeken hoe de parkietenplaag is ontstaan. Weet u daar iets van?"),
            say("trudy", "Och kinders, ik moet eerlijk zijn. Ik moest voor de tuin zorgen, maar door de drukte op mijn werk "
                         "heb ik dat helemaal laten liggen. Getsie, ik schaam me een beetje."),
            say("trudy", "Maar ik heb wel iets gevonden op internet! Een middeltje tegen vogelpoep. Het ruikt heerlijk naar "
                         "sinaasappel en vanille, het plakt een beetje, en je maakt er alles superschoon mee."),
            say("trudy", "Alleen heb ik het zelf niet. Iemand die heel graag kookt en veel ingrediënten in huis heeft, "
                         "heeft het misschien wel!"),
        ]),
        "Ep4_Scene_6_Heike": ("Heike", "user_heike", ["Wie zorgt er bij jullie thuis eigenlijk"], [
            say("robin", "Heike, wij willen uitzoeken hoe de parkietenplaag is ontstaan, en waar Stoep Tegel is."),
            say("heike", "Misschien komt het ook een beetje door mij. Ik vond buiten een klein gewond parkietje, en dat heb "
                         "ik mee naar huis genomen. Misschien heeft hij al zijn vrienden erbij gehaald!"),
            say("heike", "Maar ik heb een plan: een deep-clean-mobiel, gemaakt van al mijn skateboards! Ik heb alleen nog "
                         "een schoonmaakmiddel nodig. En iemand die hem kan besturen."),
            say("heike", "En Stoep Tegel... de laatste keer dat ik haar zag, was ze heel bleek en moe, en haar gordijnen "
                         "waren nog dicht. Zo had ik haar nog nooit gezien."),
        ]),
        "Ep4_Scene_8_DJ_Kata": ("Kata", "user_kata", ["Weet je, ik heb altijd wel gedroomd"], [
            say("robin", "Kata, we onderzoeken de parkietenplaag en de verdwijning van Stoep Tegel. Weet jij iets?"),
            say("kata", "Normaal help ik Stoep Tegel met het uitzenden van de Onderste Steen Boven. Maar deze week kwam ze "
                        "helemaal niet langs. Strange! Misschien heeft ze een writer's block: dan weet je even niet meer wat je moet schrijven."),
            say("kata", "En... oeps. Stoep Tegel vroeg me al lang geleden om de grasmaaier te maken. Helemaal vergeten! "
                        "Daarom is alles hier zo overwoekerd, helemaal dichtgegroeid! Ik ga er ASAP mee aan de slag!"),
        ]),
    },
}

# Which characters get scripted clues instead of an LLM interview in the short version.
# Every episode has exactly 5 interviews, so this stays empty except where an episode has more.
SCRIPT_INSTEAD_OF_INTERVIEW = {
    "Episode_1_all_dialogs.json": [],
    "Episode_2_gigagiebels_all_dialogs.json": [],
    "Episode_3_kapotte_intercom_all_dialogs.json": [],
    "Episode_4_parkietenplaag_all_dialogs.json": ["Ep4_Scene_8_DJ_Kata"],
}

# The 3-interview version: who gets scripted clues instead of an interview. Interviewed:
# ep1 Yoyo, Jennifer, Kata / ep2 Heike, Eddy, Toon / ep3 Trudy, Shukri, Stoep Tegel / ep4 Shukri, Hezel, Eddy.
# Across the 4 episodes every character is interviewed at least once.
THREE_INTERVIEWS = {
    "Episode_1_all_dialogs.json": ["Ep1_Scene_3_Trudy", "Ep1_Scene_4_Eddy"],
    "Episode_2_gigagiebels_all_dialogs.json": ["Ep2_Scene_6_Choukri", "Ep2_Scene_7b_Jennifer"],
    "Episode_3_kapotte_intercom_all_dialogs.json": ["Ep3_Scene_4_DJ_Kata", "Ep3_Scene_6_Heike"],
    "Episode_4_parkietenplaag_all_dialogs.json": ["Ep4_Scene_4_Trudy", "Ep4_Scene_6_Heike", "Ep4_Scene_8_DJ_Kata"],
}
# 3-interview version: the key clues of the characters who are not interviewed go to the interviewed
# characters (as something they saw themselves or heard from that neighbour), so no clue the mystery
# needs is lost. Added to the interview prompts (and the last-question prompts) of those characters.
# The clues never name a character who is not in that episode's story (NOT_IN_STORY): the character
# saw it, or knows it, themselves.
THREE_EXTRA_CLUES = {
    "Episode_1_all_dialogs.json": {
        # Eddy and Trudy are not in this story: their "how" (light metal, the magnet) goes to Yoyo.
        "Ep1_Scene_5_Yoyo": [
            "De achtbaan is van een bijzonder metaal: stevig, maar veel lichter dan je denkt. Toon en Rami hebben alle "
            "onderdelen met een grote magneet op het balkon getakeld.",
        ],
    },
    "Episode_2_gigagiebels_all_dialogs.json": {
        "Ep2_Scene_5_Heike": [
            "Vanochtend lagen er in de hal heel veel pakketjes, zonder afzender (dus zonder naam van wie ze kwamen) en "
            "zonder postzegels. De postbode was er niet eens geweest. Jij hebt ze rondgebracht.",
            "Een paar nachten geleden kon je niet slapen. Rond drie uur zag je iemand met een grote plant met een "
            "witte bloem de trap op lopen, naar de bovenste verdieping. Je kon niet zien wie het was.",
        ],
        "Ep2_Scene_7_Eddy": [
            "De nacht nadat je cactus verdween rook het op de bovenste verdieping heel vreemd en zoet, als een "
            "heldere nacht in de woestijn.",
        ],
    },
    "Episode_3_kapotte_intercom_all_dialogs.json": {
        "Ep3_Scene_7_Choukri": [
            "Je zag Stoep Tegel laatst met een koptelefoon op door de gang lopen. Ze schreef steeds dingen op, en ze "
            "stond vlak bij het intercomkastje.",
        ],
    },
    "Episode_4_parkietenplaag_all_dialogs.json": {
        "Ep4_Scene_5_Choukri": [
            "DJ Kata vertelde je dat Stoep Tegel deze week helemaal niet langs kwam om de Onderste Steen Boven uit te "
            "zenden. Kata denkt dat Stoep Tegel misschien niet meer weet wat ze moet schrijven.",
            "Heike heeft buiten een klein gewond parkietje gevonden en mee naar huis genomen.",
        ],
        "Ep4_Scene_7_Hazel": [
            "Heike vertelde je dat Stoep Tegel er de laatste keer heel bleek en moe uitzag, en dat haar gordijnen nog "
            "dicht waren.",
            "Niemand heeft de laatste weken voor de tuin gezorgd: alles is overwoekerd, helemaal dichtgegroeid, en "
            "daar bouwen de parkieten hun nesten.",
        ],
        "Ep4_Scene_9_Eddy": [
            "DJ Kata moest van Stoep Tegel al lang geleden de grasmaaier maken, maar dat is ze vergeten. Daarom is de "
            "tuin zo overwoekerd.",
        ],
    },
}
THREE_EXTRA_CLUES_TEXT = (
    "\n\nNOG MEER CLUES: Je weet ook dit, omdat je het zelf zag of hoorde. Dit zijn ook clues: geef "
    "ze op dezelfde manier, één per antwoord, als de vraag in de buurt komt of als het kind niet weet wat het moet "
    "vragen. Vertel ze in je eigen woorden.\n- "
)

# 3-interview version: characters who never appear in that episode's story. Nobody names them: the
# scripted lines are rewritten (THREE_TEXT_SUBS), the knowledge comes from copies without them
# (utils/make_three_version_knowledge.py, indexes <name>_3), and every LLM prompt gets NOT_IN_STORY_RULE.
NOT_IN_STORY = {
    "Episode_1_all_dialogs.json": ["Trudy", "professor Eddy"],
    "Episode_2_gigagiebels_all_dialogs.json": ["Shukri", "Jennifer"],
    "Episode_3_kapotte_intercom_all_dialogs.json": ["DJ Kata", "Heike"],
    "Episode_4_parkietenplaag_all_dialogs.json": ["Trudy"],
}
NOT_IN_STORY_RULE = (
    "\n\nWIE ER NIET IN DIT VERHAAL ZIT: {names} {verb} in dit verhaal niet mee. Noem {them} nooit, ook niet als de "
    "opgehaalde kennis of een eerdere zin over {them} gaat. Gaat een aanwijzing over iets wat {them} deed of zag, "
    "vertel die dan zonder naam, als iets wat je zelf weet of zag."
)
# Text replacements in every line and prompt of the episode (3-interview version), applied at the end.
THREE_TEXT_SUBS = {
    "Episode_1_all_dialogs.json": [
        ("samen met mijn broertje en professor Eddy", "samen met mijn broertje"),
        ("Gisteravond zag je Jennifer in de gang fluisteren met professor Eddy.",
         "Gisteravond zag je Jennifer in de gang fluisteren met iemand die je niet goed kon zien."),
        ("Daar heeft Eddy geholpen met het losschroeven van de achtbaan.",
         "Daar hebben Yoyo en ik de achtbaan losgeschroefd, en met mijn grote magneet tilden we de stukken zo naar "
         "binnen."),
        ("Trudy heeft hem netjes opgevouwen en in de achterbak van de leenauto gelegd.",
         "Hij is van heel licht metaal, dus alles paste in de achterbak van de leenauto."),
        ("En daarom zag Trudy de leenauto vliegen, had Yoyo het opeens over slingers, en zat er glitter op de "
         "schroevendraaier van professor Eddy!",
         "En daarom had Yoyo het opeens over slingers, had Jennifer een grote magneet, en had zij die nacht de "
         "leenauto!"),
    ],
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("met mijn moeder Jennifer.", "met mijn moeder."),
        ("met haar moeder Jennifer", "met haar moeder"),
        ("de zelfgemaakte pudding van Shukri", "zelfgemaakte pudding"),
        ("Dat Shukri weer lacht, dat Heike weer skatet", "Dat Heike weer skatet"),
        ("bij Hezel, bij Heike en bij Shukri", "bij Hezel en bij Heike"),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [
        ("Je krijgt dj-les van Kata, maar jij mixt alleen met elpees.", "Je mixt graag muziek, maar alleen met elpees."),
        ("Moet DJ Kata nou altijd die mixes van haar over de intercom laten horen?",
         "Moet die harde muziek nou altijd over de intercom klinken?"),
        ("Shukri vertelde over zijn vriendschap met Yoyo, en hoe DJ Kata hem leert dj-en. Van Heike hoorde ik dat ze "
         "de post bezorgt om de postbode te helpen.",
         "Shukri vertelde over zijn vriendschap met Yoyo, en over zijn elpees."),
    ],
    "Episode_4_parkietenplaag_all_dialogs.json": [
        ("het schoonmaakmiddeltje van Trudy", "het wondermiddeltje tegen vogelpoep"),
        ("Zeg dat het precies is wat Trudy zoekt.",
         "Zeg dat het precies het wondermiddeltje tegen vogelpoep is dat de detectives zoeken."),
        ("dat je Trudy graag wilt helpen", "dat je graag helpt om de flat weer schoon te krijgen"),
        ("schoonmaakmiddel dat Trudy zocht", "schoonmaakmiddel tegen vogelpoep"),
        ("en Trudy en Eddy maaiden samen de tuin", "en Eddy maaide de tuin"),
    ],
}
# Knowledge indexes that have a copy per variant (index name + "_3" / "_4").
from make_three_version_knowledge import VARIANTS as _KNOWLEDGE_VARIANTS


def knowledge_indexes(suffix):
    episodes, _ = _KNOWLEDGE_VARIANTS[suffix]
    return {index for _, _, chars in episodes.values() for index in chars.values()}


def keep_to_story(scenes, filename, variant=None):
    """3/4-interview versions: no mention of characters who are not in this story (see NOT_IN_STORY)."""
    variant = variant or VARIANTS["_3"]
    names = variant["not_in_story"].get(filename, [])
    rule = NOT_IN_STORY_RULE.format(
        names=" en ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " en " + names[-1],
        verb="speelt" if len(names) == 1 else "spelen",
        them="hen" if len(names) > 1 else "haar" if names[0] in ("Trudy", "DJ Kata", "Jennifer", "Heike") else "hem")
    subs = variant["text_subs"].get(filename, [])
    indexes = knowledge_indexes(variant["knowledge"])
    used = set()

    def fix(node):
        if isinstance(node, list):
            for item in node:
                fix(item)
            return
        if not isinstance(node, dict):
            return
        for key in ("text", "prompt", "llm_followup"):
            if isinstance(node.get(key), str):
                for old, new in subs:
                    if old in node[key]:
                        node[key] = node[key].replace(old, new)
                        used.add(old)
        if node.get("index_name") in indexes:
            node["index_name"] += variant["knowledge"]
        if names and isinstance(node.get("prompt"), str) and (node.get("type") in ("llm_based", "ask_llm")):
            node["prompt"] += rule
        for value in node.values():
            if isinstance(value, (dict, list)):
                fix(value)

    fix(scenes)
    for old, _ in subs:
        if old not in used:
            print(f"  [story] {filename}: text not found: {old[:60]!r}")


def add_extra_clues(scenes, filename, extra_clues=None):
    for prefix, clues in (THREE_EXTRA_CLUES if extra_clues is None else extra_clues).get(filename, {}).items():
        targets = [d for d in scenes if d["id"] in (prefix + "_RAG_Interview", prefix + "_RAG_Interview_Laatste_Vraag")]
        if not targets:
            print(f"  [clues] {prefix}: no interview found; its extra clues are not used")
        for d in targets:
            d["prompt"] = d.get("prompt", "") + THREE_EXTRA_CLUES_TEXT + "\n- ".join(clues)


NOTEKEEPERS = ["user_notulist_1", "user_notulist_2"]
NOTEKEEPER_INTRO = ("%user_notulist_1% en %user_notulist_2%, jullie zijn vandaag onze notulisten! Jullie krijgen de "
                    "werkbladen. Daarin schrijven jullie tijdens de gesprekken de clues op, en na elk gesprek vertellen "
                    "jullie mij wat de allerbelangrijkste clue was.")
# 3-interview version: only the note-keepers have a worksheet; the interviewers just ask the questions.
NOTEKEEPER_WORKSHEET_SUBS = [
    (r"(jij gaat vandaag de vragen aan (.+?) stellen!) Pak je werkblad er maar bij en stel je vragen aan \2\.", r"\1"),
    (r"Pak je werkblad er maar bij en stel je vragen aan", "Stel je vragen maar aan"),
    (r"jij mag nu je werkblad erbij pakken en je vragen aan (.+?) stellen", r"jij mag nu je vragen aan \1 stellen"),
    (r"Ik geef jullie nu een halve minuut om het werkblad te bekijken",
     "%user_notulist_1% en %user_notulist_2%, ik geef jullie nu een halve minuut om het werkblad te bekijken"),
    (r"En na elk gesprek schrijf je ook op hoe jij je voelde\.",
     "En na elk gesprek schrijven de notulisten ook op hoe jullie je voelden."),
    (r"Na elke ondervraging schrijven jullie in je werkblad de clues op",
     "Na elke ondervraging schrijven de notulisten in het werkblad de clues op"),
]
INTERVIEWERS_INTRO = "En {names}, jullie {count} zijn vandaag onze interviewers! Jullie stellen de vragen aan de bewoners."
# Optional, per episode: Robin hands out the roles at the start (3-interview version). The lines go
# right before the line that starts with the anchor text in that scene; they replace the short
# note-keeper introduction after the name list.
ROLE_INTROS = {
    "Episode_1_all_dialogs.json": ("Ep1_Scene_1_Intro", "Kom, dan gaan we naar Toon en Rami", [
        say("robin", "Echte detectives werken samen, en iedereen krijgt vandaag een eigen rol!"),
        say("robin", "Twee van jullie worden notulist. Een notulist is iemand die tijdens een gesprek goed luistert "
                     "en alles opschrijft wat belangrijk is, zodat we niets vergeten."),
        say("robin", NOTEKEEPER_INTRO),
        say("robin", "En dan onze drie interviewers: %user_yoyo%, %user_jennifer% en %user_kata%!"),
        say("robin", "%user_yoyo%, jij mag straks meneer Yoyo interviewen. Hij is de conciërge van de flat, met een "
                     "enorme sleutelbos, en een van de beste vrienden van Toon en Rami. Ik weet zeker dat jij hem goed "
                     "aan de praat krijgt!"),
        say("robin", "%user_jennifer%, jij mag straks Jennifer interviewen. Zij is erg mysterieus, maar ik denk dat jij "
                     "wel goede vragen kunt bedenken voor haar!"),
        say("robin", "En %user_kata%, jij mag straks DJ Kata interviewen. Zij woont in de kelderdisco en houdt van "
                     "harde muziek. Je praat met haar via de intercom, dus praat maar lekker duidelijk!"),
    ]),
}

# The 3-interview version leaves the other characters out completely (no scripted lines), and has
# no puzzles (no rebuses, no wiring puzzle). Where the story needs something from a character that
# is left out, Robin says it himself in a short bridge, which takes the place of that character's
# intro scene. Characters without a bridge disappear without a trace.
BRIDGES = {
    "Ep3_Scene_4_DJ_Kata": [
        say("robin", "We staan voor de deur van flatgebouw De Smaragd, en ik bel aan bij de intercom. Maar het blijft "
                     "stil: de intercom doet het echt niet!"),
        say("robin", "Gelukkig staat de deur op een kier. En kijk: het paneel van de intercom staat open. Er is een draad "
                     "losgehaald, en er zit een extra snoertje aan dat hier niet hoort. Alsof iemand er stiekem iets op "
                     "heeft aangesloten!"),
        say("robin", "Dat is vast geen ongelukje. Onthoud deze clue goed, detectives. Kom, we gaan naar binnen."),
    ],
    "Ep4_Scene_4_Trudy": [
        say("robin", "Ik heb op internet gezocht hoe je vogelpoep weg krijgt. Er bestaat een wondermiddeltje! Het ruikt "
                     "naar sinaasappel en vanille, en het plakt een beetje."),
        say("robin", "Iemand die heel graag kookt en veel ingrediënten in huis heeft, heeft het misschien."),
    ],
    "Ep4_Scene_6_Heike": [
        say("robin", "Kijk, op de deur van Heike hangt een briefje. Er staat: ik bouw een deep-clean-mobiel van al mijn "
                     "skateboards! Ik zoek nog iemand die hem kan besturen."),
        say("robin", "Interessant... Kom, we lopen door naar Hezel."),
    ],
    "Ep4_Scene_8_DJ_Kata": [
        say("robin", "In de kelder vinden we DJ Kata, met een lashelm op. Ze heeft een groot geluidssysteem gebouwd om de "
                     "parkieten weg te jagen. Luister maar!"),
        {"type": "play", "audio": "sounds/birdie_soundsystem.wav"},
        say("robin", "Oei, wat een afschuwelijke beat! En kijk: de parkieten vliegen er juist naartoe, en gaan er "
                     "gezellig op zitten!"),
        say("robin", "Kata wil de parkieten diervriendelijk weglokken, naar het Bliksembos. Daarvoor heeft ze de lokroep "
                     "van een parkiet nodig: het geluid waarmee parkieten elkaar roepen. Wie weet alles over dieren? "
                     "Professor Eddy! Kom, we gaan naar Eddy."),
    ],
}
# Characters whose closing scene (what happens after their interview) is kept: it has no lines of
# their own, only Stoep Tegel's recordings or Robin, and the story needs it.
KEEP_CLOSING = {"Ep3_Scene_4_DJ_Kata", "Ep3_Scene_6_Heike", "Ep4_Scene_4_Trudy", "Ep4_Scene_6_Heike"}

# Text changes for the short version (5 interviews): no puzzles (no rebuses, no wiring puzzle).
# Same operations as THREE_EDITS below.
KORT_EDITS = {
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("sub", "Ep2_Scene_2_Mysterie", "Dat vinden jullie in je detectiveboek.", "Er staat: vraag Shukri of Heike over de giebels!"),
        ("sub", "Ep2_Scene_2_Mysterie", "Helpen jullie mij het te ontcijferen?", "Helpen jullie mij dit mysterie op te lossen?"),
        ("set", "Ep2_Scene_4_Rebus", [say("robin", "Shukri of Heike dus! We gaan eerst naar Heike, want zij woont het "
                                                   "dichtstbij. Daarna gaan we naar Shukri.")]),
        ("cut_from", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Kunnen jullie ontcijferen"),
        ("sub", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Oh kijk, ze heeft iets opgeschreven.", ""),
        ("append", "Ep2_Scene_5_Heike_Interview_Afsluiten", [
            say("robin", "Nu kan Heike ons niets meer vertellen. Kom, we gaan naar Shukri, zoals Hezel zei!"),
        ]),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [
        ("cut_between", "Ep3_Scene_4_DJ_Kata", "Detectives, pak je werkblad erbij", "Is het gelukt"),
        ("sub", "Ep3_Scene_4_DJ_Kata", "Pfoeh, wat een rust opeens",
         "Kijk, ik zie het al! Die ene draad zat los. Zo, gefikst! Pfoeh, wat een rust opeens"),
    ],
}

# After every interview, discussing and writing are one break (both short versions).
COMBINED_BREAK_SECONDS = 120
# 3-interview version: the note-keepers have the worksheets, so they do the writing.
NOTEKEEPER_BREAK_TEXT = ("Overleg nu samen: welke clues hebben jullie van {name} gehoord, en hoe voelde je je tijdens het "
                         "gesprek? %user_notulist_1% en %user_notulist_2%, jullie schrijven het meteen op in het "
                         "werkblad. Jullie krijgen twee minuten.")
COMBINED_BREAK_TEXT = ("Overleg nu samen en schrijf meteen in jullie werkblad: welke clues hebben jullie van {name} "
                       "gehoord, en hoe voelde je je tijdens het gesprek? Jullie krijgen twee minuten.")

# Text changes for the 3-interview version, so the kept scenes no longer point to left-out
# characters or puzzles. Applied after the trims, before lines are merged.
#   ("sub", scene, old, new)        replace text (also in prompts); a line that becomes empty is dropped
#   ("set", scene, [moves])         replace all moves of the scene
#   ("cut_from", scene, start)      drop the line containing `start` and everything after it
#   ("cut_between", scene, a, b)    drop from the line containing `a` up to the line containing `b`
#   ("append", scene, [moves])      add moves at the end of the scene
THREE_EDITS = {
    "Episode_1_all_dialogs.json": [
        ("sub", "Ep1_Scene_2_Toon_Rami", "de eerste bewoner: Trudy", "de eerste bewoner: meneer Yoyo, de conciërge"),
    ],
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("sub", "Ep2_Scene_2_Mysterie", "Dat vinden jullie in je detectiveboek.", "Er staat: vraag Heike over de giebels!"),
        ("sub", "Ep2_Scene_2_Mysterie", "Helpen jullie mij het te ontcijferen?", "Helpen jullie mij dit mysterie op te lossen?"),
        ("set", "Ep2_Scene_4_Rebus", [say("robin", "Heike dus! Zij woont hier vlakbij. Kom, we gaan naar Heike.")]),
        ("cut_between", "Ep2_Scene_5_Heike", "Laten we aanbellen", "Roep haar maar"),   # Jennifer opens the door
        ("sub", "Ep2_Scene_5_Heike", "Kunnen jullie me helpen Heike te roepen?",
         "Heike is vast ergens aan het skateboarden. Kunnen jullie me helpen haar te roepen?"),
        ("cut_from", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Kunnen jullie ontcijferen"),
        ("sub", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Oh kijk, ze heeft iets opgeschreven.", ""),
        ("append", "Ep2_Scene_5_Heike_Interview_Afsluiten", [
            say("robin", "Nu kan Heike ons niets meer vertellen. Wie weet er meer over rare luchtjes en bijzondere "
                         "planten? Professor Eddy! Kom, we gaan naar Eddy."),
        ]),
        ("sub", "Ep2_Scene_7_Eddy_After_Chitchat", "Hezel, Heike en Shukri hebben", "Hezel en Heike hebben"),
        ("sub", "Ep2_Scene_9_Toon_Rami_After_Chitchat", "Er hebben drie bewoners de Gigagiebels gekregen",
         "Hezel en Heike hebben de Gigagiebels gekregen"),
        ("sub", "Ep2_Scene_10_Ontknoping", "Jullie spraken met Heike, Shukri, Eddy, Jennifer en Toon",
         "Jullie spraken met Heike, Eddy en Toon"),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [
        ("cut_between", "Ep3_Scene_5_Trudy_Interview_Afsluiten", "Ik ben iets nieuws op het spoor", "op naar Heike"),
    ],
    "Episode_4_parkietenplaag_all_dialogs.json": [
        ("sub", "Ep4_Scene_3_Yoyo_Afsluiten", "Hé, horen jullie dat? Dat klinkt als Trudy!", ""),
        ("sub", "Ep4_Scene_5_Choukri_Interview_Laatste_RAG", "het middeltje van Trudy", "het wondermiddeltje"),
        ("sub", "Ep4_Scene_5_Choukri_Interview_Afsluiten",
         "Shukri, kun jij dat naar Trudy brengen? Ik denk dat ze daar heel blij mee is.",
         "Shukri, wil jij daarmee helpen de flat schoon te maken?"),
        ("cut_from", "Ep4_Scene_5_Choukri_Interview_Afsluiten", "Laten we met een andere bewoner gaan praten"),
        ("append", "Ep4_Scene_5_Choukri_Interview_Afsluiten", [say("robin", "Kom, we gaan verder speuren!")]),
    ],
}
NOTEKEEPER_TURN ="Notulisten %user_notulist_1% en %user_notulist_2%, nu is het jullie beurt!"
NOTEKEEPER_QUESTION = "Vertel eens: wat hebben jullie allemaal ontdekt in dit gesprek? Begin maar met de allerbelangrijkste clue!"
GROUP_QUESTION = "Wie vertelt wat jullie allemaal ontdekt hebben? Begin maar met de allerbelangrijkste clue!"
# After an interview the children summarise first; Robin no longer summarises right after the
# interview, but reacts to what they say and fills in what they missed (from the conversation itself,
# no knowledge base: that could give away clues the character never told).
CLUE_REACTION_PROMPT = (
    "Je bent Robin de robotdetective. Je vroeg de kinderen net wat ze allemaal ontdekt hebben in het gesprek met "
    "{name}, en wat de allerbelangrijkste clue was. Reageer op hun antwoord in hooguit 4 korte zinnen in simpele "
    "taal voor kinderen van 8 tot 11 jaar.\n"
    "- Begin met een compliment, en noem concreet wat ze goed hadden.\n"
    "- Klopt iets niet met wat {name} vertelde, zeg dan vriendelijk wat {name} wel zei.\n"
    "- Vul daarna aan: noem kort hooguit twee belangrijke aanwijzingen die {name} hierboven in het gesprek gaf en die de "
    "kinderen niet noemden, bijvoorbeeld: 'En {name} vertelde ook nog dat ...'. Hadden ze alles al, zeg dan dat ze "
    "niets gemist hebben.\n"
    "- Zeggen ze dat ze het niet weten, of verstond je ze niet: zeg dat dat niet erg is, en vertel zelf kort de "
    "twee belangrijkste aanwijzingen van {name}.\n"
    "- Noem alleen dingen die {name} hierboven in het gesprek echt heeft gezegd. Verzin niets en verklap de "
    "oplossing van het mysterie niet.\n"
    "- Sluit af met één korte zin dat de bewoners van De Smaragd niet altijd de waarheid vertellen, dus dat we nog "
    "moeten uitzoeken of het klopt. Zeg dat elke keer een beetje anders.\n"
    "- Wat de kinderen zeggen komt via spraakherkenning binnen en kan fouten bevatten: ga uit van wat ze "
    "waarschijnlijk bedoelden.\n"
    "Stel geen vraag."
)

SUFFIXES_TO_DROP = ["_RAG_Chitchat", "_After_Chitchat", "_RAG_Interview", "_Interview_Laatste_RAG",
                    "_RAG_Interview_Laatste_Vraag"]
CLOSING_SUFFIXES = ["_Interview_Afsluiten", "_After_Interview"]


def text(m):
    return m.get("text", "") if isinstance(m, dict) else ""


def find(moves, start_pred, after=0):
    return next((i for i in range(after, len(moves)) if start_pred(moves[i])), None)


def remove_pre_interview_pause(moves):
    """Drop 'Overleg eerst even samen: welke vragen ...' through its ask_yesno + branch."""
    i = find(moves, lambda m: text(m).startswith("Overleg eerst even samen: welke vragen"))
    if i is None:
        return
    j = find(moves, lambda m: m.get("type") == "ask_yesno", i)
    if i > 0 and moves[i - 1].get("discussion_tip"):  # Robin's tip for that discussion goes with it
        i -= 1
    del moves[i:j + 2]  # ask_yesno and its branch


def strip_closing(moves):
    """For a scripted character: keep only what comes after the writing break (packages, recordings, ...)."""
    end = None
    for i, m in enumerate(moves):
        if text(m).startswith("Zo, ik hoop dat het allemaal is gelukt"):
            end = i
    return moves[end + 1:] if end is not None else []


def drop_users_from_text(s, dropped, replace=None):
    """'%a%, %b%, %c% en %d%' -> same list without the dropped names, re-joined.
    replace maps a dropped name to the name that takes its place in the list (the note-keepers)."""
    replace = replace or {}

    def rejoin(match):
        names = []
        for n in re.findall(r"%user_\w+%", match.group(0)):
            u = n.strip("%")
            if u in replace:
                names.append(f"%{replace[u]}%")
            elif u not in dropped:
                names.append(n)
        if not names:
            return ""
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " en " + names[-1]
    return re.sub(r"%user_\w+%(?:(?:, | en )%user_\w+%)+", rejoin, s)


def drop_user_turns(moves, dropped, replace=None):
    """Remove a say addressed to a dropped child, plus the question and branch that follow it."""
    out, skip = [], 0
    for i, m in enumerate(moves):
        if skip:
            skip -= 1
            continue
        if m.get("type") == "branch":
            for case in m["cases"]:
                m["cases"][case] = drop_user_turns(m["cases"][case], dropped, replace)
        t = drop_users_from_text(text(m), dropped, replace)  # first take dropped children out of name lists
        if m.get("type") == "say" and any(f"%{u}%" in t for u in dropped):  # still addressed to one of them
            nxt = moves[i + 1] if i + 1 < len(moves) else {}
            if nxt.get("type", "").startswith("ask_"):
                skip = 2 if i + 2 < len(moves) and moves[i + 2].get("type") == "branch" else 1
            continue
        if isinstance(m, dict) and "text" in m:
            m["text"] = t
        out.append(m)
    return out


def apply_trims(moves, rules, used):
    """Shorten or drop lines by the (start of line, new text) rules; returns the new move list."""
    out, skip_branch = [], False
    for m in moves:
        if skip_branch and m.get("type") == "branch":
            skip_branch = False
            continue
        skip_branch = False
        if m.get("type") == "branch":
            for case in m["cases"]:
                m["cases"][case] = apply_trims(m["cases"][case], rules, used)
        text = m.get("text", "").lstrip() if m.get("type") in ("say", "ask_open", "ask_yesno", "ask_options") else ""
        rule = next((r for r in rules if text and 0 <= text.find(r[0]) <= 4), None)
        if rule:
            used.add(rule[0])
            if rule[1] is None:
                skip_branch = m["type"].startswith("ask_")  # a dropped question takes its answers with it
                continue
            m["text"] = rule[1]
        out.append(m)
    return out


def merge_lines(moves):
    """Join consecutive say moves by the same speaker (animations between them are dropped)."""
    out = []
    for m in moves:
        if m.get("type") == "branch":
            for case in m["cases"]:
                m["cases"][case] = merge_lines(m["cases"][case])
        prev = next((x for x in reversed(out) if x.get("type") != "animation"), None)
        if (m.get("type") == "say" and prev is not None and prev.get("type") == "say"
                and prev.get("character") == m.get("character")
                and len(prev["text"]) + len(m["text"]) < MERGE_MAX_CHARS):
            first = prev["text"].rstrip()
            if first and first[-1].isalnum():
                first += "."
            prev["text"] = f"{first} {m['text'].strip()}"
            while out and out[-1] is not prev and out[-1].get("type") == "animation":
                out.pop()
            continue
        out.append(m)
    return out


def notekeepers_share_clue(moves):
    """After an interview the note-keepers (not just anyone) give Robin the most important clue."""
    for i, m in enumerate(moves):
        if m.get("type") == "ask_open" and text(m).startswith("Wie vertelt welke clue jullie samen het belangrijkst"):
            m["text"] = NOTEKEEPER_QUESTION
            moves.insert(i, say("robin", NOTEKEEPER_TURN))
            return


def robin_reacts_to_clue(scenes):
    """After an interview: the children summarise what they found out and name the most important clue,
    and Robin reacts with the LLM (ask_llm, one turn): compliments, corrects and fills in what they
    missed. His own summary right after the interview ("Even op een rijtje: ...") is dropped, so the
    children get to summarise first."""
    by_id = {d["id"]: d for d in scenes}
    for d in scenes:
        if not d["id"].endswith(tuple(CLOSING_SUFFIXES)):
            continue
        moves = d.get("moves", [])
        i = find(moves, lambda m: m.get("type") == "ask_open" and m.get("set_variable", "").startswith("overleg_clues_"))
        if i is None:
            continue
        prefix = re.sub(r"_(Interview_Afsluiten|After_Interview)$", "", d["id"])
        interview = by_id.get(prefix + "_RAG_Interview")
        if interview is None:
            continue
        s = find(moves, lambda m: m.get("type") == "ask_llm" and "Vat nu kort samen" in m.get("prompt", ""))
        summary = moves[s].get("prompt", "") if s is not None else ""
        found = re.search(r"hebben net (.+?) ondervraagd", summary)
        if s is not None and s < i:
            del moves[s]
            i -= 1
        names = {"toon": "Toon", "rami": "Rami", "s_tegel": "Stoep Tegel", "choukri": "Shukri", "hazel": "Hezel",
                 "kata": "DJ Kata", "eddy": "professor Eddy"}
        character = interview.get("character", "")
        name = found.group(1) if found else names.get(character, character.capitalize() or "de bewoner")
        ask = moves[i]
        reaction = {"type": "ask_llm", "character": ask.get("character", "robin"),
                    "prompt": CLUE_REACTION_PROMPT.format(name=name), "max_turns": 1, "speak_first": False,
                    "rag_enabled": False}
        end = i + 1
        if end < len(moves) and moves[end].get("type") == "branch":
            end += 1
        question = ask["text"]
        if question.startswith("Wie vertelt welke clue"):  # short version: the whole group answers
            question = GROUP_QUESTION
        moves[i:end] = [say(ask.get("character", "robin"), question), reaction]


def worksheets_to_notekeepers(moves):
    for m in moves:
        if m.get("type") == "branch":
            for case in m["cases"].values():
                worksheets_to_notekeepers(case)
        if "text" in m:
            for pattern, repl in NOTEKEEPER_WORKSHEET_SUBS:
                m["text"] = re.sub(pattern, repl, m["text"])


def interviewers_intro(data):
    """Robin names the interviewers: the children whose character is interviewed."""
    users = []
    for d in data:
        if d["id"].endswith("_RAG_Interview"):
            for var in re.findall(r"%(user_\w+)%", d.get("prompt", "") + json.dumps(d.get("moves", []))):
                if not var.startswith("user_notulist") and var != "user_teacher" and var not in users:
                    users.append(var)
    if not users:
        return []
    names = [f"%{v}%" for v in users]
    count = {2: "twee", 3: "drie", 4: "vier", 5: "vijf"}.get(len(names), str(len(names)))
    return [say("robin", INTERVIEWERS_INTRO.format(names=", ".join(names[:-1]) + " en " + names[-1]
                                                   if len(names) > 1 else names[0], count=count))]


def introduce_notekeepers(data, filename, role_intros=None):
    """Robin hands out the roles (ROLE_INTROS), or else introduces the note-keepers right after the
    first name list they appear in."""
    role_intros = ROLE_INTROS if role_intros is None else role_intros
    if filename in role_intros:
        scene_id, anchor, lines = role_intros[filename]
        scene = next((d for d in data if d["id"] == scene_id), None)
        moves = scene["moves"] if scene else []
        i = find(moves, lambda m: m.get("type") == "say" and text(m).strip().startswith(anchor))
        if i is not None:
            moves[i:i] = [dict(m) for m in lines]
            return
        print(f"  [rollen] {scene_id}: no line starts with {anchor!r}; falling back to the short introduction")
    for d in sorted(data, key=lambda d: d.get("position", 0)):
        moves = d.get("moves", [])
        for i, m in enumerate(moves):
            if m.get("type") == "say" and "%user_notulist_1%" in text(m) and "robin" in d.get("characters", {}):
                moves[i + 1:i + 1] = [say("robin", NOTEKEEPER_INTRO)] + interviewers_intro(data)
                return
    print("  [notulisten] no name list with the note-keepers found; Robin does not introduce them")


def combine_discussion_and_writing(moves, notekeepers=False, seconds=None):
    """One break after an interview: discuss and write at the same time, then share the clue.

    Before: "Overleg nu samen ..." + pause, share the most important clue, "Schrijf nu in jullie
    werkblad ..." + pause. After: one instruction + one pause, then share the clue."""
    i = find(moves, lambda m: text(m).startswith("Overleg nu samen: welke clues hebben jullie van"))
    if i is None:
        return
    name = re.search(r"van (.+?) gehoord", text(moves[i])).group(1)
    w = find(moves, lambda m: text(m).startswith("Schrijf nu in jullie werkblad de clues van"), i)
    pause1 = find(moves, lambda m: m.get("type") == "timed_wait", i)
    if w is None or pause1 is None or pause1 > w:
        return
    pause2 = find(moves, lambda m: m.get("type") == "timed_wait", w)
    moves[i]["text"] = (NOTEKEEPER_BREAK_TEXT if notekeepers else COMBINED_BREAK_TEXT).format(name=name)
    seconds = seconds or COMBINED_BREAK_SECONDS
    moves[pause1]["duration"] = seconds
    if seconds != 120:
        moves[i]["text"] = moves[i]["text"].replace(
            "Jullie krijgen twee minuten.",
            "Jullie krijgen anderhalve minuut." if seconds == 90 else f"Jullie krijgen {seconds} seconden.")
    del moves[w:pause2 + 1]   # the separate writing instruction, its animation and its pause


def apply_three_edits(by_id, filename, edits=None):
    """Apply THREE_EDITS (or the given edits) to the scenes of one episode; reports edits that matched nothing."""
    edits = THREE_EDITS if edits is None else edits

    def sub_moves(moves, old, new):
        hits, out, skip_branch = 0, [], False
        for m in moves:
            if skip_branch and m.get("type") == "branch":
                skip_branch = False
                continue
            skip_branch = False
            if m.get("type") == "branch":
                for case in m["cases"]:
                    n, m["cases"][case] = sub_moves(m["cases"][case], old, new)
                    hits += n
            if isinstance(m.get("prompt"), str) and old in m["prompt"]:
                m["prompt"] = m["prompt"].replace(old, new)
                hits += 1
            if isinstance(m.get("text"), str) and old in m["text"]:
                m["text"] = " ".join(m["text"].replace(old, new).split())
                hits += 1
                if not m["text"]:
                    skip_branch = m["type"].startswith("ask_")
                    continue
            out.append(m)
        return hits, out

    def find_top(moves, needle):
        return next((i for i, m in enumerate(moves) if needle in text(m)), None)

    for op, sid, *args in edits.get(filename, []):
        scene = by_id.get(sid)
        if scene is None:
            print(f"  [3] {op} {sid}: scene not found")
            continue
        ms = scene["moves"]
        ok = True
        if op == "sub":
            hits, scene["moves"] = sub_moves(ms, args[0], args[1])
            if isinstance(scene.get("prompt"), str) and args[0] in scene["prompt"]:
                scene["prompt"] = scene["prompt"].replace(args[0], args[1])
                hits += 1
            ok = hits > 0
        elif op == "set":
            scene["moves"] = [dict(m) for m in args[0]]
        elif op == "append":
            ms.extend(dict(m) for m in args[0])
        elif op == "cut_from":
            i = find_top(ms, args[0])
            ok = i is not None
            if ok:
                del ms[i:]
        elif op == "cut_between":
            i = find_top(ms, args[0])
            j = find_top(ms, args[1]) if i is not None else None
            ok = i is not None and j is not None and j >= i
            if ok:
                end = j + 2 if ms[j].get("type", "").startswith("ask_") and j + 1 < len(ms) \
                    and ms[j + 1].get("type") == "branch" else j + 1
                del ms[i:end]
        if not ok:
            print(f"  [3] {op} {sid}: {args[0]!r} not found")


# ---------------------------------------------------------------------------------------------------
# The 4-interview version (Episode_<n>_..._4.json): 4 interviews, 4 interviewers and 1 note-keeper, and
# no get-to-know chat: after a character's intro the interview starts straight away.
# ---------------------------------------------------------------------------------------------------
FOUR_INTERVIEWS = {
    "Episode_1_all_dialogs.json": ["Ep1_Scene_3_Trudy"],
    "Episode_2_gigagiebels_all_dialogs.json": ["Ep2_Scene_6_Choukri"],
    "Episode_3_kapotte_intercom_all_dialogs.json": ["Ep3_Scene_4_DJ_Kata"],
    "Episode_4_parkietenplaag_all_dialogs.json": ["Ep4_Scene_4_Trudy", "Ep4_Scene_8_DJ_Kata"],
}
NOT_IN_STORY_4 = {
    "Episode_1_all_dialogs.json": ["Trudy"],
    "Episode_2_gigagiebels_all_dialogs.json": ["Shukri"],
    "Episode_3_kapotte_intercom_all_dialogs.json": ["DJ Kata"],
    "Episode_4_parkietenplaag_all_dialogs.json": ["Trudy"],
}
FOUR_EDITS = {
    "Episode_1_all_dialogs.json": [
        ("sub", "Ep1_Scene_2_Toon_Rami", "de eerste bewoner: Trudy", "de eerste bewoner: professor Eddy, de uitvinder"),
    ],
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("sub", "Ep2_Scene_2_Mysterie", "Dat vinden jullie in je detectiveboek.", "Er staat: vraag Heike over de giebels!"),
        ("sub", "Ep2_Scene_2_Mysterie", "Helpen jullie mij het te ontcijferen?", "Helpen jullie mij dit mysterie op te lossen?"),
        ("set", "Ep2_Scene_4_Rebus", [say("robin", "Heike dus! Zij woont hier vlakbij. Kom, we gaan naar Heike.")]),
        ("cut_from", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Kunnen jullie ontcijferen"),
        ("sub", "Ep2_Scene_5_Heike_Interview_Afsluiten", "Oh kijk, ze heeft iets opgeschreven.", ""),
        ("append", "Ep2_Scene_5_Heike_Interview_Afsluiten", [
            say("robin", "Nu kan Heike ons niets meer vertellen. Wie weet er meer over rare luchtjes en bijzondere "
                         "planten? Professor Eddy! Kom, we gaan naar Eddy."),
        ]),
        ("sub", "Ep2_Scene_7_Eddy_After_Chitchat", "Hezel, Heike en Shukri hebben", "Hezel en Heike hebben"),
        ("sub", "Ep2_Scene_7b_Jennifer_After_Chitchat", "Hezel, Heike en Shukri hebben", "Hezel en Heike hebben"),
        ("sub", "Ep2_Scene_9_Toon_Rami_After_Chitchat", "Er hebben drie bewoners de Gigagiebels gekregen",
         "Hezel en Heike hebben de Gigagiebels gekregen"),
        ("sub", "Ep2_Scene_10_Ontknoping", "Jullie spraken met Heike, Shukri, Eddy, Jennifer en Toon",
         "Jullie spraken met Heike, Eddy, Jennifer en Toon"),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [],
    "Episode_4_parkietenplaag_all_dialogs.json": THREE_EDITS["Episode_4_parkietenplaag_all_dialogs.json"],
}
FOUR_TEXT_SUBS = {
    "Episode_1_all_dialogs.json": [
        ("Trudy heeft hem netjes opgevouwen en in de achterbak van de leenauto gelegd.",
         "Hij is van heel licht metaal, dus alles paste in de achterbak van de leenauto."),
        ("En daarom zag Trudy de leenauto vliegen, had Yoyo het opeens over slingers, en zat er glitter op de "
         "schroevendraaier van professor Eddy!",
         "En daarom had Yoyo het opeens over slingers, zat er glitter op de schroevendraaier van professor Eddy, en "
         "had Jennifer die nacht de leenauto!"),
    ],
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("de zelfgemaakte pudding van Shukri", "zelfgemaakte pudding"),
        ("Dat Shukri weer lacht, dat Heike weer skatet", "Dat Heike weer skatet"),
        ("bij Hezel, bij Heike en bij Shukri", "bij Hezel en bij Heike"),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [
        ("Moet DJ Kata nou altijd die mixes van haar over de intercom laten horen?",
         "Moet die harde muziek nou altijd over de intercom klinken?"),
        ("en hoe DJ Kata hem leert dj-en.", "en over zijn elpees."),
    ],
    "Episode_4_parkietenplaag_all_dialogs.json": THREE_TEXT_SUBS["Episode_4_parkietenplaag_all_dialogs.json"],
}
FOUR_EXTRA_CLUES = {
    "Episode_1_all_dialogs.json": {
    },
    "Episode_2_gigagiebels_all_dialogs.json": {
        "Ep2_Scene_5_Heike": THREE_EXTRA_CLUES["Episode_2_gigagiebels_all_dialogs.json"]["Ep2_Scene_5_Heike"][:1],
    },
    "Episode_4_parkietenplaag_all_dialogs.json": {
        "Ep4_Scene_5_Choukri": THREE_EXTRA_CLUES["Episode_4_parkietenplaag_all_dialogs.json"]["Ep4_Scene_5_Choukri"][:1],
        "Ep4_Scene_7_Hazel": THREE_EXTRA_CLUES["Episode_4_parkietenplaag_all_dialogs.json"]["Ep4_Scene_7_Hazel"][1:],
        "Ep4_Scene_9_Eddy": THREE_EXTRA_CLUES["Episode_4_parkietenplaag_all_dialogs.json"]["Ep4_Scene_9_Eddy"],
    },
}
_ROLES_1 = ROLE_INTROS["Episode_1_all_dialogs.json"]
ROLE_INTROS_4 = {
    "Episode_1_all_dialogs.json": (_ROLES_1[0], _ROLES_1[1], [
        say("robin", "Echte detectives werken samen, en iedereen krijgt vandaag een eigen rol!"),
        say("robin", "Eén van jullie wordt notulist. Een notulist is iemand die tijdens een gesprek goed luistert en "
                     "alles opschrijft wat belangrijk is, zodat we niets vergeten."),
        say("robin", NOTEKEEPER_INTRO),
        say("robin", "En dan onze vier interviewers: %user_eddy%, %user_yoyo%, %user_jennifer% en %user_kata%!"),
        say("robin", "%user_eddy%, jij mag straks professor Eddy interviewen. Hij is een uitvinder die dol is op "
                     "proefjes en knutselen. Ik weet zeker dat jij slimme vragen voor hem bedenkt!"),
        *_ROLES_1[2][4:],
    ]),
}
# One note-keeper instead of two: the note-keeper lines in the singular.
SINGULAR_SUBS = [
    (NOTEKEEPER_INTRO, "%user_notulist_1%, jij bent vandaag onze notulist! Jij krijgt de werkbladen. Daarin schrijf jij "
                       "tijdens de gesprekken de clues op, en na elk gesprek vertel jij mij wat de allerbelangrijkste clue was."),
    (NOTEKEEPER_TURN, "Notulist %user_notulist_1%, nu is het jouw beurt!"),
    ("%user_notulist_1% en %user_notulist_2%, jullie schrijven het meteen op in het werkblad.",
     "%user_notulist_1%, jij schrijft het meteen op in het werkblad."),
    ("%user_notulist_1% en %user_notulist_2%, ik geef jullie nu een halve minuut",
     "%user_notulist_1%, ik geef je nu een halve minuut"),
    ("schrijven de notulisten ook op hoe jullie je voelden", "schrijft de notulist ook op hoe jullie je voelden"),
    ("schrijven de notulisten in het werkblad de clues op", "schrijft de notulist in het werkblad de clues op"),
    ("%user_notulist_1% en %user_notulist_2%", "%user_notulist_1%"),
]
# No get-to-know chat: the chat question at the end of each intro, and the reaction to the chat at the
# start of the next scene, go. (scene, text, replacement); an empty line is dropped, a question with its
# answer branch. "Wauw, wat is het interessant om met jou te praten, ...!" is removed everywhere.
CHITCHAT_CUTS = {
    "Episode_1_all_dialogs.json": [
        ("Ep1_Scene_4_Eddy", "%user_eddy%, hou jij ook van knutselen?", ""),
        ("Ep1_Scene_4_Eddy_After_Chitchat", "Wat gaaf dat jullie zo van knutselen houden!", ""),
        ("Ep1_Scene_5_Yoyo", "Zeg %user_yoyo%, heb jij of iemand die je kent wel eens iets helemaal vies gemaakt?", ""),
        ("Ep1_Scene_5_Yoyo_After_Chitchat", "Hè bah wat zijn jullie toch viezeriken!", ""),
        ("Ep1_Scene_5_Yoyo_After_Chitchat", "Ik vind ze echt heel grappig, sorry, robot", ""),
        ("Ep1_Scene_6_Jennifer", "Zeg %user_jennifer%, heb jij wel eens een heel leuk feestje gehad?", ""),
        ("Ep1_Scene_6_Jennifer_After_Chitchat", "Wauw wat een leuke dingen hebben jullie allemaal meegemaakt!", ""),
        ("Ep1_Scene_7_Dj_Kata", "Maar zeg, %user_kata%, jij daar bij de intercom...", ""),
        ("Ep1_Scene_7_Dj_Kata", "Wat voor muziek luister jij graag?", ""),
        ("Ep1_Scene_7_Dj_Kata_After_Chitchat", "Wauw, wat een muzikale detectives zijn jullie!", ""),
        ("Ep1_Scene_7_Dj_Kata_After_Chitchat", "Echt fire. Misschien moeten jullie een keer een beat komen maken in mijn disco.", ""),
    ],
    "Episode_2_gigagiebels_all_dialogs.json": [
        ("Ep2_Scene_5_Heike", "Van welke hobby worden jullie heel blij?", ""),
        ("Ep2_Scene_7_Eddy", "Wat vinden jullie zelf nou echt fascinerend?", ""),
        ("Ep2_Scene_7b_Jennifer", "Zeg, zijn jullie weleens heel laat opgebleven? Wat deden jullie toen?", ""),
        ("Ep2_Scene_9_Toon_Rami", "Maar zeg, hebben jullie eigenlijk weleens gekampeerd?", ""),
    ],
    "Episode_3_kapotte_intercom_all_dialogs.json": [
        ("Ep3_Scene_5_Trudy", "Zeg kinders, wat doen jullie eigenlijk als jullie niet kunnen slapen?", ""),
        ("Ep3_Scene_6_Heike", "Wat is eigenlijk het allersnelste dat jullie ooit zijn gegaan?", ""),
        ("Ep3_Scene_7_Choukri", "Zeg, hebben jullie weleens een foto gemaakt waar jullie heel trots op zijn?", ""),
        ("Ep3_Scene_7_Choukri_After_Chitchat", "Goed, sorry, nu ben ik enorm aan het ratelen, haha.", ""),
        ("Ep3_Scene_8_Stoep_Tegel", "Als jullie zelf een nieuwsbericht mochten maken, waar zou het dan over gaan?", ""),
    ],
    "Episode_4_parkietenplaag_all_dialogs.json": [
        ("Ep4_Scene_5_Choukri", "Over heerlijk gesproken: ik wilde net een taart gaan bakken. Wat is jullie favoriete taart?", ""),
        ("Ep4_Scene_5_Choukri_After_Chitchat", "Mmm, en ik houd ook heel veel van quiche. Maar goed, genoeg over mij.", ""),
        ("Ep4_Scene_6_Heike", "Wie zorgt er bij jullie thuis eigenlijk dat alles op rolletjes loopt?", ""),
        ("Ep4_Scene_7_Hazel", "Zeg, wanneer ging er bij jullie voor het laatst iets kapot, en hoe hebben jullie het weer gemaakt?", ""),
        ("Ep4_Scene_9_Eddy", "Vroeger mocht ik als kind altijd stiekem een kopje koffie drinken met mijn oma.", ""),
        ("Ep4_Scene_9_Eddy", "Daar deden we dan enorm veel melk en suiker in, anders lustte ik het niet!", ""),
        ("Ep4_Scene_9_Eddy", "Is er iets dat jullie bij jullie opa of oma mogen doen, wat thuis echt niet mag?", ""),
    ],
}
CHITCHAT_REACTION = re.compile(r"Wauw(?: schat)?, wat is het interessant om met jou te praten, %user_\w+%!\s*")


def remove_chitchat(by_id, filename):
    """No get-to-know chat: returns the chat scenes to remove, and takes the chat question and the
    reaction to it out of the scenes around it."""
    apply_three_edits(by_id, filename, {filename: [("sub", sid, old, new)
                                                   for sid, old, new in CHITCHAT_CUTS.get(filename, [])
                                                   if sid in by_id]})
    for sid, scene in by_id.items():
        if sid.endswith("_After_Chitchat"):
            for m in scene.get("moves", []):
                if isinstance(m.get("text"), str):
                    m["text"] = CHITCHAT_REACTION.sub("", m["text"]).strip()
            scene["moves"] = [m for m in scene["moves"] if not (m.get("type") == "say" and not m.get("text"))]
    return {sid for sid in by_id if sid.endswith("_RAG_Chitchat")}


def one_notekeeper(scene):
    """One note-keeper: the note-keeper lines in the singular (SINGULAR_SUBS)."""
    def fix(node):
        if isinstance(node, list):
            for item in node:
                fix(item)
        elif isinstance(node, dict):
            for key in ("text", "prompt"):
                if isinstance(node.get(key), str):
                    for old, new in SINGULAR_SUBS:
                        node[key] = node[key].replace(old, new)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    fix(value)

    fix(scene.get("moves", []))


# Every version with note-keepers and left-out characters.
VARIANTS = {
    "_3": dict(left_out=THREE_INTERVIEWS, notekeepers=NOTEKEEPERS, edits=THREE_EDITS, extra_clues=THREE_EXTRA_CLUES,
               not_in_story=NOT_IN_STORY, text_subs=THREE_TEXT_SUBS, role_intros=ROLE_INTROS, chitchat=True,
               knowledge="_3"),
    "_4": dict(left_out=FOUR_INTERVIEWS, notekeepers=["user_notulist_1"], edits=FOUR_EDITS,
               extra_clues=FOUR_EXTRA_CLUES, not_in_story=NOT_IN_STORY_4, text_subs=FOUR_TEXT_SUBS,
               role_intros=ROLE_INTROS_4, chitchat=False, knowledge="_4",
               # a bit less time per interview and per break, to stay within 50 minutes
               interview_seconds=135, break_seconds=90),
}


def shorten(filename, scripted, suffix="_kort", notekeepers=False, drop_characters=False):
    """suffix "_kort": the short version; a suffix in VARIANTS ("_3", "_4"): that version, with
    note-keepers and the left-out characters gone."""
    variant = VARIANTS.get(suffix)
    if variant:
        notekeepers = drop_characters = True
    data = json.loads((JSON_DIR / filename).read_text(encoding="utf-8"))
    by_id = {d["id"]: d for d in data}
    for sid, rules in TRIMS.get(filename, {}).items():
        used = set()
        if sid not in by_id:
            print(f"  [trim] scene {sid} not found; its rules are skipped")
            continue
        by_id[sid]["moves"] = apply_trims(by_id[sid]["moves"], rules, used)
        for start, _ in rules:
            if start not in used:
                print(f"  [trim] {sid}: no line starts with {start!r} (rule skipped)")
    remove = set()
    dropped_order = [cfg[1] for cfg in scripted.values()]
    dropped_users = set(dropped_order)
    # In the 3-interview version the note-keepers take the place of the children who no longer interview.
    replace = dict(zip(dropped_order, variant["notekeepers"])) if variant else {}

    robin_voice = next((d["characters"]["robin"] for d in data if "robin" in d.get("characters", {})), None)
    for prefix, (name, user, chitchat_starts, clue_lines) in scripted.items():
        remove |= {prefix + s for s in SUFFIXES_TO_DROP if prefix + s in by_id}
        intro = by_id[prefix]
        closing = next((prefix + s for s in CLOSING_SUFFIXES if prefix + s in by_id), None)
        if drop_characters:
            # Leave the character out completely; Robin's bridge (if any) takes the place of the intro.
            if prefix in BRIDGES:
                intro["moves"] = [dict(m) for m in BRIDGES[prefix]]
                intro.setdefault("characters", {}).setdefault("robin", robin_voice)
            else:
                remove.add(prefix)
            if closing:
                rest = strip_closing(by_id[closing]["moves"]) if prefix in KEEP_CLOSING else []
                if rest:
                    by_id[closing]["moves"] = rest
                else:
                    remove.add(closing)
            continue
        moves = intro["moves"]
        # drop the chitchat question at the end of the intro (a say, or a question with its answer branch)
        found = False
        while moves:
            last = moves[-1]
            if last.get("type") == "animation":
                moves.pop()
            elif any(text(last).startswith(s) for s in chitchat_starts):
                moves.pop()
                found = True
            elif (last.get("type") == "branch" and len(moves) > 1
                  and any(text(moves[-2]).startswith(s) for s in chitchat_starts)):
                del moves[-2:]
                found = True
            else:
                break
        if not found:
            print(f"  [scripted] {prefix}: chitchat question not found at the end of the intro; check SCRIPTED")
        moves += [dict(m) for m in clue_lines] + write_break(name)
        for c in {m["character"] for m in clue_lines}:
            intro["characters"].setdefault(c, next(
                (d["characters"][c] for d in data if c in d.get("characters", {})), None))
        if closing:
            rest = strip_closing(by_id[closing]["moves"])
            if rest:
                by_id[closing]["moves"] = rest
            else:
                remove.add(closing)

    apply_three_edits(by_id, filename, variant["edits"] if variant else KORT_EDITS)
    if variant and not variant["chitchat"]:
        remove |= remove_chitchat(by_id, filename)

    for d in data:
        if d["id"] in remove:
            continue
        moves = d.get("moves", [])
        remove_pre_interview_pause(moves)
        if d["id"].endswith(tuple(CLOSING_SUFFIXES)):
            combine_discussion_and_writing(moves, notekeepers, (variant or {}).get("break_seconds"))
            if notekeepers:
                notekeepers_share_clue(moves)
        d["moves"] = merge_lines(drop_user_turns(moves, dropped_users, replace))
        if d["id"].endswith("_RAG_Chitchat"):
            d["duration"] = min(d.get("duration") or CHITCHAT_SECONDS, CHITCHAT_SECONDS)
        elif d["id"].endswith("_RAG_Interview"):
            limit = (variant or {}).get("interview_seconds", INTERVIEW_SECONDS)
            d["duration"] = min(d.get("duration") or limit, limit)
        elif d["id"] in EXTRA_LLM_IDS:
            d["duration"] = min(d.get("duration") or EXTRA_LLM_SECONDS, EXTRA_LLM_SECONDS)
        if "prompt" in d:
            d["prompt"] = drop_users_from_text(d["prompt"], dropped_users, replace)

    short = [d for d in data if d["id"] not in remove]
    if variant:
        introduce_notekeepers(short, filename, variant["role_intros"])
    robin_reacts_to_clue(short)
    if variant:
        add_extra_clues(short, filename, variant["extra_clues"])
        keep_to_story(short, filename, variant)
    for d in short:
        if "moves" in d:
            if variant:
                worksheets_to_notekeepers(d["moves"])
                if len(variant["notekeepers"]) == 1:
                    one_notekeeper(d)
            d["moves"] = split_long_lines(d["moves"])
    out = JSON_DIR / filename.replace("_all_dialogs.json", f"_all_dialogs{suffix}.json")
    out.write_text(json.dumps(short, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    interviews = sum(d["id"].endswith("_RAG_Interview") for d in short)
    names = ", ".join(cfg[0] for cfg in scripted.values()) or "none"
    print(f"{out.name}: {len(data)} -> {len(short)} scenes, {interviews} interviews; "
          f"{'left out' if drop_characters else 'scripted instead'}: {names}")


if __name__ == "__main__":
    for filename, prefixes in SCRIPT_INSTEAD_OF_INTERVIEW.items():
        shorten(filename, {prefix: SCRIPTED[filename][prefix] for prefix in prefixes})
    for suffix, variant in VARIANTS.items():
        for filename, prefixes in variant["left_out"].items():
            shorten(filename, {prefix: SCRIPTED[filename][prefix] for prefix in prefixes}, suffix=suffix)
