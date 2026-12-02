"""
The clues of episode 1 (De verdwenen achtbaan), per character, in one place.

    python utils/episode1_clues.py          # writes them into the episode and the knowledge files
    python utils/make_short_episodes.py     # then: the short / 3- / 4-interview versions
    python utils/make_three_version_knowledge.py
    python RAG_Vectors/RAG_Ingestion_Episode_1.py

Every character has three clues on their own theme (how / where / why-who), so the children do not
hear the same thing five times, and one "smoesje" or slip: something that does not match what another
character says, for the children to catch by comparing stories.

The clues go:
- into the interview prompts (CLUES_START ... CLUES_END), so the character always knows them. Before,
  the clues were only in the knowledge files: when the knowledge search did not find them, the model
  made something up (often "een vreemd geluid in de nacht");
- into the "## Clues" section of the character's knowledge file (Detective_Data/Episode_1_Detective_data).

How the pieces fit (the solution, never told by the characters): a surprise for Toon and Rami's birthday,
Yoyo's idea. Jennifer flew the shared car to the balcony at night, Eddy unscrewed the coaster (magnet,
light metal), Trudy folded it into the boot, and it stands under a glitter sheet in Kata's basement disco,
where Kata tests her "shakey-finito-finale" beat (hence the shaking flat).
"""
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EPISODE = REPO / "RobotDetective_Narrative_Jsons" / "Episode_1_all_dialogs.json"
DATA = REPO / "Detective_Data" / "Episode_1_Detective_data"

# character -> (knowledge folder, display name, [clue 1, 2, 3], smoesje); written in the "je" form
CLUES = {
    "trudy": ("Ep1_Trudy", "Trudy", [
        "In de nacht dat de achtbaan verdween zag je de leenauto langs je raam vliegen, met iets groots en glimmends "
        "in de achterbak. De volgende ochtend stond hij gewoon weer in de garage.",
        "Vanavond zijn Toon en Rami jarig. Je oefent al de hele week 'Lang zullen ze leven', maar dan als opera.",
        "Je hoort de achtbaan niet meer rijden op het balkon. Wel dreunt er de laatste dagen steeds harde muziek met "
        "een dikke bas omhoog uit de kelder.",
    ], "Vraagt een kind wat je die nacht deed, dan zeg je eerst dat je als een blok hebt geslapen. Zegt een kind dat "
       "dat niet klopt (je zag toch de leenauto vliegen?), of vraagt het door, geef dan toe dat je nog laat wakker was "
       "om origami te vouwen: 'Een heel groot ding... eh, een kraanvogel!'"),
    "eddy": ("Ep1_Eddy", "professor Eddy", [
        "De achtbaan is van een bijzonder metaal: stevig, maar veel lichter dan je denkt. Jullie hebben alle onderdelen "
        "destijds met een grote magneet op het balkon getakeld.",
        "Je aardbevingsmeter meet sinds die nacht trillingen, vooral 's avonds. Volgens je meter komen ze van beneden, "
        "uit de kelder.",
        "Vanochtend vond je je grote schroevendraaier terug, helemaal onder de glitter. Je snapt niet hoe dat komt: "
        "glitter gebruik je nooit.",
    ], "Je zegt dat je de achtbaan sinds de bouw niet meer hebt aangeraakt. Zegt een kind dat de glitter op je "
       "schroevendraaier daar niet bij past, of vraagt het door, dan stamel je: 'Glitter? Eh... dat komt vast van een "
       "experiment. Fascinerend, hè!'"),
    "yoyo": ("Ep1_Yoyo", "Yoyo", [
        "Veel bewoners hadden last van het lawaai van de achtbaan. Misschien is er wel iemand stiekem blij dat hij weg is.",
        "Je hebt ooit sinaasappelsap gemorst in de achtbaan, daarom mag je er niet meer in. Maar je zou Toon en Rami "
        "nooit iets aandoen: het zijn je beste vrienden.",
        "Gisteravond zag je Jennifer in de gang fluisteren met professor Eddy. Toen ze jou zagen, deden ze ineens heel "
        "gewoon.",
    ], "Vraagt een kind wat je vanavond gaat doen, dan zeg je eerst 'niks bijzonders', maar je verspreekt je: 'Ik moet "
       "nog slingers ophangen... eh, ik bedoel: de planten water geven.' Vraagt het kind door, dan zeg je alleen dat je "
       "van je privacy houdt."),
    "jennifer": ("Ep1_Jennifer", "Jennifer", [
        "Je hebt een hele grote magneet. Je houdt nu eenmaal van alles wat glimt.",
        "Toon en Rami zijn vanavond om middernacht jarig.",
        "Vanavond ga je naar het feest in de kelderdisco van DJ Kata. Beginnen de kinderen over de kelder, dan raad je "
        "ze aan om ook te komen.",
    ], "Vraagt een kind wat je die nacht deed, dan zeg je eerst dat je als een roosje hebt geslapen. Maar je bent een "
       "echt nachtmens: overdag slaap je en 's nachts ben je op pad. Zegt een kind dat dat niet klopt, of dat iemand de "
       "leenauto heeft zien vliegen, dan lach je geheimzinnig: 'Misschien heb ik een klein ritje gemaakt... onder de "
       "sterren, schat.'"),
    "kata": ("Ep1_Dj_Kata", "DJ Kata", [
        "Sinds die nacht staat er in je disco iets mega groots onder een glitterdoek: een cadeau voor het feest van "
        "Toon en Rami vanavond. Van wie het komt en wat het is, zeg je niet: dat is geheim.",
        "In de nacht dat de achtbaan verdween wilde je boodschappen doen met de leenauto, maar Jennifer had hem al "
        "geleend.",
        "Je test een nieuwe beat met zoveel bas dat de hele flat ervan trilt.",
    ], "Je zegt dat je nooit boven in de flat komt en de achtbaan nog nooit hebt gezien. Toch heet je nieuwe beat "
       "'de shakey-finito-finale-remix', naar de finale van de achtbaan: vraagt een kind naar je muziek of je beat, "
       "noem dan gewoon trots die naam en zeg er verder niets over. Pas als een kind vraagt hoe je die naam kent, zeg je "
       "snel: 'Eh... gewoon, van horen zeggen. Next question!'"),
}
CLUES_START, CLUES_END = "\n\nJOUW CLUES", "(einde clues)"


