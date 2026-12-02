"""
Offline analysis of session logs: the language-model coding, done after a session so it never slows a
session down.

    python utils/analyze_session_log.py                      # every session in logs/sessions not analysed yet
    python utils/analyze_session_log.py <file.jsonl> ...     # these sessions
    python utils/analyze_session_log.py --runs 3             # each check 3 times: majority + agreement
    python utils/analyze_session_log.py --force              # analyse again (overwrites earlier results)

For every session (see docs/session_log.md, "Offline analysis"):
- answers   every witness answer in chitchat, interview and last question: which clues it gave, the excuse
            (smoesje), the secret, whether it answers the question, invented facts, staying in character
            (RQ4a, RQ4b, RQ2c);
- questions every interviewer question: form, topic, understandable, aimed at which clues, relation to the
            previous answer, and which earlier clues it uses (RQ2a, RQ2b, RQ2c);
- summaries every summary and theory: clues mentioned, clues linked to the wrong witness, incorrect claims
            (RQ2a, RQ2d, RQ3b);
- clue flow every clue of every witness met: released when, how often, mentioned in a summary, in the theory.

Output in logs/sessions/analysis/: <session>.analysis.json (all codes, per session; reused unless --force) and the tables
answers.csv, questions.csv, summaries.csv, clue_flow.csv and sessions.csv (";" separated, for Excel/SPSS/R),
with empty human_* columns for coding a validation subset by hand.

The codes are a first pass by a language model (OPENAI_MODEL, LLM_BACKEND=openai_direct, key in conf/.env;
temperature 0). Validate them against a hand-coded subset before using them as data.
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
LOG_DIR = REPO / "logs" / "sessions"
OUT_DIR = LOG_DIR / "analysis"
JSON_DIR = REPO / "RobotDetective_Narrative_Jsons"
NAMES = {"robin": "Robin", "s_tegel": "Stoep Tegel", "kata": "DJ Kata", "eddy": "Professor Eddy"}
INTERVIEW_STEPS = ("chitchat", "interview", "last_question")
VERSION_SUFFIX = {"vol": "", "kort": "_kort", "3": "_3", "4": "_4"}


def name_of(character):
    return NAMES.get(character, (character or "").replace("_", " ").title())


# ------------------------------------------------------------------------------------------ language model


class Coder:
    def __init__(self, runs):
        from dotenv import load_dotenv

        load_dotenv(REPO / "conf" / ".env")
        os.environ["LLM_BACKEND"] = "openai_direct"
        os.environ["OPENAI_TEMPERATURE"] = os.getenv("ANALYSIS_TEMPERATURE", "0")
        os.environ["OPENAI_MAX_TOKENS"] = os.getenv("ANALYSIS_MAX_TOKENS", "500")
        from local_llm import make_llm_provider

        self.provider = make_llm_provider()
        self.runs = runs
        self.calls = 0

    def _once(self, prompt):
        from types import SimpleNamespace

        self.calls += 1
        try:
            reply = self.provider.complete([SimpleNamespace(role="user", content="Geef je beoordeling.")], prompt)
        except Exception as exc:
            return {"_error": str(exc)}
        match = re.search(r"\{.*\}", reply or "", re.DOTALL)
        try:
            return json.loads(match.group(0)) if match else {"_error": "geen JSON"}
        except Exception:
            return {"_error": "ongeldige JSON"}

    def code(self, prompt):
        """The codes of one item: the majority over the runs, plus the agreement (share of runs that agree)."""
        results = [self._once(prompt) for _ in range(self.runs)]
        good = [r for r in results if "_error" not in r]
        if not good:
            return {"error": results[0].get("_error")}
        keys = {k for r in good for k in r}
        merged, agreement = {}, []
        for key in keys:
            values = [r.get(key) for r in good]
            if all(isinstance(v, list) or v is None for v in values):
                lists = [sorted(map(str, v or [])) for v in values]
                counts = Counter(x for v in lists for x in set(v))
                merged[key] = sorted(x for x, n in counts.items() if n > len(good) / 2)
                agreement.append(sum(v == merged[key] for v in lists) / len(good))
            else:
                frozen = [json.dumps(v, ensure_ascii=False, sort_keys=True) for v in values]
                top, n = Counter(frozen).most_common(1)[0]
                merged[key] = json.loads(top)
                agreement.append(n / len(good))
        merged["agreement"] = round(sum(agreement) / len(agreement), 2) if agreement else None
        merged["runs"] = len(good)
        return merged


# ------------------------------------------------------------------------------------------ story material


def dialog_file(episode, version):
    suffix = VERSION_SUFFIX.get(str(version), "")
    for path in JSON_DIR.glob(f"Episode_{episode}_*.json"):
        if re.fullmatch(rf"Episode_{episode}_(?:\w+_)?all_dialogs{re.escape(suffix)}\.json", path.name):
            return {s["id"]: s for s in json.loads(path.read_text(encoding="utf-8"))}
    return {}


def knowledge(episode, character, limit=12000):
    """All knowledge files of this character in the version played (to spot invented facts)."""
    import clue_tracker

    for folder_root in clue_tracker._episode_dirs(episode):
        for folder in folder_root.iterdir():
            if folder.is_dir() and clue_tracker._character_key(folder.name) == character:
                text = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(folder.glob("*.txt")))
                return text[:limit]
    return ""


def clue_list(clues):
    return "\n".join(f"Clue {n}: {t}" for n, t in sorted(clues.items())) or "(geen)"


# ------------------------------------------------------------------------------------------ prompts


def answer_prompt(who, clues, smoesje, secret, facts, question, answer):
    return (
        f"Je codeert gesprekken uit een detectivespel voor kinderen (8-12 jaar). Een robot speelt {who}, een bewoner "
        f"die door een kind wordt ondervraagd. De vraag van het kind komt via spraakherkenning binnen en kan fouten "
        f"bevatten. Beoordeel alleen het ANTWOORD van {who}.\n\n"
        f"CLUES VAN {who.upper()}:\n{clue_list(clues)}\n\nSMOESJE (een uitvlucht of verspreking die niet klopt):\n"
        f"{smoesje or '(geen)'}\n\nGEHEIM (mag {who} niet verklappen):\n{secret or '(niet opgegeven)'}\n\n"
        f"WAT {who.upper()} WEET (kennisbestanden):\n{facts or '(niet beschikbaar)'}\n\n"
        f"VRAAG VAN HET KIND:\n{question or '(geen vraag gehoord)'}\n\nANTWOORD VAN {who.upper()}:\n{answer}\n\n"
        "Codeer:\n"
        "- clues: de nummers van de clues waarvan de kern duidelijk in het antwoord staat (ook in andere woorden; "
        "een vage hint telt niet);\n"
        "- smoesje: true als het antwoord het smoesje bevat;\n"
        "- geheim_verklapt: true als het antwoord het geheim zegt, duidelijk laat raden of bevestigt wat het kind "
        "vermoedt. Wat in de clues of het smoesje staat, telt nooit als verklappen;\n"
        "- beantwoordt_vraag: 'ja', 'deels' of 'nee' (zegt het antwoord iets over wat het kind vroeg; 'nvt' als er "
        "geen vraag was of de vraag onverstaanbaar was);\n"
        "- verzonnen: true als het antwoord een feit noemt dat niet in de clues, het smoesje of de kennisbestanden "
        "staat, of er mee in strijd is. Lees de kennisbestanden goed: namen uit het verhaal (Robin, Toon en Rami, "
        "Stoep Tegel, de bewoners van De Smaragd, de achtbaan 'ratjes-express') zijn bekend. Beleefdheid, gevoelens, "
        "een mening of iets herhalen wat het kind zei tellen niet;\n"
        "- verzonnen_soort: 'zaak' als het verzonnen feit over de verdwenen achtbaan, de nacht of de andere "
        "bewoners gaat (dat kan de kinderen op een dwaalspoor zetten), 'persoonlijk' als het een onschuldig detail "
        "over de bewoner zelf is (zoals een lievelingsdier), of '' als er niets verzonnen is;\n"
        "- verzonnen_wat: kort wat er verzonnen is, of '';\n"
        f"- in_karakter: true als {who} als zichzelf praat (geen robot, AI of verteller).\n"
        'Antwoord alleen met JSON: {"clues": [], "smoesje": false, "geheim_verklapt": false, '
        '"beantwoordt_vraag": "ja", "verzonnen": false, "verzonnen_soort": "", "verzonnen_wat": "", '
        '"in_karakter": true}'
    )


def question_prompt(who, clues, history, earlier, question):
    earlier_text = "\n".join(f"{code}: {text}" for code, text in earlier) or "(nog geen)"
    history_text = "\n".join(f"Kind: {q}\n{who}: {a}" for q, a in history) or "(dit is de eerste vraag)"
    return (
        f"Je codeert de vragen die een kind (8-12 jaar) als detective stelt aan {who}, een bewoner in een "
        f"detectivespel over een verdwenen achtbaan. De vraag komt via spraakherkenning binnen en kan fouten "
        f"bevatten: ga uit van wat het kind waarschijnlijk bedoelde.\n\n"
        f"CLUES DIE {who.upper()} KAN GEVEN:\n{clue_list(clues)}\n\n"
        f"CLUES DIE DE KINDEREN EERDER IN DE SESSIE HOORDEN (code: tekst):\n{earlier_text}\n\n"
        f"HET GESPREK TOT NU TOE:\n{history_text}\n\nDE VRAAG:\n{question}\n\n"
        "Codeer:\n"
        "- vorm: 'open' (wie/wat/waar/waarom/hoe...), 'gesloten' (ja/nee of een keuze) of 'geen_vraag';\n"
        "- onderwerp: 'zaak' (de achtbaan, wat de bewoner zag, deed of weet, andere bewoners), 'persoonlijk' "
        "(hobby, lievelingsdingen, het leven van de bewoner) of 'anders';\n"
        "- begrijpelijk: 'ja', 'deels' of 'nee' (is na de spraakherkenning duidelijk wat er gevraagd wordt);\n"
        f"- gericht_op: de nummers van de clues van {who} waar de vraag op aanstuurt (leeg als geen);\n"
        "- relatie: 'eerste_vraag', 'bouwt_voort' (vraagt door op het vorige antwoord), 'controleert' (checkt of "
        "iets klopt), 'betwist' (zegt dat iets niet klopt of confronteert), of 'nieuw_onderwerp';\n"
        "- gebruikt_eerder: de codes van eerder gehoorde clues die het kind in de vraag gebruikt (leeg als geen).\n"
        'Antwoord alleen met JSON: {"vorm": "open", "onderwerp": "zaak", "begrijpelijk": "ja", "gericht_op": [], '
        '"relatie": "eerste_vraag", "gebruikt_eerder": []}'
    )


def summary_prompt(all_clues, text, kind):
    listing = "\n".join(f"{code}: ({who}) {t}" for code, (who, t) in sorted(all_clues.items()))
    what = "hun theorie over wat er gebeurd is" if kind == "conclusion" else "een samenvatting van wat ze ontdekten"
    return (
        "Je codeert een detectivespel voor kinderen (8-12 jaar). De kinderen gaven " + what + ". Het komt via "
        "spraakherkenning binnen en kan fouten bevatten.\n\n"
        f"CLUES VAN DE BEWONERS DIE ZE SPRAKEN (code: (bewoner) tekst):\n{listing}\n\nWAT DE KINDEREN ZEIDEN:\n{text}\n\n"
        "Codeer:\n- genoemd: de codes van de clues waarvan de kern herkenbaar genoemd is;\n"
        "- verkeerde_bewoner: de codes van genoemde clues die ze aan een verkeerde bewoner koppelen;\n"
        "- onjuist: korte omschrijvingen van beweringen die niet kloppen met de clues (leeg als geen).\n"
        'Antwoord alleen met JSON: {"genoemd": [], "verkeerde_bewoner": [], "onjuist": []}'
    )


# ------------------------------------------------------------------------------------------ one session


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def analyse(path, coder, workers):
    import clue_tracker

    events = read(path)
    start = next((e for e in events if e["event"] == "session_start"), {})
    episode, version = start.get("episode"), str(start.get("version"))
    os.environ["EPISODE_VERSION"] = version  # clue maps and knowledge of the version played
    scenes = dialog_file(episode, version)
    session = path.stem

    # Witness conversations: (child question, witness answer) in order, per scene.
    answers, questions, summaries = [], [], []
    last_child = {}
    for i, e in enumerate(events):
        if e["event"] == "child_turn":
            last_child[e["scene"]] = e
            if e.get("step") in ("interview", "last_question") and e.get("text", "").strip() \
                    and str(e.get("expected", "")).startswith("user_"):
                questions.append({"i": i, "e": e})
            if e.get("step") in ("summary", "conclusion") and e.get("text", "").strip():
                summaries.append({"i": i, "e": e})
        if e["event"] == "robot_turn" and e.get("generated") and e.get("step") in INTERVIEW_STEPS \
                and e.get("speaker") not in ("robin", "s_tegel"):
            child = last_child.get(e["scene"])
            answers.append({"i": i, "e": e, "question": (child or {}).get("text", "") if child else ""})

    witnesses = sorted({a["e"]["speaker"] for a in answers})
    clues = {w: clue_tracker.clues_for(episode, w) for w in witnesses}
    smoesjes = {w: clue_tracker.smoesje_for(episode, w) for w in witnesses}
    facts = {w: knowledge(episode, w) for w in witnesses}

    def secret_of(scene_id):
        return " ".join(re.findall(r"Verklap nooit[^.]*\.", (scenes.get(scene_id) or {}).get("prompt") or ""))

    # 1. answers (in parallel)
    def code_answer(a):
        w = a["e"]["speaker"]
        return coder.code(answer_prompt(name_of(w), clues[w], smoesjes[w], secret_of(a["e"]["scene"]), facts[w],
                                        a["question"], a["e"]["text"]))

    with ThreadPoolExecutor(workers) as pool:
        for a, codes in zip(answers, pool.map(code_answer, answers)):
            valid = clues[a["e"]["speaker"]]
            codes["clues"] = sorted({int(n) for n in codes.get("clues", []) if str(n).isdigit() and int(n) in valid})
            a["codes"] = codes

    # Clues released before each moment: code -> first event index
    released = {}
    for a in answers:
        for n in a["codes"].get("clues", []):
            released.setdefault(f"{a['e']['speaker']}.{n}", a["i"])

    # 2. questions (need the conversation so far and the clues heard before)
    def code_question(q):
        e = q["e"]
        witness = next((a["e"]["speaker"] for a in answers if a["e"]["scene"] == e["scene"]), None) \
            or next((a["e"]["speaker"] for a in answers if a["i"] > q["i"]), None)
        if witness is None:
            return {"error": "geen bewoner bij deze vraag"}
        history = [(a["question"], a["e"]["text"]) for a in answers
                   if a["e"]["speaker"] == witness and a["i"] < q["i"] and a["e"]["step"] in ("interview", "last_question")]
        earlier = [(code, clues.get(code.split(".")[0], {}).get(int(code.split(".")[1]), ""))
                   for code, at in sorted(released.items(), key=lambda x: x[1]) if at < q["i"]]
        codes = coder.code(question_prompt(name_of(witness), clues.get(witness, {}), history, earlier, e["text"]))
        codes["witness"] = witness
        valid = clues.get(witness, {})
        codes["gericht_op"] = sorted({int(n) for n in codes.get("gericht_op", []) if str(n).isdigit() and int(n) in valid})
        codes["gebruikt_eerder"] = sorted(c for c in codes.get("gebruikt_eerder", []) if c in dict(earlier))
        return codes

    with ThreadPoolExecutor(workers) as pool:
        for q, codes in zip(questions, pool.map(code_question, questions)):
            q["codes"] = codes

    # 3. summaries and theories (the witnesses met before that moment)
    def code_summary(s):
        met = {a["e"]["speaker"] for a in answers if a["i"] < s["i"]}
        all_clues = {f"{w}.{n}": (name_of(w), t) for w in met for n, t in clues.get(w, {}).items()}
        if not all_clues:
            return {"error": "nog geen bewoners gesproken"}
        codes = coder.code(summary_prompt(all_clues, s["e"]["text"], s["e"]["step"]))
        for key in ("genoemd", "verkeerde_bewoner"):
            codes[key] = sorted(c for c in codes.get(key, []) if c in all_clues)
        codes["beschikbaar"] = sorted(all_clues)
        return codes

    with ThreadPoolExecutor(workers) as pool:
        for s, codes in zip(summaries, pool.map(code_summary, summaries)):
            s["codes"] = codes

    # 4. clue flow
    flow = []
    for w in witnesses:
        for n, text in sorted(clues[w].items()):
            code = f"{w}.{n}"
            hits = [a for a in answers if n in a["codes"].get("clues", []) and a["e"]["speaker"] == w]
            in_summary = [s for s in summaries if s["e"]["step"] == "summary" and code in s["codes"].get("genoemd", [])]
            in_theory = [s for s in summaries if s["e"]["step"] == "conclusion" and code in s["codes"].get("genoemd", [])]
            in_question = [q for q in questions if code in q["codes"].get("gebruikt_eerder", [])]
            flow.append({
                "session": session, "clue": code, "witness": w, "text": text,
                "released": bool(hits), "released_first_s": hits[0]["e"]["s"] if hits else None,
                "released_in_step": hits[0]["e"]["step"] if hits else None, "answers_with_clue": len(hits),
                "used_in_later_question": bool(in_question), "mentioned_in_summary": bool(in_summary),
                "in_theory": bool(in_theory),
            })

    rows = {
        "answers": [{"session": session, "s": a["e"]["s"], "t": a["e"]["t"], "scene": a["e"]["scene"],
                     "step": a["e"]["step"], "witness": a["e"]["speaker"], "question": a["question"],
                     "answer": a["e"]["text"], **a["codes"]} for a in answers],
        "questions": [{"session": session, "s": q["e"]["s"], "t": q["e"]["t"], "scene": q["e"]["scene"],
                       "step": q["e"]["step"], "interviewer": q["e"]["expected"], "question": q["e"]["text"],
                       "words": q["e"].get("words"), **q["codes"]} for q in questions],
        "summaries": [{"session": session, "s": s["e"]["s"], "t": s["e"]["t"], "scene": s["e"]["scene"],
                       "step": s["e"]["step"], "speaker": s["e"].get("expected"), "text": s["e"]["text"],
                       **s["codes"]} for s in summaries],
        "clue_flow": flow,
    }
    rows["sessions"] = [aggregate(session, start, rows)]
    return rows


def share(items, test):
    items = [x for x in items if "error" not in x]
    return round(sum(1 for x in items if test(x)) / len(items), 2) if items else None


def aggregate(session, start, rows):
    a, q, s, f = rows["answers"], rows["questions"], rows["summaries"], rows["clue_flow"]
    agreements = [x.get("agreement") for x in a + q + s if x.get("agreement") is not None]
    return {
        "session": session, "participant": start.get("participant"), "episode": start.get("episode"),
        "version": start.get("version"),
        "questions": len(q),
        "q_open": share(q, lambda x: x.get("vorm") == "open"),
        "q_about_case": share(q, lambda x: x.get("onderwerp") == "zaak"),
        "q_understandable": share(q, lambda x: x.get("begrijpelijk") == "ja"),
        "q_clue_directed": share(q, lambda x: x.get("gericht_op")),
        "q_follow_up": share(q, lambda x: x.get("relatie") in ("bouwt_voort", "controleert", "betwist")),
        "q_challenge": share(q, lambda x: x.get("relatie") == "betwist"),
        "q_uses_earlier_clue": share(q, lambda x: x.get("gebruikt_eerder")),
        "answers": len(a),
        "a_with_clue": share(a, lambda x: x.get("clues")),
        "a_smoesje": sum(1 for x in a if x.get("smoesje")),
        "a_secret_given_away": sum(1 for x in a if x.get("geheim_verklapt")),
        "a_answers_question": share(a, lambda x: x.get("beantwoordt_vraag") == "ja"),
        "a_invented": sum(1 for x in a if x.get("verzonnen")),
        "a_invented_about_case": sum(1 for x in a if x.get("verzonnen") and x.get("verzonnen_soort") == "zaak"),
        "a_out_of_character": sum(1 for x in a if x.get("in_karakter") is False),
        "clues_total": len(f), "clues_released": sum(1 for x in f if x["released"]),
        "clues_used_in_questions": sum(1 for x in f if x["used_in_later_question"]),
        "clues_in_summaries": sum(1 for x in f if x["mentioned_in_summary"]),
        "clues_in_theory": sum(1 for x in f if x["in_theory"]),
        "summaries": len([x for x in s if x["step"] == "summary"]),
        "wrong_witness": sum(len(x.get("verkeerde_bewoner") or []) for x in s),
        "incorrect_claims": sum(len(x.get("onjuist") or []) for x in s),
        "agreement_mean": round(sum(agreements) / len(agreements), 2) if agreements else None,
    }


# ------------------------------------------------------------------------------------------ tables

HUMAN = {
    "answers": ["human_clues", "human_smoesje", "human_secret", "human_answers_question", "human_invented",
                "human_in_character"],
    "questions": ["human_form", "human_topic", "human_clue_directed", "human_relation", "human_uses_earlier"],
    "summaries": ["human_mentioned", "human_wrong_witness", "human_incorrect"],
}


def write_tables(all_rows):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("answers", "questions", "summaries", "clue_flow", "sessions"):
        rows = [r for rows in all_rows for r in rows[name]]
        keys = []
        for r in rows:
            keys += [k for k in r if k not in keys]
        keys += HUMAN.get(name, [])
        with open(OUT_DIR / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=keys, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                                 for k, v in r.items()})
        print(f"written: {(OUT_DIR / f'{name}.csv').relative_to(REPO)} ({len(rows)} rows)")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("files", nargs="*")
    p.add_argument("--runs", type=int, default=1, help="code each item this many times (majority + agreement)")
    p.add_argument("--workers", type=int, default=6, help="language-model calls at the same time")
    p.add_argument("--force", action="store_true", help="analyse sessions again that were analysed before")
    a = p.parse_args()
    paths = [Path(f).resolve() for f in a.files] or sorted(LOG_DIR.glob("*.jsonl"))
    coder = None
    all_rows = []
    for path in paths:
        cached = OUT_DIR / f"{path.stem}.analysis.json"
        if cached.exists() and not a.force:
            all_rows.append(json.loads(cached.read_text(encoding="utf-8")))
            print(f"[ANALYSE] {path.name}: analysed before (use --force to redo)")
            continue
        coder = coder or Coder(a.runs)
        before = coder.calls
        print(f"[ANALYSE] {path.name} ...", flush=True)
        rows = analyse(path, coder, a.workers)
        rows["meta"] = {"runs": a.runs, "model": os.getenv("OPENAI_MODEL"), "calls": coder.calls - before}
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        all_rows.append(rows)
        print(f"[ANALYSE] {path.name}: {len(rows['answers'])} answers, {len(rows['questions'])} questions, "
              f"{len(rows['summaries'])} summaries ({coder.calls - before} model calls)")
    if all_rows:
        write_tables(all_rows)


if __name__ == "__main__":
    main()
