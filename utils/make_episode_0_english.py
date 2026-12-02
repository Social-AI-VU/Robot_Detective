"""
Make the English version of episode 0 from the Dutch one.

    python utils/make_episode_0_english.py

Writes RobotDetective_Narrative_Jsons/Episode_0_all_dialogs_en.json: the same scenes, moves and
branches as Episode_0_all_dialogs.json, with every line and prompt in English (TRANSLATIONS),
English voice settings, and Robin's English knowledge index (episode_0_robin_docs_en, made by
RAG_Vectors/RAG_Ingestion_Episode_0.py from Detective_Data/Episode_0_Detective_Data_EN).

Rerun it after changing the Dutch episode 0; a Dutch line without a translation stops the script,
so nothing is silently left in Dutch.
"""
import copy
import json
import sys
from pathlib import Path

JSON_DIR = Path(__file__).resolve().parent.parent / "RobotDetective_Narrative_Jsons"
SOURCE = JSON_DIR / "Episode_0_all_dialogs.json"
TARGET = JSON_DIR / "Episode_0_all_dialogs_en.json"
INDEX_NL, INDEX_EN = "episode_0_robin_docs", "episode_0_robin_docs_en"

FOLLOWUP_QUESTION = ("You are Robin the Robot Detective. A child aged 8 to 12 asks you this question: {var}. "
                     "Answer the child's question. Give short, funny feedback on the question and answer in 1 to 3 "
                     "short sentences, in English. Do not use emojis. Do not ask a follow-up question.")

TRANSLATIONS = {
    # Scene 1: intro
    "Hoi!": "Hi!",
    "Zo, even mijn motoren op laten warmen zeg.": "Phew, just letting my motors warm up.",
    "Oh, voordat ik het vergeet: als je een piepje hoort en mijn ogen groen worden, dan zijn jullie aan de beurt om te praten!":
        "Oh, before I forget: when you hear a beep and my eyes turn green, it is your turn to talk!",
    "Weten jullie waar ik nu weer wakker ben geworden?": "Do you know where I have woken up this time?",
    "Hè, daar heb ik nog nooit van gehoord! Spannend zeg.": "Huh, I have never heard of that place! How exciting.",
    "Ik voel me alsof ik vannacht in een koffer heb geslapen…": "I feel like I slept in a suitcase last night…",
    "En ik zie allemaal onbekende gezichten! Wie zijn jullie eigenlijk?": "And I see lots of new faces! Who are you all?",
    "Oke oke oke, aangenaam!": "Okay, okay, okay, nice to meet you!",
    "Ja ik schrik hier net zo erg van als jullie!": "Yes, I am just as surprised as you are!",
    "Mijn naam is Robin, ik ben een robot detective.": "My name is Robin, and I am a robot detective.",
    "Ik ben twee jaar geleden gered uit een berg met afval.": "Two years ago, I was rescued from a big pile of rubbish.",
    "Vaak zeggen mensen dat dat een beetje vies is, vinden jullie dat ook?":
        "People often say that is a bit gross. Do you think so too?",
    "Oei, nou ik ben inmiddels weer helemaal schoongemaakt! Ik hoop dat ik niet meer stink in ieder geval.":
        "Oops! Well, I have been cleaned up completely since then. I hope I do not smell anymore!",
    "Fijn! Gelukkig begrijpen kinderen mij wel vaker. Een beetje vies is oke toch!":
        "Great! Luckily, children usually understand me. A little bit gross is okay, right?",
    "Maar goed, mijn beste vriendin Stoep Tegel heeft mij gevonden.": "Anyway, my best friend Stoep Tegel found me.",
    "Ik lag in duizend verschillende stukjes als een soort gigantische puzzel.":
        "I was lying in a thousand different pieces, like a gigantic puzzle.",
    "Maar zij is zo slim hè, zij heeft mij zo weer in elkaar gezet!":
        "But she is so clever, she put me back together in no time!",
    "Zeg, zijn jullie misschien ook goed in puzzels oplossen?": "Say, are you good at solving puzzles too?",
    "Super!": "Super!",
    "Aha, maar misschien kunnen jullie mij toch helpen!": "Aha, but maybe you can still help me!",
    # Scene 2: the flat
    "Ik heb namelijk een paar grote mysteries om op te lossen.": "You see, I have a few big mysteries to solve.",
    "Ik woon in een erg bijzondere flat genaamd ‘De Smaragd’.": "I live in a very special block of flats called ‘The Emerald’.",
    "En het bijzondere aan deze flat is dat er heel veel gekke dingen gebeuren!":
        "And what is special about this building is that lots of strange things happen there!",
    "Er is altijd wat te doen in deze flat!": "There is always something going on in this building!",
    "Er raken altijd dingen kwijt, zoals Oma Hezel’s dikke kat.": "Things are always going missing, like Granny Hazel’s fat cat.",
    "En soms worden er gekke dingen gevonden, zoals glibberige paarse slippers!":
        "And sometimes strange things turn up, like slippery purple slippers!",
    "In de flat wonen allemaal bijzondere bewoners, en die ga ik straks voor jullie nadoen!":
        "Lots of special people live in the building, and soon I will act them out for you!",
    "Let goed op: als ik iemand anders nadoe, veranderen mijn ogen van kleur. Zijn mijn ogen blauw? Dan praat ik, Robin!":
        "Watch closely: when I act out someone else, my eyes change colour. Are my eyes blue? Then it is me, Robin, talking!",
    "Samen met Stoep Tegel ga ik vaak op onderzoek uit.": "Stoep Tegel and I often go investigating together.",
    "Ik zoek naar sporen, hints en clues!": "I look for traces, hints and clues!",
    "Hey, zouden jullie mij daar misschien bij kunnen helpen?": "Hey, would you like to help me with that?",
    "Super fijn! Ik ben daar heel blij mee.": "Brilliant! That makes me very happy.",
    "Oh wat jammer! Maar voor degenen die wel mee willen doen...": "Oh, what a shame! But for those of you who do want to join in...",
    # Scene 3: asking good questions
    "Dit is nog best belangrijk: dus houd je oren gespitst!": "This part is quite important, so keep your ears open!",
    "Weet er iemand van jullie hoe je een goede vraag moet stellen?": "Does anyone know how to ask a good question?",
    "Super, kan jij mij misschien vertellen hoe je een goede vraag stelt dan?": "Great, can you tell me how to ask a good question then?",
    "En ik heb ook nog een tip voor jullie!": "And I have a tip for you too!",
    "Geen probleem, ik zal een tip geven.": "No problem, I will give you a tip.",
    "Een goede vraag begint meestal met ": "A good question usually starts with ",
    "Wie": "Who",
    "Wat": "What",
    "Waar": "Where",
    "Waarom": "Why",
    "Hoe!": "How!",
    "Laten we het gelijk even proberen! %user_kata%, vertel eens: wat is jouw lievelingskleur?":
        "Let us try it right away! %user_kata%, tell me: what is your favourite colour?",
    "Dankjewel voor je antwoord!": "Thank you for your answer!",
    "Nu bent u aan de beurt, %user_teacher%! Heeft u een goede vraag voor mij over mijzelf, robots of wetenschap?":
        "Now it is your turn, %user_teacher%! Do you have a good question for me about myself, robots or science?",
    # Scene 4: practice round
    "Super! Laten we nu een oefenrondje met de klas doen.": "Super! Now let us do a practice round with the group.",
    "Iedereen mag een vraag stellen aan mij. Ik roep jullie één voor één bij naam!":
        "Everyone may ask me a question. I will call you one by one by your name!",
    "%user_trudy%, jij mag beginnen! Wat is jouw vraag voor mij?": "%user_trudy%, you may go first! What is your question for me?",
    "Super gedaan! Nu is %user_eddy% aan de beurt. Wat is jouw vraag voor mij?":
        "Well done! Now it is %user_eddy%'s turn. What is your question for me?",
    "Mooi zo! %user_yoyo%, wat is jouw vraag?": "Very good! %user_yoyo%, what is your question?",
    "Ik vind jullie nu al mega interessant! %user_jennifer%, wat wil jij aan mij vragen?":
        "I already find you all super interesting! %user_jennifer%, what would you like to ask me?",
    "Laatste ronde! %user_kata%, wat is jouw vraag voor mij?": "Last round! %user_kata%, what is your question for me?",
    "Super! Wat hebben jullie goed je best gedaan zeg.": "Super! You all did a great job.",
    "Ik denk dat wij een prima team zullen zijn en ik kijk er naar uit om met jullie op speurdersonderzoek te gaan!":
        "I think we will make a great team, and I am looking forward to going on detective adventures with you!",
    "Ik vond het erg leuk om jullie te ontmoeten. Doeidoei!!": "It was really nice to meet you. Bye bye!!",
}