def prompt_block(clues, smoesje):
    return (CLUES_START + " (geef ze één voor één, alleen als de vraag in de buurt komt):\n"
            + "\n".join(f"- {c}" for c in clues)
            + f"\nSMOESJE: {smoesje}\nDe detectives moeten zelf ontdekken wat niet klopt. Zeg het smoesje eerst zonder "
              "het toe te geven, en geef het nooit in hetzelfde antwoord toe: pas in een later antwoord, als een kind "
              "doorvraagt of zegt dat het niet klopt. Verzin geen andere clues of geluiden. " + CLUES_END)


def knowledge_section(name, clues, smoesje):
    lines = [f"## Clues", "", f"{name} kan drie clues geven, en heeft één smoesje. (In de je-vorm: zo weet {name} het.)",
             "", "Als een kind 'ik weet het niet' zegt, kan " + name + " een hint geven met een van de clues.", ""]
    lines += [f"- **Clue {i}:** {c}" for i, c in enumerate(clues, 1)]
    lines += ["", f"## Smoesje", "", smoesje, ""]
    return "\n".join(lines)


def update_prompts():
    data = json.loads(EPISODE.read_text(encoding="utf-8-sig"))
    n = 0
    for d in data:
        if not d["id"].endswith(("_RAG_Interview", "_RAG_Interview_Laatste_Vraag")):
            continue
        entry = CLUES.get(d.get("character"))
        if not entry:
            continue
        _, _, clues, smoesje = entry
        prompt = re.sub(re.escape(CLUES_START) + r".*?" + re.escape(CLUES_END), "", d["prompt"], flags=re.S)
        prompt = prompt.replace("Je hebt drie clues.", "Je hebt drie clues en één smoesje (zie JOUW CLUES).")
        prompt = prompt.replace("één duidelijke, bruikbare clue uit je opgehaalde kennis",
                                "één duidelijke, bruikbare clue uit JOUW CLUES")
        d["prompt"] = prompt.rstrip() + prompt_block(clues, smoesje)
        n += 1
    with open(EPISODE, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"{EPISODE.name}: clues in {n} interview prompts")


def update_knowledge():
    for character, (folder, name, clues, smoesje) in CLUES.items():
        path = DATA / folder / "conversation_guidelines.txt"
        text = path.read_text(encoding="utf-8")
        # replace "## Clues" (and an old "## Smoesje") up to the next section that is not one of them
        new, count = re.subn(r"## Clues\n.*?(?=\n## (?!Smoesje)|\Z)", knowledge_section(name, clues, smoesje).rstrip() + "\n",
                             text, count=1, flags=re.S)
        if not count:
            print(f"  {folder}: no '## Clues' section found")
            continue
        path.write_text(new if new.endswith("\n") else new + "\n", encoding="utf-8")
        print(f"  {folder}: clues updated")


if __name__ == "__main__":
    update_prompts()
    update_knowledge()
