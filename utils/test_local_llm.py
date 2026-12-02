"""
Try a local language model with a real Robot Detective prompt before using it in a session.

    python utils/test_local_llm.py                      # the model from LOCAL_LLM_MODEL in conf/.env
    python utils/test_local_llm.py --model llama3.2:3b  # another model
    python utils/test_local_llm.py --openai             # the same test with OpenAI, to compare

It plays a short interview with professor Eddy (episode 2): three questions a child might ask,
one of them garbled the way speech recognition sometimes garbles it. For every answer it prints
the time it took. On the robot, more than ~3 seconds per answer feels long for children.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from dotenv import load_dotenv

load_dotenv(REPO / "conf" / ".env")

from nardial.providers.llm import Message

from local_llm import LocalLLMProvider

QUESTIONS = [
    "Hallo professor, wat is er met uw cactus gebeurd?",
    "wie heeft eh de de kak tus ge stoolen",          # garbled, like speech recognition sometimes returns
    "Wat kun je met de bloem van de cactus doen?",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="model name on the local server (default: LOCAL_LLM_MODEL)")
    parser.add_argument("--openai", action="store_true", help="use OpenAI instead, to compare")
    args = parser.parse_args()

    if args.openai:
        # Straight to OpenAI with the same settings as the GPT service (gpt-4o-mini, temperature 0.7),
        # so this comparison does not need the GPT service to be running.
        print("OpenAI gpt-4o-mini")
        llm = LocalLLMProvider(base_url="https://api.openai.com/v1", model="gpt-4o-mini", temperature=0.7,
                               max_tokens=150, timeout=60, api_key=os.getenv("OPENAI_API_KEY"))
    else:
        url = os.getenv("LOCAL_LLM_URL", "http://localhost:11434/v1")
        model = args.model or os.getenv("LOCAL_LLM_MODEL", "qwen2.5:3b")
        print(f"Local model {model} at {url}")
        llm = LocalLLMProvider(base_url=url, model=model,
                               temperature=float(os.getenv("LOCAL_LLM_TEMPERATURE", "0.7")),
                               max_tokens=int(os.getenv("LOCAL_LLM_MAX_TOKENS", "150")),
                               timeout=float(os.getenv("LOCAL_LLM_TIMEOUT", "60")))

    dialogs = json.loads((REPO / "RobotDetective_Narrative_Jsons" / "Episode_2_gigagiebels_all_dialogs.json")
                         .read_text(encoding="utf-8"))
    prompt = next(d for d in dialogs if d["id"] == "Ep2_Scene_7_Eddy_RAG_Interview")["prompt"]
    prompt = prompt.replace("%user_eddy%", "Sam")
    # A piece of Eddy's knowledge, like the knowledge search would add.
    knowledge = (REPO / "Detective_Data" / "Episode_2_Detective_Data" / "Ep2_Eddy" / "conversation_guidelines.txt")
    if knowledge.exists():
        prompt += "\n\nUse the following retrieved knowledge as supporting context.\n\n" + knowledge.read_text(encoding="utf-8")[:3000]

    history, times = [], []
    for question in QUESTIONS:
        history.append(Message(role="user", content=question))
        started = time.monotonic()
        try:
            answer = llm.complete(history, system_prompt=prompt)
        except Exception as exc:
            print(f"\nError: {exc}\nIs the server running and is the model downloaded (`ollama list`)?")
            return 1
        took = time.monotonic() - started
        times.append(took)
        history.append(Message(role="assistant", content=answer))
        print(f"\nKind:  {question}\nEddy:  {answer}\n       ({took:.1f} s)")
    print(f"\nAverage {sum(times) / len(times):.1f} s per answer (the first one includes loading the model).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