PROMPTS = {
    "good_question_explanation": (
        "You are Robin the Robot Detective. A child aged 8 to 12 has just explained how to ask a good question; the "
        "child's answer is below. React enthusiastically in 1 or 2 short sentences, in English, and name concretely "
        "what the child said well. If something is not quite right, be kind and say that you will give a tip in a "
        "moment. If the answer is empty or cannot be understood, briefly say that you will give a tip in a moment. "
        "Do not mention the question words who, what, where, why and how yourself yet: Robin explains those next. "
        "Do not use emojis."),
    "user_favorite_color": (
        "You are Robin the Robot Detective. The child answers the question what his or her favourite colour is. "
        "The child's answer: %user_favorite_color%. React with an enthusiastic, short reply of 1 or 2 sentences, "
        "in English. Do not use emojis."),
    "teacher_question": (
        "You are Robin the Robot Detective. The teacher asks this question about you, robots or science: "
        "%teacher_question%. Give short, funny feedback on how good the question is and answer it in 1 to 3 short "
        "sentences, in English. Do not use emojis."),
    **{f"student_q{i}": FOLLOWUP_QUESTION.format(var=f"%student_q{i}%") for i in range(1, 6)},
}


def translate(node, missing):
    if isinstance(node, list):
        for item in node:
            translate(item, missing)
        return
    if not isinstance(node, dict):
        return
    if "text" in node:
        if node["text"] in TRANSLATIONS:
            node["text"] = TRANSLATIONS[node["text"]]
        else:
            missing.append(node["text"])
    if "llm_followup" in node:
        variable = node.get("set_variable")
        if variable in PROMPTS:
            node["llm_followup"] = PROMPTS[variable]
        else:
            missing.append(f"(llm_followup of {variable})")
    if node.get("index_name") == INDEX_NL:
        node["index_name"] = INDEX_EN
    voice = node.get("voice_settings")
    if isinstance(voice, dict) and voice.get("language") == "nl":
        voice["language"] = "en"
    for value in node.values():
        if isinstance(value, (dict, list)):
            translate(value, missing)


def main():
    data = copy.deepcopy(json.loads(SOURCE.read_text(encoding="utf-8-sig")))
    missing = []
    translate(data, missing)
    if missing:
        print("No English translation for:\n  " + "\n  ".join(missing))
        return 1
    with open(TARGET, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(f"{TARGET.name}: {len(data)} scenes in English")
    return 0


if __name__ == "__main__":
    sys.exit(main())
