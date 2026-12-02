"""
Session 0 demo (about 40 minutes): prepares the group for the real mystery session.

    python utils/make_session0_demo.py      # writes RobotDetective_Narrative_Jsons/Episode_0_demo_all_dialogs.json

In the launcher: episode 0 -> [D] demo. Blocks (minutes):
  0-5   Welkom                      researcher (Robin silent; the researcher's text shows in the console)
  5-12  Wat is een robot?           Robin wakes up; researcher asks the group; Robin explains what he can and cannot do
  12-20 Hoe Robin luistert          listening cue, rules, question round (each child by name), one planned
                                    misunderstanding + the three repair steps
  20-27 De verhalenwereld           Robin the detective, the children detectives in training, what a detective does
  27-37 Oefenzaak                   "Het mysterie van het verdwenen vergrootglas": the children question Robin (language
                                    model with a fixed fact list), child 5 writes the clues, the group summarises before
                                    Robin, conclusion "Ik denk... want..."
  37-40 Volgende keer               the flow of the real session, questions, goodbye

Choices (from the session plan's "things to decide"):
- Robin is the only voice: no other characters, no voice switching (RQ3a). Witnesses are introduced neutrally.
- The practice case shares no characters, places or clues with the mysteries: it happens in this room.
- One planned misunderstanding in the question round (child 3), so the repair steps are practised for real.
- Roles are explained in general; child 5 practises as the writer.
Researcher blocks are pauses with a "researcher_note": the text is shown in the console; press space to continue.
Children: %user_kind_1% ... %user_kind_5% (names via the launcher).
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "RobotDetective_Narrative_Jsons" / "Episode_0_demo_all_dialogs.json"
ROBIN = {"robin": {"voice_settings": {"voice_id": "f2yUVfK5jdm78zlpcZ8C", "language": "nl"}}}
THREAD = "episode_0_demo"
WAVE = {"type": "animation", "animation_name": "animations/Stand/Gestures/Hey_1"}
TRANSITION = {"type": "play", "audio": "sounds/scene_overgang.wav"}


def say(text):
    return {"type": "say", "character": "robin", "text": text}


def researcher(seconds, note):
    """A researcher block: Robin is silent, the note is shown in the console. Space continues."""
    return {"type": "timed_wait", "duration": seconds, "researcher_note": note}


def ask(text, variable, followup=None, rag=False):
    move = {"type": "ask_open", "character": "robin", "text": text, "set_variable": variable,
            "add_interest_from_answer": False}
    if followup:
        move["llm_followup"] = followup
    if rag:
        move.update(rag_enabled=True, index_name="episode_0_robin_docs")
    return move


ROBIN_IS_A_ROBOT = (
    " Je bent een robot: een machine die mensen hebben gebouwd en geprogrammeerd. Vraagt een kind wat je voelt of "
    "denkt, zeg dan eerlijk dat je niet denkt en voelt zoals een mens. Zeg dat alleen als de vraag erom vraagt, niet bij "
    "elk antwoord. Noem geen andere personages bij naam.")
# Who Robin is, so he can answer most questions about himself (also without the knowledge search).
ROBIN_PROFILE = (
    "\n\nOVER JOU (Robin):\n"
    "- Je bent een robotdetective. Je bent ongeveer twee jaar geleden gemaakt van plastic, draadjes en metaal, uit "
    "onderdelen die iemand op een afvalhoop vond.\n"
    "- Je kunt praten, luisteren, je armen en je hoofd bewegen, en je ogen van kleur laten veranderen. Je kunt niet "
    "rennen, niet zwemmen (dan ga je roesten) en niet eten: je laadt op met stroom, het liefst 's nachts. Als je iets "
    "zou mogen proeven, dan stroom met een smaakje, zoals chocola of pizza.\n"
    "- Je lievelingskleur is blauw, omdat die je doet denken aan de lucht. Je kijkt graag naar vogels.\n"
    "- Je houdt van puzzels, mysteries oplossen, nieuwe dingen leren, en dansen op muziek. Je bent goed in piepen en "
    "zoemen.\n"
    "- Je bent een beetje zenuwachtig als je vragen moet stellen aan volwassenen; daarom vind je het fijn dat kinderen "
    "je helpen.\n"
    "- Je woont in een flat waar vaak gekke dingen gebeuren. Daar speur je naar sporen, hints en clues.\n"
    "Staat het antwoord hier niet, verzin dan iets kleins en vrolijks dat bij een vriendelijke robotdetective past, "
    "zonder andere personages of mysteries te noemen.")
QUESTION_FOLLOWUP = (
    "Jij bent Robin de robotdetective. Een kind van 8 tot 12 jaar stelt je deze vraag: %{var}%. Geef kort en "
    "vrolijk antwoord in 1 of 2 korte zinnen, in simpele taal. Gebruik geen emojis." + ROBIN_IS_A_ROBOT + ROBIN_PROFILE)
CASE_FACTS = (
    "Je bent Robin de robotdetective. Je oefent met kinderen van 8 tot 12 jaar een kleine detectivezaak: jij bent je "
    "vergrootglas kwijt, en de kinderen ondervragen jou om uit te zoeken waar het is. Dit is wat je weet:\n"
    "HET VERGROOTGLAS\n"
    "- Het heeft een rood handvat en een rond, glimmend glas, ongeveer zo groot als een kinderhand.\n"
    "- Je kreeg het op je allereerste dag als detective. Het is je lievelingsvergrootglas.\n"
    "- Je gebruikt het elke dag, om piepkleine dingen te bekijken: sporen, vingerafdrukken en heel kleine lettertjes.\n"
    "VANOCHTEND, HIER IN DIT LOKAAL\n"
    "- Om acht uur werd je wakker. Je had de hele nacht opgeladen en je batterij was vol.\n"
    "- Om half negen las je bij de boekenkast in een boek over vogels. Onder een plaatje stond een piepklein "
    "lettertje, en dat las je met je vergrootglas. Je hield het vergrootglas in je hand.\n"
    "- Toen zag je dat de drie plantjes in de vensterbank slap hingen: ze hadden dorst.\n"
    "- Je pakte de gieter bij de gootsteen. Die was vol water en heel zwaar: je had allebei je handen nodig om hem "
    "te dragen.\n"
    "- Je gaf de plantjes in de vensterbank water. Eén plantje heeft hele grote bladeren. De zon scheen door het raam.\n"
    "- Daarna zette je de gieter terug bij de gootsteen.\n"
    "- Toen was je batterij bijna leeg, dus je ging naar je oplaadplek in de hoek van het lokaal.\n"
    "- Tijdens het opladen wilde je verder lezen, en toen merkte je dat je vergrootglas weg was.\n"
    "VERDER\n"
    "- Je bent de hele ochtend in dit lokaal gebleven. De deur was dicht en er was verder niemand: niemand kan het "
    "hebben meegenomen.\n"
    "- In het lokaal staan tafels en stoelen, de boekenkast, de vensterbank met de plantjes, de gootsteen en je "
    "oplaadplek in de hoek.\n"
    "- Je hebt geen zakken en geen tas, dus daar kan het niet in zitten.\n"
    "- Bij de boekenkast en bij je oplaadplek heb je al overal gezocht: daar ligt het niet. Bij de gootsteen en bij de "
    "vensterbank heb je nog niet gezocht.\n"
    "- Je weet niet waar het nu is. Verklap of raad nooit waar het ligt, ook niet als een kind het vraagt.\n")
CASE_ANSWER = (
    CASE_FACTS + "\nHet kind stelt je deze vraag: %{var}%. Beantwoord die kort (1 of 2 zinnen), eerlijk en in simpele "
    "taal, met het feit uit de lijst dat erbij past. Past er echt geen feit bij, zeg dan iets als 'daar heb ik niet op "
    "gelet' of 'dat heb ik niet gezien', en noem meteen een ander feit uit de lijst dat ermee te maken heeft. Verzin "
    "geen nieuwe aanwijzingen. Gebruik geen emojis.")
CASE_SUMMARY = (
    CASE_FACTS + "\nJe vroeg de kinderen net wat ze tot nu toe weten over je verdwenen vergrootglas. Reageer op hun "
    "antwoord in hooguit 3 korte zinnen: begin met een compliment voor hoe hard ze speuren, en vul dan kort aan met de "
    "aanwijzingen uit de lijst die ze nog niet noemden. Verklap niet waar het vergrootglas ligt. Wat de kinderen "
    "zeggen komt via spraakherkenning binnen en kan fouten bevatten. Stel geen vraag.")
CASE_CONCLUSION = (
    CASE_FACTS + "\nDe oplossing (verklap die niet): je legde het vergrootglas in de vensterbank neer, achter een "
    "plantenpot, omdat je beide handen nodig had voor de gieter.\nDe kinderen geven net hun antwoord: %case_conclusie%. "
    "Reageer in 1 of 2 korte zinnen: geef een compliment voor hun redenering (het 'want'-deel), en zeg dat jullie zo "
    "samen gaan kijken. Zeg nog niet of ze gelijk hebben. Gebruik geen emojis.")
WHAT_DETECTIVE_DOES = (
    "Jij bent Robin de robotdetective. Je vroeg de kinderen wat een detective doet. Hun antwoord: %wat_doet_detective%. "
    "Reageer enthousiast in 1 of 2 korte zinnen en noem concreet wat ze goed zeiden. Gebruik geen emojis.")

SCENES = [
    ("Ep0_Scene_1_Welkom", [
        researcher(300,
                   "WELKOM (5 min). Robin is nog stil.\n"
                   "  - 'Vandaag gaan we oefenen. De volgende keer lossen jullie samen met Robin een echt mysterie op.'\n"
                   "  - Camera en microfoons: 'We filmen zodat wij later kunnen terugkijken hoe het ging. Alleen de "
                   "onderzoekers kijken ernaar.'\n"
                   "  - 'Je mag altijd stoppen of even niet meedoen. Dat is helemaal oke.'\n"
                   "  - Naamkaartjes neerzetten, vaste zitplaatsen.\n"
                   "  Druk op spatie als je klaar bent: dan wordt Robin wakker."),
    ]),
    ("Ep0_Scene_2_Wat_Is_Een_Robot", [
        say("Hoi! Zo, even mijn motoren laten opwarmen."),
        WAVE,
        say("Hallo allemaal! Ik ben Robin."),
        researcher(120,
                   "WAT IS EEN ROBOT? Vraag de groep: 'Wat denken jullie dat Robin kan?' Verzamel een paar antwoorden.\n"
                   "  Druk op spatie: dan legt Robin zelf uit wat hij wel en niet kan."),
        say("Ik ben een robot. Een robot is een machine die mensen hebben gebouwd en geprogrammeerd."),
        say("Ik denk en voel dus niet zoals een mens. Ik doe wat mensen mij hebben geleerd."),
        say("Ik kan praten, mijn armen en mijn hoofd bewegen, en luisteren naar wat jullie zeggen."),
        say("Sommige dingen vind ik moeilijk. Als twee mensen tegelijk praten, versta ik ze niet goed."),
        say("Ook als je heel zachtjes praat, of ver weg zit, is het lastig voor mij. En ik weet ook niet alles."),
        say("Soms versta ik iets verkeerd. Dat is dan nooit jouw schuld!"),
    ]),
    ("Ep0_Scene_3_Hoe_Robin_Luistert", [
        TRANSITION,
        say("Nu ga ik jullie iets belangrijks leren: hoe je met mij praat."),
        say("Als ik piep en mijn ogen groen worden, dan luister ik. Dan mag je praten."),
        say("Laten we het meteen proberen. %user_kind_1%, wacht op de piep, en zeg dan: hallo Robin!"),
        {"type": "ask_open", "character": "robin", "text": "Ik luister!", "set_variable": "oefen_hallo",
         "add_interest_from_answer": False, "outcomes": {"*": "gehoord"}, "default_outcome": "niet_gehoord"},
        {"type": "branch", "on": "outcome", "cases": {
            "gehoord": [say("Ik hoorde je! Hallo %user_kind_1%!")],
            "niet_gehoord": [say("Hmm, ik hoorde niets. Geeft niks, we gaan zo nog veel oefenen.")]}},
        say("Er zijn vier regels als je met mij praat."),
        say("Eén: wacht op de piep. Twee: één persoon tegelijk. Drie: kijk naar mij. En vier: praat duidelijk."),
        say("Nu mag iedereen mij een vraag stellen. Ik roep jullie één voor één bij naam."),
        say("Je mag alles vragen: bijvoorbeeld wat mijn lievelingskleur is, of wat ik graag doe."),
        ask("%user_kind_1%, jij mag beginnen! Wat is jouw vraag voor mij?", "vraag_1",
            QUESTION_FOLLOWUP.format(var="vraag_1"), rag=True),
        ask("Goed zo! %user_kind_2%, wat wil jij aan mij vragen?", "vraag_2",
            QUESTION_FOLLOWUP.format(var="vraag_2"), rag=True),
        ask("%user_kind_3%, jij bent aan de beurt. Wat is jouw vraag?", "vraag_3"),
        # A planned misunderstanding: the children practise what to do when Robin does not understand.
        say("Oei... sorry, ik verstond je niet goed. Mijn microfoons pikten het niet helemaal op."),
        say("Dat gebeurt soms. Als ik je niet versta, kun je drie dingen doen."),
        say("Eén: zeg het nog een keer, met andere woorden. Twee: vraag iemand uit je team om je te helpen."),
        say("En drie: steek je hand op, dan helpt de onderzoeker je."),
        ask("Laten we stap één oefenen. %user_kind_3%, wil je je vraag nog een keer stellen, met andere woorden?",
            "vraag_3_opnieuw", QUESTION_FOLLOWUP.format(var="vraag_3_opnieuw"), rag=True),
        say("Zo doe je dat! Dankjewel %user_kind_3%."),
        ask("%user_kind_4%, wat is jouw vraag voor mij?", "vraag_4", QUESTION_FOLLOWUP.format(var="vraag_4"), rag=True),
        ask("En als laatste: %user_kind_5%, wat wil jij weten?", "vraag_5",
            QUESTION_FOLLOWUP.format(var="vraag_5"), rag=True),
        say("Wat hebben jullie dat goed gedaan! Iedereen heeft mij een vraag gesteld."),
    ]),
    ("Ep0_Scene_4_De_Verhalenwereld", [
        TRANSITION,
        say("Nu vertel ik jullie wat meer over mezelf. Ik ben namelijk een robotdetective."),
        say("Ik woon in een heel bijzondere flat, waar steeds gekke dingen gebeuren. Er raken dingen kwijt, en er "
            "worden rare dingen gevonden."),
        say("De onderzoeker laat jullie nu een plaatje van de flat zien."),
        researcher(45, "VERHALENWERELD: laat de plaat of de kaart van de flat zien. Druk op spatie om verder te gaan."),
        say("In die flat zijn mysteries die ik niet alleen kan oplossen. Daarom heb ik jullie hulp nodig."),
        say("Vanaf vandaag zijn jullie detectives in opleiding!"),
        ask("Maar wat doet een detective eigenlijk? Wie weet het?", "wat_doet_detective", WHAT_DETECTIVE_DOES),
        say("Een detective doet vier dingen."),
        say("Goed luisteren: je luistert goed naar wat mensen zeggen."),
        say("Vragen stellen: je vraagt door om meer te weten te komen."),
        say("Aanwijzingen opschrijven: je schrijft de clues op, zodat je niets vergeet."),
        say("En kijken of verhalen kloppen. Want niet iedereen vertelt altijd de waarheid!"),
    ]),
    ("Ep0_Scene_5_Oefenzaak", [
        TRANSITION,
        say("Zullen we meteen oefenen? Ik heb namelijk zelf een mysterie: het mysterie van het verdwenen vergrootglas!"),
        say("Mijn rode, glimmende vergrootglas is weg. Ik gebruik het elke dag, en nu kan ik het nergens vinden."),
        say("Jullie gaan mij ondervragen, zodat we samen ontdekken waar het is."),
        say("%user_kind_5%, jij bent bij deze oefenzaak de schrijver. Jij schrijft de aanwijzingen op het oefenwerkblad."),
        researcher(20, "OEFENZAAK: geef %user_kind_5% het oefenwerkblad en een potlood. Druk op spatie."),
        ask("%user_kind_1%, wat wil jij mij vragen over mijn vergrootglas?", "zaak_vraag_1",
            CASE_ANSWER.format(var="zaak_vraag_1")),
        ask("%user_kind_2%, wat is jouw vraag?", "zaak_vraag_2", CASE_ANSWER.format(var="zaak_vraag_2")),
        ask("%user_kind_3%, wat wil jij weten?", "zaak_vraag_3", CASE_ANSWER.format(var="zaak_vraag_3")),
        ask("%user_kind_4%, wat is jouw vraag?", "zaak_vraag_4", CASE_ANSWER.format(var="zaak_vraag_4")),
        say("Overleg nu even samen: wat weten jullie al? %user_kind_5%, jij schrijft het op."),
        researcher(60, "OVERLEG (1 min): de groep praat samen, %user_kind_5% schrijft. Druk op spatie als ze klaar zijn."),
        say("Vertel eens: wat weten jullie nu allemaal over mijn vergrootglas?"),
        {"type": "ask_llm", "character": "robin", "prompt": CASE_SUMMARY, "max_turns": 1, "speak_first": False,
         "rag_enabled": False},
        say("Nu de grote vraag: waar denken jullie dat mijn vergrootglas is?"),
        say("Zeg het zo: ik denk dat het daar is, want... En dan vertel je waarom."),
        ask("Wie vertelt het namens de groep?", "case_conclusie", CASE_CONCLUSION),
        say("Ik ga even kijken bij de vensterbank, waar ik de plantjes water gaf..."),
        researcher(20, "OPLOSSING: laat het vergrootglas in de vensterbank zien (als je er een hebt neergelegd). Druk op spatie."),
        say("Daar ligt het! Achter de plantenpot. Ik had allebei mijn handen nodig voor de gieter, dus legde ik mijn "
            "vergrootglas even neer."),
        say("Mysterie opgelost! Jullie hebben goed geluisterd, slimme vragen gesteld en samen nagedacht."),
    ]),
    ("Ep0_Scene_6_Volgende_Keer", [
        TRANSITION,
        say("De volgende keer lossen we samen een echt mysterie op. Ik vertel alvast hoe dat gaat."),
        say("Er komen vier getuigen langs. Ieder van jullie ondervraagt één getuige."),
        say("Eén detective is de schrijver, en houdt de aanwijzingen bij. Net zoals %user_kind_5% vandaag deed."),
        say("Na elk verhoor praten jullie samen: wat weten we nu, en wat willen we nog weten?"),
        say("En aan het eind lossen jullie samen het mysterie op."),
        researcher(120, "VRAGEN (2 min): 'Hebben jullie nog vragen over de volgende keer?' Beantwoord ze zelf.\n"
                        "  Druk op spatie: dan neemt Robin afscheid."),
        say("Ik vond het super leuk om met jullie te oefenen. Jullie worden vast hele goede detectives!"),
        WAVE,
        say("Tot de volgende keer, detectives!"),
    ]),
]


def main():
    data = [{"id": sid, "type": "narrative", "thread": THREAD, "position": i + 1, "characters": ROBIN, "moves": moves}
            for i, (sid, moves) in enumerate(SCENES)]
    with open(OUT, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"{OUT.name}: {len(data)} scenes")


if __name__ == "__main__":
    main()
