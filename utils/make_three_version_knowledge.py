"""
Knowledge (RAG) for the 3-interview version: copies of the interviewed characters' knowledge files
without the characters who are not in that episode's story.

    python utils/make_three_version_knowledge.py            # write the copies, report what is left
    python RAG_Vectors/RAG_Ingestion_Episode_<n>.py          # then ingest (the *_3 entries)

In the 3-interview version some characters never appear (episode 1: Trudy and professor Eddy). The
interviewed characters' knowledge still talked about them ("professor Eddy heeft een grote magneet
gebruikt..."), so the children heard about people they never meet. For every interviewed character
this writes Detective_Data/Episode_<n>_..._3/<folder>/ (index <index>_3), where:
- a relationship section about a left-out character (### Trudy) is dropped;
- a line of the general knowledge (De Smaragd - Algemene Kennis) that names one is dropped;
- REWRITES replace the remaining sentences, so the clue stays but the name goes (the character saw
  it, or knows it, themselves).
A sentence that still names a left-out character is reported; add a REWRITE for it.
The full and short versions keep using the original files.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Detective_Data"

# episode -> (source data folder, characters not in the story, {character folder: index name})
EPISODES = {
    1: ("Episode_1_Detective_data", ["Trudy", "Eddy"],
        {"Ep1_Yoyo": "episode_1_yoyo_docs", "Ep1_Jennifer": "episode_1_jennifer_docs",
         "Ep1_Dj_Kata": "episode_1_dj_kata_docs"}),
    2: ("Episode_2_Detective_Data", ["Shukri", "Choukri", "Jennifer"],
        {"Ep2_Heike": "episode_2_heike_docs", "Ep2_Eddy": "episode_2_eddy_docs",
         "Ep2_Toon": "episode_2_toon_docs", "Ep2_Rami": "episode_2_rami_docs"}),
    3: ("Episode_3_Detective_Data", ["Kata", "Heike"],
        {"Ep3_Trudy": "episode_3_trudy_docs", "Ep3_Choukri": "episode_3_choukri_docs",
         "Ep3_S_Tegel": "episode_3_s_tegel_docs"}),
    4: ("Episode_4_Detective_Data", ["Trudy"],
        {"Ep4_Choukri": "episode_4_choukri_docs", "Ep4_Hazel": "episode_4_hazel_docs",
         "Ep4_Eddy": "episode_4_eddy_docs", "Ep4_Yoyo": "episode_4_yoyo_docs"}),
}

# episode -> [(old text, new text)]: applied to every copied file of that episode, after the drops.
REWRITES = {
    1: [
        ("Yoyo weet dat professor eddy ooit een grote magneet had gebruikt om de achtbaan te bouwen.",
         "Yoyo weet dat de achtbaan met een hele grote magneet is gebouwd: daarmee zijn de onderdelen op het "
         "balkon getakeld."),
        ("Jennifer geeft toe dat ze een grote magneet heeft die ze ooit van professor Eddy heeft gekregen.",
         "Jennifer geeft toe dat ze een grote magneet heeft."),
        ("Gisteravond zag je Jennifer in de gang fluisteren met professor Eddy.",
         "Gisteravond zag je Jennifer in de gang fluisteren met iemand die je niet goed kon zien."),
    ],
    2: [
        ("met haar moeder Jennifer en haar vader Leen", "met haar moeder en haar vader Leen"),
        ("Ze houdt van strandjutten en van de zelfgemaakte pudding van Choukri.",
         "Ze houdt van strandjutten en van zelfgemaakte pudding."),
        ("Vanochtend zei Choukri tegen Heike dat er beneden in de hal heel veel pakketjes stonden, en of zij die "
         "niet even rond wilde brengen.",
         "Vanochtend vond Heike beneden in de hal heel veel pakketjes, en ze besloot ze meteen rond te brengen."),
        ("Jennifer is haar moeder, Leen haar vader.", "Heike woont bij haar moeder en haar vader Leen."),
        (" Heike eet graag de pudding van Choukri.", ""),
        ("Choukri draagt altijd heel veel parfum. En Choukri zei tegen Heike dat er beneden veel pakketjes stonden, "
         "en of zij die rond wilde brengen. Misschien heeft hij de pakketjes daar zelf neergelegd?",
         "Een paar nachten geleden kon Heike niet slapen. Rond drie uur zag ze iemand met een grote plant met een "
         "witte bloem de trap op lopen, naar de bovenste verdieping. Ze kon niet zien wie het was."),
        ("Hij heeft Jennifer geholpen om de leenauto te laten vliegen.", "Hij heeft geholpen om de leenauto te laten vliegen."),
        ("skateboard, Hazel vertelde", "skateboard en Hazel vertelde"),
        (", en Choukri bleef maar pudding koken en zeggen dat hij heimwee had naar Marokko", ""),
    ],
    3: [
        ("Ze ergert zich ook al een tijdje aan DJ Kata, die haar mixes over de intercom laat horen.",
         "Ze ergert zich ook al een tijdje aan de harde muziekmixes die over de intercom klinken."),
        ("Ze heeft ooit gemopperd dat Kata dat beter in haar discotheek kan doen.",
         "Ze heeft ooit gemopperd dat die muziek beter in de discotheek kan blijven."),
        ("Clue 1 (Wat vind je van Kata's muziek?):** Trudy vindt het vervelend dat DJ Kata haar mixes over de intercom "
         "laat horen.",
         "Clue 1 (Wat vind je van de muziek in de flat?):** Trudy vindt het vervelend dat er muziekmixes over de "
         "intercom klinken."),
        ("Hij krijgt oude spullen van Yoyo en dj-les van DJ Kata, maar hij mixt alleen met elpees.",
         "Hij krijgt oude spullen van Yoyo, en hij mixt graag muziek, alleen met elpees."),
        ("DJ Kata geeft hem dj-les.", ""),
        ("Heike eet graag zijn pudding.", ""),
        ("De opnames van Trudy, Heike en Choukri heeft zij zo gemaakt.",
         "De opnames van Trudy en Choukri heeft zij zo gemaakt."),
        ("DJ Kata helpt haar vaak met het uitzenden van De Onderste Steen Boven.", ""),
    ],
    4: [
        ("Hij heeft het middeltje dat Trudy zoekt:", "Hij heeft het wondermiddeltje tegen vogelpoep:"),
        ("Trudy lust zijn pudding eigenlijk niet.", ""),
        ("Hazel en Trudy zijn goed bevriend en gaan samen wandelen.", ""),
    ],
}


def strip_sections(text, names):
    """Drop markdown sections (any heading level) whose heading names a left-out character."""
    out, skip_level = [], None
    for line in text.splitlines():
        heading = re.match(r"^(#+)\s+(.*)", line)
        if heading:
            level = len(heading.group(1))
            if skip_level is not None and level <= skip_level:
                skip_level = None
            if skip_level is None and any(re.search(rf"\b{n}\b", heading.group(2), re.I) for n in names):
                skip_level = level
                continue
        if skip_level is None:
            out.append(line)
    return "\n".join(out) + "\n"


def strip_lines(text, names):
    """Drop list items and lines that name a left-out character (for the general knowledge)."""
    keep = [l for l in text.splitlines() if not any(re.search(rf"\b{n}\b", l, re.I) for n in names)]
    return "\n".join(keep) + "\n"


# The 4-interview version (Episode_<n>_..._4.json) has fewer characters left out, so its own copies
# (Detective_Data/Episode_<n>_..._4, indexes <index>_4).
EPISODES_4 = {
    1: ("Episode_1_Detective_data", ["Trudy"],
        {"Ep1_Eddy": "episode_1_eddy_docs", "Ep1_Yoyo": "episode_1_yoyo_docs",
         "Ep1_Jennifer": "episode_1_jennifer_docs", "Ep1_Dj_Kata": "episode_1_dj_kata_docs"}),
    2: ("Episode_2_Detective_Data", ["Shukri", "Choukri"],
        {"Ep2_Heike": "episode_2_heike_docs", "Ep2_Eddy": "episode_2_eddy_docs",
         "Ep2_Jennifer": "episode_2_jennifer_docs", "Ep2_Toon": "episode_2_toon_docs",
         "Ep2_Rami": "episode_2_rami_docs"}),
    3: ("Episode_3_Detective_Data", ["Kata"],
        {"Ep3_Trudy": "episode_3_trudy_docs", "Ep3_Heike": "episode_3_heike_docs",
         "Ep3_Choukri": "episode_3_choukri_docs", "Ep3_S_Tegel": "episode_3_s_tegel_docs"}),
    4: ("Episode_4_Detective_Data", ["Trudy"],
        {"Ep4_Choukri": "episode_4_choukri_docs", "Ep4_Heike": "episode_4_heike_docs",
         "Ep4_Hazel": "episode_4_hazel_docs", "Ep4_Eddy": "episode_4_eddy_docs",
         "Ep4_Yoyo": "episode_4_yoyo_docs"}),
}
REWRITES_4 = {
    1: [
        ("Trudy en de congierge Yoyo zijn niet heel blij met de achtbaan geloof ik…",
         "De conciërge Yoyo is niet heel blij met de achtbaan geloof ik…"),
    ],
    2: [
        ("Ze houdt van strandjutten en van de zelfgemaakte pudding van Choukri.",
         "Ze houdt van strandjutten en van zelfgemaakte pudding."),
        ("Vanochtend zei Choukri tegen Heike dat er beneden in de hal heel veel pakketjes stonden, en of zij die "
         "niet even rond wilde brengen.",
         "Vanochtend vond Heike beneden in de hal heel veel pakketjes, en ze besloot ze meteen rond te brengen."),
        (" Heike eet graag de pudding van Choukri.", ""),
        ("Choukri draagt altijd heel veel parfum. En Choukri zei tegen Heike dat er beneden veel pakketjes stonden, "
         "en of zij die rond wilde brengen. Misschien heeft hij de pakketjes daar zelf neergelegd?",
         "Heike weet niet wie de pakketjes 's nachts in de hal heeft gezet. Wie 's nachts wakker is, heeft misschien "
         "iets gezien: haar moeder Jennifer is een echt nachtmens."),
        ("Ze kan het goed vinden met Choukri, omdat ze allebei van de nacht houden.", ""),
        ("skateboard, Hazel vertelde", "skateboard en Hazel vertelde"),
        (", en Choukri bleef maar pudding koken en zeggen dat hij heimwee had naar Marokko", ""),
    ],
    3: [rewrite for rewrite in REWRITES[3] if "Heike" not in rewrite[0]],
    4: REWRITES[4] + [
        ("met een stoel voor een bestuurder en een stoel voor Trudy, zodat die zittend kan schoonmaken.",
         "met een stoel voor een bestuurder en een stoel voor iemand die zittend kan schoonmaken."),
    ],
}

# suffix -> (episodes, rewrites)
VARIANTS = {"_3": (EPISODES, REWRITES), "_4": (EPISODES_4, REWRITES_4)}


def target_dir(source_folder, suffix="_3"):
    return DATA / (source_folder + suffix)


def main():
    left = 0
    for suffix, (episodes, rewrites) in VARIANTS.items():
        left += write_variant(suffix, episodes, rewrites)
    print(f"{left} sentence(s) still name a left-out character" if left else "No left-out characters named.")
    return 1 if left else 0


def write_variant(suffix, episodes, rewrites):
    left = 0
    for ep, (folder, names, characters) in episodes.items():
        pattern = re.compile(r"\b(" + "|".join(names) + r")\b", re.I)
        for char_folder in characters:
            src = DATA / folder / char_folder
            dst = target_dir(folder, suffix) / char_folder
            dst.mkdir(parents=True, exist_ok=True)
            for old in dst.glob("*.txt"):
                old.unlink()
            for txt in sorted(src.glob("*.txt")):
                text = txt.read_text(encoding="utf-8")
                text = strip_lines(text, names) if "Algemene Kennis" in txt.name else strip_sections(text, names)
                for old, new in rewrites[ep]:
                    text = text.replace(old, new)
                (dst / txt.name).write_text(text, encoding="utf-8")
                for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
                    if pattern.search(sentence):
                        left += 1
                        print(f"  {suffix} ep{ep} {char_folder}/{txt.name}: {sentence.strip()[:200]}")
    return left


if __name__ == "__main__":
    sys.exit(main())
