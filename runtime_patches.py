"""Runtime compatibility and resiliency patches for Robot Detective."""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path


def _install_nardial_tts_manager_shim() -> None:
    module_name = "nardial.tts_manager"
    if module_name in sys.modules:
        return
    try:
        from sic_framework.services.elevenlabs_tts.elevenlabs_tts import (  # type: ignore
            ElevenLabsTTS,
            ElevenLabsTTSConf,
            GetElevenLabsSpeechRequest,
        )
    except Exception:
        return

    shim = types.ModuleType(module_name)
    shim.ElevenLabsTTS = ElevenLabsTTS
    shim.ElevenLabsTTSConf = ElevenLabsTTSConf
    shim.GetElevenLabsSpeechRequest = GetElevenLabsSpeechRequest
    sys.modules[module_name] = shim


def _install_rag_timeout_and_fallback_patch() -> None:
    try:
        import sic_framework.services.datastore.redis_datastore as rd  # type: ignore
    except Exception:
        return

    try:
        timeout_sec = float(os.getenv("OPENAI_EMBED_TIMEOUT_SEC", "20"))
    except Exception:
        timeout_sec = 20.0

    # One client per API key: a new client opens a new connection to OpenAI for every RAG query,
    # which measured ~1.5 s slower per question than reusing the connection.
    clients = {}

    def _openai_embed_texts_with_timeout(texts: list[str], *, model: str, api_key: str) -> list[list[float]]:
        try:
            from openai import OpenAI  # type: ignore
        except Exception as e:  # pragma: no cover
            raise RuntimeError(
                "Missing dependency: openai.\n"
                "Install it with: pip install openai\n"
                "Original import error: {}".format(e)
            ) from e
        if not api_key:
            raise RuntimeError("openai_api_key parameter is required")

        client = clients.get(api_key)
        if client is None:
            client = clients[api_key] = OpenAI(api_key=api_key, timeout=timeout_sec)
        resp = client.embeddings.create(model=model, input=texts)
        data = sorted(resp.data, key=lambda d: d.index)
        return [d.embedding for d in data]

    rd._openai_embed_texts = _openai_embed_texts_with_timeout

    original_handle = rd.RedisDatastoreComponent.handle_datastore_actions

    def _safe_handle(self, request):
        try:
            return original_handle(self, request)
        except Exception as exc:
            if rd.is_sic_instance(request, rd.QueryVectorDBRequest):
                self.logger.error("QueryVectorDBRequest failed: {}".format(exc))
                index_name = rd.sanitize_index_name(getattr(request, "index_name", "index"))
                return rd.VectorDBResultsMessage(
                    payload={
                        "index": index_name,
                        "total": 0,
                        "results": [],
                        "error": str(exc),
                    }
                )
            raise

    rd.RedisDatastoreComponent.handle_datastore_actions = _safe_handle


def _install_connector_rag_timeout_patch() -> None:
    """
    Guard client-side RAG requests so the interview loop does not block when datastore
    replies are missing or delayed.
    """
    try:
        from sic_framework.core.connector import SICConnector  # type: ignore
        from sic_framework.services.datastore.redis_datastore import VectorDBResultsMessage  # type: ignore
    except Exception:
        return

    import time

    original_request = SICConnector.request

    try:
        rag_timeout_sec = float(os.getenv("RAG_QUERY_TIMEOUT_SEC", "12"))
    except Exception:
        rag_timeout_sec = 12.0
    try:
        user_model_timeout_sec = float(os.getenv("USER_MODEL_TIMEOUT_SEC", "3"))
    except Exception:
        user_model_timeout_sec = 3.0
    try:
        datastore_retry_sec = float(os.getenv("DATASTORE_RETRY_SEC", "60"))
    except Exception:
        datastore_retry_sec = 60.0

    # Participant data (the user model) is read and written through the datastore service on almost
    # every step of a scene, with a default timeout of 100 s. When that service hangs, every step waited
    # 100 s and the episode looked frozen. nardial already falls back to its in-memory copy when such a
    # request fails, so: fail fast, and after a timeout skip the datastore for DATASTORE_RETRY_SEC.
    user_model_requests = {
        "GetScopedRecordRequest", "SetScopedKeyValuesRequest", "GetScopedKeyValuesRequest",
        "GetScopedKeysRequest", "DeleteScopedKeyValuesRequest",
    }
    datastore_down_until = [0.0]

    def _safe_request(self, request, timeout=100.0, block=True):
        name = request.__class__.__name__
        is_rag_query = name == "QueryVectorDBRequest"
        if name in user_model_requests:
            if time.monotonic() < datastore_down_until[0]:
                raise TimeoutError("datastore unavailable, using the in-memory user model")
            try:
                return original_request(self, request, timeout=min(float(timeout), user_model_timeout_sec), block=block)
            except TimeoutError:
                datastore_down_until[0] = time.monotonic() + datastore_retry_sec
                self.logger.error(
                    "Datastore did not answer {} within {}s; continuing with the in-memory user model and "
                    "skipping the datastore for {}s. Check the run-redis / run_datastore window.".format(
                        name, user_model_timeout_sec, datastore_retry_sec))
                raise
        if not is_rag_query:
            return original_request(self, request, timeout=timeout, block=block)

        effective_timeout = min(float(timeout), rag_timeout_sec)
        try:
            if time.monotonic() < datastore_down_until[0]:
                raise TimeoutError("datastore unavailable")
            return original_request(self, request, timeout=effective_timeout, block=block)
        except TimeoutError as exc:
            datastore_down_until[0] = max(datastore_down_until[0], time.monotonic() + datastore_retry_sec)
            self.logger.error("RAG query timed out after {}s: {}".format(effective_timeout, exc))
            return VectorDBResultsMessage(
                payload={
                    "index": getattr(request, "index_name", ""),
                    "total": 0,
                    "results": [],
                    "error": "rag_query_timeout",
                }
            )
        except Exception as exc:
            self.logger.error("RAG query failed: {}".format(exc))
            return VectorDBResultsMessage(
                payload={
                    "index": getattr(request, "index_name", ""),
                    "total": 0,
                    "results": [],
                    "error": str(exc),
                }
            )

    SICConnector.request = _safe_request


def _install_vector_store_quality_patch() -> None:
    """Improve RAG snippet quality to reduce prompt-echo behavior."""
    try:
        from nardial.providers.vector_store.redis_store import RedisVectorStoreProvider  # type: ignore
        from sic_framework.services.datastore.redis_datastore import (  # type: ignore
            QueryVectorDBRequest,
            VectorDBResultsMessage,
        )
    except Exception:
        return

    def _is_low_signal_query(text: str) -> bool:
        normalized = " ".join((text or "").strip().lower().split())
        if not normalized:
            return True
        greetings = {"hoi", "hallo", "hey", "yo", "oke", "ok", "hi", "goedemorgen", "goedemiddag"}
        if normalized in greetings:
            return True
        return len(normalized.split()) <= 2 and "?" not in normalized

    def _clean_snippet(content: str) -> str:
        import re

        heading_drops = {
            "personal history trudy",
            "personal relationships trudy",
            "mystery knowlegde",
            "ep1 mystery knowledge trudy",
            "conversation guidelines",
        }
        # The knowledge files are Markdown (utils/format_knowledge_md.py): strip the markup, and drop the
        # section headings of every character, so the LLM does not echo "Personal history ..." or "##".
        section_heading = re.compile(
            r"^(personal history|personal relationships|interpersonal relationships|mystery knowle?d?ge?|mystery knowlegde"
            r"|ep\s*\d+\s+mystery knowledge|conversation guidelines|clues|beschuldiging)\b", re.IGNORECASE)
        lines = []
        for raw in (content or "").replace("\ufeff", "").splitlines():
            line = raw.strip()
            is_heading = line.startswith("#")
            line = re.sub(r"^#+\s*", "", line)
            line = re.sub(r"^[-*]\s+", "", line).replace("**", "").strip()
            if not line:
                continue
            low = line.lower()
            if low in heading_drops or (is_heading and section_heading.match(line)):
                continue
            if "haal dit uit de rag" in low:
                continue
            lines.append(line)
        cleaned = " ".join(lines).strip()
        if len(cleaned) > 420:
            cleaned = cleaned[:420].rsplit(" ", 1)[0] + "..."
        return cleaned

    def _query(self, text: str, index_name: str | None = None, k: int = 5) -> list[str]:
        user_text = str(text or "").strip()
        if _is_low_signal_query(user_text):
            return []

        query_index = index_name or self._index_name
        if not query_index:
            raise ValueError("RedisVectorStoreProvider.query requires an index name")

        result = self._datastore.request(
            QueryVectorDBRequest(
                index_name=query_index,
                query_text=user_text,
                openai_api_key=self._openai_api_key,
                k=max(1, min(int(k), 3)),
                partition="default",
                embedding_model=self._embedding_model,
            )
        )

        if not isinstance(result, VectorDBResultsMessage):
            return []

        snippets = []
        for idx, item in enumerate(result.payload.get("results", []), start=1):
            cleaned = _clean_snippet(item.get("content") or "")
            if not cleaned:
                continue
            source = Path(item.get("doc_path") or "unknown").name
            snippets.append(f"[{idx}] Source: {source}\nFacts: {cleaned}")
            if len(snippets) >= 3:
                break
        return snippets

    RedisVectorStoreProvider.query = _query

    # Warm-up: the first knowledge lookup of a session was ~4 s slower than the rest, because the datastore
    # service first loads the openai library (~1.9 s), creates its client (~0.6 s) and opens the connection
    # (~1.6 s extra). One dummy lookup in the background while the episode starts pays that before any
    # child asks something. Disable with RAG_WARMUP=0 in conf/.env.
    original_init = RedisVectorStoreProvider.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        if kwargs.get("ingest_docs") or not self._index_name:
            return
        if os.getenv("RAG_WARMUP", "1").strip().lower() not in {"1", "true", "yes", "y"}:
            return
        import threading
        import time

        def warm_up():
            started = time.monotonic()
            try:
                self._datastore.request(QueryVectorDBRequest(
                    index_name=self._index_name, query_text="opwarmen", openai_api_key=self._openai_api_key,
                    k=1, partition="default", embedding_model=self._embedding_model,
                ))
                print("[RAG] knowledge lookup warmed up in {:.1f} s".format(time.monotonic() - started), flush=True)
            except Exception as exc:
                print("[RAG] warm-up failed (the first lookup may be slower): {}".format(exc), flush=True)

        threading.Thread(target=warm_up, name="rag-warmup", daemon=True).start()

    RedisVectorStoreProvider.__init__ = __init__


def _strip_speaker_labels(text: str) -> str:
    """
    Remove a speaker label the LLM copied from the transcript ("Eddy: Wat leuk..." -> "Wat leuk..."), and
    cut the reply off where it starts writing someone else's turn ("... \nKind: ...").
    """
    import re

    try:
        from character_styles import CHARACTER_STYLES
        names = [name.replace("_", " ") for name in CHARACTER_STYLES]
    except Exception:
        names = []
    names += ["professor eddy", "dj kata", "stoep tegel", "robot", "verteller", "kind"]
    label = r"(?:{})\s*:".format("|".join(sorted({re.escape(n) for n in names}, key=len, reverse=True)))
    text = re.sub(r"^\s*(?:{}\s*)+".format(label), "", text or "", flags=re.IGNORECASE)
    other_turn = re.search(r"\n\s*{}".format(label), text, flags=re.IGNORECASE)
    return (text[:other_turn.start()] if other_turn else text).strip()


def _drop_unfinished_sentence(text: str) -> str:
    """
    Cut a reply back to its last complete sentence when the LLM hit its token limit mid-sentence
    ("... Ga zo door met het onderzoeken van"), so the robot never stops halfway through a sentence.
    """
    import re

    stripped = (text or "").rstrip()
    if not stripped or re.search(r"[.!?…][\"'”’)]*$", stripped):
        return text
    ends = [m.end() for m in re.finditer(r"[.!?…][\"'”’)]*(?=\s)", stripped)]
    return stripped[:ends[-1]] if ends else text


def _single_topic_question(question: str) -> str:
    """
    Cut a double-barreled question down to its first part:
    "Heb je een favoriete groep of een nummer dat je vaak luistert?" -> "Heb je een favoriete groep?"
    "Speel je vaak nummers die je leuk vindt, of maak je ook je eigen muziek?" -> "Speel je vaak nummers die je leuk vindt?"
    A simple choice like "Vind je het spannend of eng?" is left alone.
    """
    import re

    body = question.rstrip().rstrip("?").rstrip()
    joins = [
        r",\s+(?:of|en)\s+",
        r"\s+of\s+(?=(?:een|ook|maak|speel|heb|ben|vind|ga|doe|wil|zou|kun|kan|zing|luister|bouw)\b)",
        r"\s+en\s+(?=(?:wat|waar|waarom|hoe|wie|welk\w*|wanneer|hoeveel)\b)",
    ]
    cuts = [m.start() for pattern in joins for m in re.finditer(pattern, body, re.IGNORECASE)
            if len(body[:m.start()].split()) >= 3]
    return body[:min(cuts)].rstrip(" ,") + "?" if cuts else question


def _limit_questions(text: str, max_questions: int) -> str:
    """
    Make an LLM reply ask children at most one thing, and end on that question.

    Short reactions like "Echt waar?" (3 words or fewer), tag questions like "..., nietwaar?" or
    "..., vind je ook niet?" and hints like "Wist je dat ...?" do not count as questions. With
    max_questions=1, only the last real question is kept (the model usually ends on the question it
    means), cut down to a single topic, and moved to the very end, so children hear that it is their
    turn ("Wat zing jij? Ik zing graag!" becomes "Ik zing graag! Wat zing jij?"). With
    max_questions=0 all real questions are removed; if nothing is left, the text is kept as is.
    """
    import re

    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", (text or "").strip()) if s]
    rhetorical = re.compile(
        r"(?:\b(?:nietwaar|toch|h[eè]|of niet|vind je ook niet|weet je wel)\?$)|(?:^wist je dat\b)", re.IGNORECASE
    )

    def is_real_question(sentence: str) -> bool:
        sentence = sentence.strip().rstrip(" \"'”’)")
        return sentence.endswith("?") and len(sentence.split()) > 3 and not rhetorical.search(sentence)

    questions = [s for s in sentences if is_real_question(s)]
    others = [s for s in sentences if not is_real_question(s)]
    if not questions:
        return text
    if max_questions <= 0:
        return " ".join(others) or text
    return " ".join(others + [_single_topic_question(questions[-1])])


_voice_to_character_cache: dict | None = None
_recent_thinking: dict[str, list[str]] = {}  # character -> thinking phrases said last (no repeats)


async def _while_thinking(agent, voice_settings, llm_call, think: bool = True):
    """
    Await `llm_call` while the character says a short thinking sound ("Hmm...") with a thinking
    gesture, so the wait for the answer does not feel empty. The sounds are per character in
    character_styles.py and come from the voice cache after their first use.
    Disable with THINKING_SOUNDS=0 in conf/.env. An answer that is ready within THINKING_DELAY_SEC
    (default 1.2 s) gets no thinking sound at all.
    """
    import asyncio
    import random

    task = asyncio.ensure_future(llm_call)
    if not think or os.getenv("THINKING_SOUNDS", "1").strip().lower() not in {"1", "true", "yes", "y"}:
        return await task
    try:
        delay = float(os.getenv("THINKING_DELAY_SEC", "1.2"))
    except ValueError:
        delay = 1.2
    done, _ = await asyncio.wait({task}, timeout=delay)
    if done:
        return task.result()
    try:
        from character_styles import CHARACTER_STYLES, DEFAULT_CHARACTER, THINKING_GESTURES

        global _voice_to_character_cache
        if _voice_to_character_cache is None:
            _voice_to_character_cache = _voice_id_to_character()
        voice_id = (voice_settings or {}).get("voice_id")
        character = _voice_to_character_cache.get(voice_id, DEFAULT_CHARACTER) if voice_id else DEFAULT_CHARACTER
        sounds = (CHARACTER_STYLES.get(character) or {}).get("thinking")
        if sounds:
            device = agent.orchestrator.device
            if THINKING_GESTURES and hasattr(device, "play_animation"):
                device.play_animation(random.choice(THINKING_GESTURES), run_async=True)
            # animated=False: the thinking gesture replaces the usual speaking gesture.
            # Not the same phrase as the last few times this character thought out loud.
            recent = _recent_thinking.setdefault(character, [])
            fresh = [s for s in sounds if s not in recent] or sounds
            phrase = random.choice(fresh)
            recent.append(phrase)
            del recent[:len(recent) - min(3, len(sounds) - 1)]
            await agent.say(phrase, voice_settings=voice_settings, animated=False)
    except Exception as exc:
        print("Thinking sound failed: {}".format(exc))
    return await task


def _install_llm_memory_patch() -> None:
    """
    Give llm_based scenes a real conversation memory.

    Stock nardial only keeps the children's answers as plain strings, which
    request_from_llm then drops, so every LLM turn sees nothing but the latest
    answer. That makes characters repeat questions (e.g. asking twice which song
    the children would sing). This patch:

    - passes the full exchange as user/assistant messages;
    - adds a transcript of what was just said in the session (including the
      scripted lines that set up the chat) to the system prompt;
    - fills %variables% from the user model into the prompt;
    - lets the character close on the last turn instead of asking a question
      nobody answers;
    - matches quit phrases on whole words ("dag" no longer matches "vandaag").
    """
    try:
        import re
        from time import monotonic

        import nardial.mini_dialogs as md
        from nardial.moves import MOVE_ANSWER_LLM, MOVE_ASK_LLM
    except Exception:
        return

    try:
        transcript_lines = int(os.getenv("LLM_TRANSCRIPT_LINES", "40"))
    except Exception:
        transcript_lines = 40
    try:
        closing_margin_sec = float(os.getenv("LLM_CLOSING_MARGIN_SEC", "20"))
    except Exception:
        closing_margin_sec = 20.0

    speaker_names = {"robin": "Robin", "s_tegel": "Stoep Tegel", "dj_kata": "Kata", "narrator": "Verteller"}
    no_answer = "(Het kind zei niets, of het was niet te verstaan.)"
    start_chat = "(Begin het gesprek.)"

    # The LLM guessed some genders from the names (Yoyo as "zij", Kata as "hij").
    pronoun_rule = (
        "\n- Hij of zij: Yoyo is een man (hij, hem, zijn; meneer Yoyo). DJ Kata, Jennifer en Stoep Tegel "
        "zijn vrouwen (zij, haar). Professor Eddy, Shukri, Toon en Rami zijn mannen of jongens (hij, hem). "
        "Robin is een robot (hij)."
    )
    try:  # nardial 0.4.4+: listen() takes listen_type / listen_settings
        import nardial.listen_settings  # noqa: F401
        new_listen_api = True
    except ImportError:
        new_listen_api = False

    memory_rules = (
        "\n\nGEHEUGEN EN GESPREK\n"
        "- Hieronder staat wat er zojuist gezegd is. Gebruik dit als je geheugen: stel nooit een vraag "
        "die al gesteld of beantwoord is, en bouw voort op wat de kinderen al verteld hebben.\n"
        "- De antwoorden van de kinderen komen uit spraakherkenning en kunnen fouten bevatten. Klinkt iets "
        "vreemd, ga dan uit van wat het kind waarschijnlijk bedoelde.\n"
        f"- Staat er '{no_answer}', herhaal je vraag dan niet letterlijk: stel hem korter en makkelijker, "
        "of vertel zelf iets en ga verder.\n"
        "- Alles wat je schrijft wordt hardop uitgesproken tegen kinderen: houd je aan de lengte uit je "
        "instructies (meestal 1 of 2 korte zinnen). "
        "Geen emojis, aanhalingstekens, opsommingen of beschrijvingen tussen haakjes.\n"
        "- Je weet alleen wat in je eigen instructies en je eigen opgehaalde kennis staat. Vertelt een kind "
        "iets wat een andere bewoner zei, reageer er dan kort op (bijvoorbeeld 'Zei Yoyo dat?'), maar neem het "
        "niet over als iets wat jij weet, en begin er niet zelf over.\n"
        "- Schrijf alleen wat jij zelf nu hardop zegt, in de ik-vorm. De namen met een dubbele punt "
        "hieronder bij 'ZOJUIST GEZEGD' zijn alleen om te laten zien wie wat zei: zet nooit zelf een naam "
        "voor je tekst (dus niet 'Eddy: ...') en schrijf nooit wat een ander zegt.\n"
        "- Stel per beurt hooguit één vraag, over maar één ding, en zet die helemaal aan het eind. "
        "Dus niet 'Wat luister je graag? Of maak je zelf muziek?' en niet 'Welk liedje zing je, en waar "
        "zing je het?', maar alleen 'Welk liedje zing jij het liefst?'. Geen keuzelijstjes in je vraag."
        + pronoun_rule
    )
    # Repeated as the very last instruction (after the transcript): gpt-4o-mini follows the end of
    # the prompt best, and kept asking two things at once when this was only in the middle.
    one_question_rule = (
        "\n\nBELANGRIJK: stel hooguit één korte vraag, over maar één ding. Dus geen 'of' of 'en' met "
        "een tweede vraag erin. Zet die vraag als allerlaatste zin: zeg na je vraag niets meer."
    )
    no_question_rule = (
        "\n\nStel zelf geen vraag: na jouw antwoord gaat het gesprek meteen verder met iets anders."
    )
    # English episodes (EPISODE_LANGUAGE=en, e.g. Episode_0_all_dialogs_en.json): the same rules in
    # English, so the model does not slip into Dutch.
    english = os.getenv("EPISODE_LANGUAGE", "nl").strip().lower().startswith("en")
    if english:
        pronoun_rule = (
            "\n- He or she: Yoyo is a man (he, him; Mr Yoyo). DJ Kata, Jennifer and Stoep Tegel are women "
            "(she, her). Professor Eddy, Shukri, Toon and Rami are men or boys (he, him). Robin is a robot (he). "
            "Always answer in English."
        )
        no_question_rule = (
            "\n\nDo not ask a question yourself: right after your answer the conversation moves on to something else."
        )
    last_turn_rule = (
        "\n\nDIT IS JE LAATSTE BEURT: reageer kort op wat er net gezegd is. Stel GEEN vraag meer, "
        "en neem alleen afscheid als je instructies daarom vragen."
    )

    def _speaker(entry) -> str:
        if entry.get("role") == "user":
            return "Kind"
        character = entry.get("character")
        if not character:
            return "Robot"
        return speaker_names.get(character, str(character).replace("_", " ").title())

    def _transcript(session_history, only_character=None) -> list[str]:
        """
        What was just said, for the LLM's memory. With only_character (a resident's own chitchat or
        interview), the lines of OTHER residents and Robin's recaps of them are left out: otherwise one
        resident's information spread to every later character ("Jennifer had geen sleutel", told by
        Yoyo, then repeated by everyone). The children's and Robin's lines stay.
        """
        lines = []
        for entry in session_history or []:
            if not isinstance(entry, dict) or entry.get("role") not in ("robot", "user"):
                continue
            entry_type = str(entry.get("type") or "")
            if not (entry_type in ("say", "llm_followup") or entry_type.startswith(("ask_", "answer_"))):
                continue
            text = str(entry.get("text") or "").strip() or (no_answer if entry.get("role") == "user" else "")
            if only_character and entry.get("role") == "robot":
                speaker = entry.get("character")
                if text.startswith("Even op een rijtje") or (speaker and speaker not in narrators and speaker != only_character):
                    continue
            if text:
                lines.append(f"{_speaker(entry)}: {text}")
        return lines[-transcript_lines:]

    narrators = {"robin", "s_tegel", "narrator"}

    def _episode_clues(session_history) -> list[str]:
        """
        Everything the residents said to the children in this session (scripted lines and interviews),
        plus Robin's recaps: the clues the children actually heard. For an ask_llm move with
        "include_episode_clues": true (Stoep Tegel's summary at the end), which otherwise only sees the
        last LLM_TRANSCRIPT_LINES lines and would fill the gaps with clues nobody found.
        """
        lines = []
        for entry in session_history or []:
            if not isinstance(entry, dict) or entry.get("role") != "robot":
                continue
            text = str(entry.get("text") or "").strip()
            character = entry.get("character")
            if text.startswith("Even op een rijtje"):
                lines.append(f"Robin (samenvatting): {text}")
            elif text and character and character not in narrators:
                lines.append(f"{_speaker(entry)}: {text}")
        return lines[-120:]  # the exact clue list comes from clue_tracker; this is context, kept short for speed

    def _fill_variables(text: str, user_model) -> str:
        try:
            items = list(user_model.items())
        except Exception:
            return text
        for var, value in items:
            text = text.replace(f"%{var}%", str(value))
        return text

    def _said_quit(user_input: str, quit_phrases) -> bool:
        # Only a short answer counts as "I want to stop" ("doei", "dag Eddy", "ik ben klaar"). A whole
        # question that happens to contain a quit word does not: speech recognition heard "Eddy, waar heb
        # jij voor het laatst dag nagezien" (... de achtbaan gezien) and the interview ended unanswered.
        if len(re.findall(r"\w+", user_input or "")) > 4:
            return False
        for phrase in quit_phrases or []:
            if phrase and re.search(r"\b" + re.escape(phrase) + r"\b", user_input, re.IGNORECASE):
                return True
        return False

    original_say = md.MiniDialog.handle_move_say

    async def handle_move_say(self, move):
        # Remember who spoke each scripted line so the transcript can name them.
        before = len(self.session_history)
        await original_say(self, move)
        character = self._get(move, "character")
        if character and len(self.session_history) > before:
            self.session_history[-1].setdefault("character", character)

    async def _run_llm_exchange(self, prompt: str, max_turns: int, set_variable=None, quit_phrases=None,
                                quit_signal=None, speak_first: bool = True, duration=None,
                                rag_enabled: bool = False, index_name=None, voice_settings=None,
                                listen_settings=None, **_ignored):
        # nardial 0.4.4+ passes listen_settings (the move's listen settings) and listens with
        # listen_type="ask_llm"; older versions have neither, so only pass them on when supported.
        listen_kwargs = {"listen_type": "ask_llm", "listen_settings": listen_settings} if new_listen_api else {}
        agent = self.conversation_agent
        character = getattr(self, "character", None)
        if voice_settings is None and character:
            # nardial 0.4 runs an llm_based scene without a voice: the character's own voice, not Robin's.
            voice_settings = self._get_voice_settings({"character": character})
        start_time = monotonic()

        def remaining_time():
            if duration is None:
                return None
            return max(0.0, duration - (monotonic() - start_time))

        resident = character if (character and character not in narrators and isinstance(self, md.LLMDialog)) else None
        transcript = _transcript(self.session_history, only_character=resident)
        system_prompt = _fill_variables(prompt or "", self.user_model) + memory_rules
        if getattr(self, "_include_episode_clues", False):
            clues = _episode_clues(self.session_history)
            system_prompt += ("\n\nWAT DE BEWONERS IN DIT AVONTUUR TEGEN DE DETECTIVES ZEIDEN (en Robins samenvattingen):\n"
                              + ("\n".join(clues) if clues else "(nog niets)"))
            # The exact count from clue_tracker: which clues came up in the interviews of this session.
            try:
                import clue_tracker

                counted = await clue_tracker.summary()
                if counted["total"]:
                    system_prompt += (
                        "\n\nGEVONDEN CLUES (precies geteld, {} van de {}):\n".format(counted["found"], counted["total"])
                        + ("\n".join("- " + t for t in counted["found_texts"]) or "(geen)")
                        + "\n\nINSCHATTING (zeg dit in je eigen woorden): "
                        + clue_tracker.estimate(counted["found"], counted["total"]))
            except Exception as exc:
                print("[CLUES] summary failed: {}".format(exc))
        if transcript:
            system_prompt += "\n\nZOJUIST GEZEGD:\n" + "\n".join(transcript)

        messages: list[dict] = []
        user_input = start_chat
        # The scene `duration` only decides whether a new round starts. Once the robot listens, the
        # child gets the full listen window (NAO_LISTEN_TIMEOUT_SEC); cutting it to the scene time
        # left chopped children off mid-question.
        if not speak_first:
            timeout = remaining_time()
            if timeout is not None and timeout <= 0:
                return
            result = await agent.orchestrator.listen(**listen_kwargs)
            heard = (result.transcript or "").strip()
            self._record_user(MOVE_ANSWER_LLM, heard)
            if _said_quit(heard, quit_phrases):
                return
            user_input = heard or no_answer

        turns = max_turns or md.MAX_LLM_TURNS
        for turn in range(turns):
            timeout = remaining_time()
            child_spoke = user_input not in (no_answer, start_chat)
            # Out of time, but a child just asked or said something: still answer it, as the closing
            # turn, before the scene ends (and Robin says there is time for one more question).
            if timeout is not None and timeout <= 0 and not child_spoke:
                return
            last_turn = turn == turns - 1 or (timeout is not None and (timeout <= 0 or timeout < closing_margin_sec))

            llm_text = await _while_thinking(
                agent,
                voice_settings,
                agent.ask_llm(
                    user_prompt=user_input,
                    context_messages=messages,
                    system_prompt=system_prompt + (last_turn_rule if last_turn else one_question_rule),
                    rag_enabled=rag_enabled and user_input not in (no_answer, start_chat),
                    index_name=index_name,
                ),
                # Only when reacting to something a child actually said.
                # (and during Stoep Tegel's summary at the end, which takes a few seconds to write).
                think=user_input not in (no_answer, start_chat) or getattr(self, "_include_episode_clues", False),
            )
            if llm_text is None:
                return

            llm_text = _strip_speaker_labels(llm_text)
            # A hidden count a prompt can ask for first ("[aantal: 3]", Stoep Tegel's estimate); never spoken.
            llm_text = re.sub(r"^\s*\[aantal:\s*\d+\]\s*", "", llm_text, flags=re.IGNORECASE)
            ended = bool(quit_signal and quit_signal in llm_text)
            if not ended:  # a reply that hit the token limit ends mid-sentence (and never reaches <<QUIT>>)
                llm_text = _drop_unfinished_sentence(llm_text)
            reply = llm_text.replace(quit_signal, "").strip() if quit_signal else llm_text.strip()
            # Nobody listens after a closing turn, so it gets no question at all.
            reply = _limit_questions(reply, 0 if (ended or last_turn) else 1)
            messages.append({"role": "user", "content": user_input})
            if reply:
                messages.append({"role": "assistant", "content": reply})
                await agent.say(reply, voice_settings=voice_settings)
                self._record_robot(MOVE_ASK_LLM, reply, **({"character": character} if character else {}))
            if ended or last_turn:
                return

            timeout = remaining_time()
            if timeout is not None and timeout <= 0:
                return
            result = await agent.orchestrator.listen(**listen_kwargs)
            heard = (result.transcript or "").strip()
            self._record_user(MOVE_ANSWER_LLM, heard)
            if set_variable and heard:
                self.user_model[set_variable] = self.extract_open_value(heard)
            if _said_quit(heard, quit_phrases):
                return
            user_input = heard or no_answer

    async def _generate_llm_followup(self, user_answer: str, system_prompt: str, voice_settings=None):
        # The next scripted move follows right after a followup, so a question here would stack on
        # top of the next scripted question.
        context_messages = [
            entry.get("text", "") for entry in self.session_history if entry.get("text") is not None
        ]
        rag_enabled, index_name = getattr(self, "_followup_rag", None) or (False, None)
        llm_text = await _while_thinking(
            self.conversation_agent,
            voice_settings,
            self.conversation_agent.ask_llm(
                user_prompt=user_answer,
                context_messages=context_messages,
                system_prompt=(system_prompt or "") + "\n" + pronoun_rule + no_question_rule,
                rag_enabled=rag_enabled and bool((user_answer or "").strip()),
                index_name=index_name,
            ),
            think=bool((user_answer or "").strip()),
        )
        llm_text = _limit_questions(_drop_unfinished_sentence(_strip_speaker_labels(llm_text or "")), 0)
        if llm_text:
            await self.conversation_agent.say(llm_text, voice_settings=voice_settings)
            self._record_robot(md.MOVE_LLM_FOLLOWUP, llm_text)

    original_ask_llm = md.MiniDialog.handle_move_ask_llm

    async def handle_move_ask_llm(self, move):
        if not isinstance(move, dict):
            return await original_ask_llm(self, move)
        self._include_episode_clues = bool(move.get("include_episode_clues"))
        try:
            # Read the move ourselves: nardial 0.4's MoveAskLLM drops speak_first, duration, rag_enabled,
            # index_name and character. Without speak_first=false the reaction to the note-keepers' clue
            # talked first and never listened; without character Stoep Tegel spoke in Robin's voice.
            return await self._run_llm_exchange(
                prompt=move.get("prompt", ""),
                max_turns=move.get("max_turns") or md.MAX_LLM_TURNS,
                set_variable=move.get("set_variable"),
                quit_phrases=move.get("quit_phrases"),
                quit_signal=move.get("quit_signal"),
                speak_first=move.get("speak_first", True),
                duration=move.get("duration"),
                rag_enabled=bool(move.get("rag_enabled", False)),
                index_name=move.get("index_name"),
                voice_settings=self._get_voice_settings(move),
            )
        finally:
            self._include_episode_clues = False

    md.MiniDialog.handle_move_ask_llm = handle_move_ask_llm

    def _with_followup_rag(original_handler):
        # nardial drops "rag_enabled" and "index_name" from ask moves, so an llm_followup never used
        # the knowledge base (e.g. Robin answering the children's questions in episode 0).
        async def handler(self, move):
            if isinstance(move, dict) and move.get("rag_enabled"):
                self._followup_rag = (True, move.get("index_name"))
            try:
                return await original_handler(self, move)
            finally:
                self._followup_rag = None

        return handler

    md.MiniDialog.handle_move_say = handle_move_say
    async def _run_llm_exchange_and_count_clues(self, *args, **kwargs):
        try:
            return await _run_llm_exchange(self, *args, **kwargs)
        finally:
            # After a chitchat/interview with a character: check (in the background) which of their clues
            # came up in what they said in conversation; see clue_tracker.py.
            character = getattr(self, "character", None)
            if character and isinstance(self, md.LLMDialog):
                try:
                    import clue_tracker

                    lines = [str(e.get("text") or "") for e in self.session_history
                             if isinstance(e, dict) and e.get("role") == "robot"
                             and e.get("type") == MOVE_ASK_LLM and e.get("character") == character]
                    clue_tracker.check_in_background(
                        self.conversation_agent, self.dialog_id, character,
                        _speaker({"role": "robot", "character": character}), lines)
                except Exception as exc:
                    print("[CLUES] could not start the check for {}: {}".format(character, exc))

    md.MiniDialog._run_llm_exchange = _run_llm_exchange_and_count_clues

    # nardial 0.4 drops the "character" of an llm_based scene (0.3 kept it): without it the chat or
    # interview was spoken in Robin's voice, and the clue check and the per-character memory did not
    # know who was talking.
    original_llm_from_doc = md.LLMDialog.from_doc.__func__

    @classmethod
    def llm_from_doc(cls, doc, **common):
        dialog = original_llm_from_doc(cls, doc, **common)
        if not getattr(dialog, "character", None) and doc.get("character"):
            dialog.character = doc["character"]
        return dialog

    md.LLMDialog.from_doc = llm_from_doc
    md.MiniDialog._generate_llm_followup = _generate_llm_followup
    def _with_variables(original_handler):
        # nardial only fills %variables% in "say" lines, so a question like
        # "%user_trudy%, wat is jouw vraag?" was spoken with the placeholder in it.
        async def handler(self, move):
            if isinstance(move, dict) and isinstance(move.get("text"), str) and "%" in move["text"]:
                move = dict(move, text=_fill_variables(move["text"], self.user_model))
            return await original_handler(self, move)

        return handler

    md.MiniDialog.handle_move_ask_open = _with_variables(_with_followup_rag(md.MiniDialog.handle_move_ask_open))
    yes_words = {"ja", "jaa", "jaaa", "jazeker", "jawel", "yes", "jep", "jup", "tuurlijk", "natuurlijk", "zeker",
                 "oke", "oké", "ok", "okay", "goed", "prima", "graag", "klopt"}
    no_words = {"nee", "neee", "no", "nope", "nooit", "neehoor"}
    filler_words = {"eh", "ehm", "uh", "uhm", "hoor", "wel", "hè", "he", "zeker", "ik", "wij", "we", "denk", "het"}

    def _quick_yes_no(heard):
        """A plain short 'ja'/'nee' needs no language model."""
        words = re.findall(r"\w+", heard.lower())
        if not words or len(words) > 4 or any(w not in yes_words | no_words | filler_words for w in words):
            return None
        has_yes, has_no = any(w in yes_words for w in words), any(w in no_words for w in words)
        return "yes" if has_yes and not has_no else "no" if has_no and not has_yes else None

    open_yes_no_prompt = (
        "Je bent {name}. Je stelde de kinderen (8 tot 12 jaar) net deze ja/nee-vraag: \"{question}\"\n"
        "Hun antwoord komt hieronder. Het komt via spraakherkenning binnen en kan fouten bevatten: ga uit van wat "
        "ze waarschijnlijk bedoelden.\n\n"
        "Schrijf precies twee regels:\n"
        "ANTWOORD: ja, nee of geen\n"
        "REACTIE: (een korte reactie, of niets)\n\n"
        "- ANTWOORD: 'ja' als hun antwoord op de vraag ja betekent (ook 'jazeker', 'tuurlijk', 'ik wel'), 'nee' als "
        "het nee betekent, 'geen' als er geen ja of nee in zit.\n"
        "- REACTIE: zeiden de kinderen meer dan alleen ja of nee (iets wat ze vertellen, vragen of bedenken), reageer "
        "daar dan op als {name}: vriendelijk, in 1 korte zin in simpele taal, zonder vraag. Noem kort wat ze "
        "vertelden. Beloof niets, en zeg niet of iets klopt of goed geraden is: dat moet het verhaal nog uitwijzen. "
        "Reageer niet op het ja of nee zelf, want dat doet het verhaal hierna. Zeiden ze alleen ja of nee, of iets "
        "wat je niet verstaat, laat de reactie dan leeg."
    )

    def _with_open_answer(original_handler):
        # A yes/no question with "open_answer": true is asked as an open question. Children often say
        # more than ja or nee ("ja, ik heb ook een broertje!"); the character first reacts to that
        # (language model), then the story follows the ja/nee branch. No ja or nee in the answer: "no".
        async def handler(self, move):
            if not (isinstance(move, dict) and move.get("open_answer")):
                return await original_handler(self, move)
            from nardial.moves import MOVE_ANSWER_YESNO, MOVE_ASK_YESNO

            agent = self.conversation_agent
            voice_settings = self._get_voice_settings(move)
            question = move.get("text", "")
            await agent.say(question, voice_settings=voice_settings)
            self._record_robot(MOVE_ASK_YESNO, question)
            # Tell nardial (0.4.4) a ja/nee answer is expected: its keyword shortcut then stops listening
            # as soon as a short "ja" / "nee hoor" is heard, instead of waiting out the whole listen window.
            # Answers of more than 3 words are heard in full. 0.6 s instead of 0.3 s: a child who goes on
            # after "ja" ("ja, mijn oma...") is not cut off straight away.
            orchestrator = agent.orchestrator
            listen_kwargs = {}
            if hasattr(orchestrator.interaction_conf, "get_yesno_keywords"):
                listen_kwargs = dict(listen_type="ask_yesno", keywords=orchestrator.interaction_conf.get_yesno_keywords(),
                                     listen_settings={"keyword_confirm_delay": 0.6, **(move.get("listen_settings") or {})})
            result = await orchestrator.listen(context={"answer_yesno": 1}, **listen_kwargs)
            heard = (result.transcript or "").strip()
            self._record_user(MOVE_ANSWER_YESNO, heard)

            answer, reaction = _quick_yes_no(heard), ""
            method = "words" if answer else None
            if answer is None and len(heard.split()) <= 3:
                # the keyword shortcut matched: nardial gives the answer as the intent
                from nardial.providers.nlu import INTENT_YESNO_NO, INTENT_YESNO_YES

                answer = {INTENT_YESNO_YES: "yes", INTENT_YESNO_NO: "no"}.get(getattr(result, "intent", None))
                method = "keyword" if answer else None
            if answer is None and heard:
                method = "language_model"
                character = move.get("character") or "robin"
                prompt = open_yes_no_prompt.format(name=_speaker({"role": "robot", "character": character}),
                                                   question=question) + "\n" + pronoun_rule
                reply = await _while_thinking(agent, voice_settings, agent.ask_llm(
                    user_prompt=heard, context_messages=[], system_prompt=prompt))
                found = re.search(r"ANTWOORD:\s*(ja|nee|geen)", reply or "", re.IGNORECASE)
                answer = {"ja": "yes", "nee": "no"}.get(found.group(1).lower() if found else "", None)
                said = re.search(r"REACTIE:\s*(.*)", reply or "", re.IGNORECASE | re.DOTALL)
                reaction = _limit_questions(_strip_speaker_labels(said.group(1).strip()), 0) if said else ""
                if reaction.strip("().- ").lower() in ("", "niets", "leeg", "geen"):
                    reaction = ""
            if answer is None:  # no ja or nee in the answer (or nothing heard): the story takes the no branch
                method = "default" if heard else "no_answer"
            answer = answer or "no"
            print(f"[JA/NEE] heard {heard!r} -> {answer}" + (f", reaction: {reaction!r}" if reaction else ""), flush=True)
            try:
                import session_log

                session_log.log("yesno", heard=heard, answer=answer, method=method, reaction=reaction or None)
            except Exception:
                pass
            if reaction:
                await agent.say(reaction, voice_settings=voice_settings)
                self._record_robot(md.MOVE_LLM_FOLLOWUP, reaction)
            if move.get("set_variable"):
                self.user_model[move["set_variable"]] = answer
            return answer

        return handler

    md.MiniDialog.handle_move_ask_yesno = _with_variables(_with_open_answer(
        _with_followup_rag(md.MiniDialog.handle_move_ask_yesno)))
    md.MiniDialog.handle_move_ask_options = _with_variables(md.MiniDialog.handle_move_ask_options)


def _install_listen_timeout_patch() -> None:
    """
    Give children NAO_LISTEN_TIMEOUT_SEC seconds (default 12) to answer every question.

    nardial hardcodes a 10 second listen window for scripted questions, and LLM exchanges with
    a scene `duration` listened for the whole remaining scene time. Both now use this one window.
    A caller can still pass a shorter timeout explicitly.
    """
    try:
        from nardial.interaction_orchestrator import InteractionOrchestrator
    except Exception:
        return

    original_listen = InteractionOrchestrator.listen

    def _listen_timeout_sec() -> float:
        # Read at call time: the episode scripts load conf/.env after applying the patches.
        try:
            return float(os.getenv("NAO_LISTEN_TIMEOUT_SEC", "12"))
        except Exception:
            return 12.0

    async def listen(self, context=None, timeout=None, **kwargs):
        # **kwargs: nardial 0.4.4+ also passes listen_type, keywords and listen_settings.
        window = _listen_timeout_sec()
        timeout = window if timeout is None else min(float(timeout), window)
        return await original_listen(self, context=context, timeout=timeout, **kwargs)

    InteractionOrchestrator.listen = listen


def _install_session_controls_patch() -> None:
    """
    Keyboard controls during a session (nardial 0.4 `InteractionConfig.controls`), for every runner:
    - P: pause / resume. A sentence that is cut off is spoken again from the start after resuming;
      a listen stops, and what was heard so far is still used.
    - S: stop listening now (the child is done, or nobody answers).
    The keys work globally (pynput), the console window does not need focus. Space (and S) in the
    console still skip a discussion/writing pause (_install_skippable_waits_patch).
    Change the keys with PAUSE_KEYS / SKIP_LISTEN_KEYS (comma-separated), or switch the controls off
    with SESSION_CONTROLS=0 (Episode_laptop.py --typing does this: typed answers would trigger them).
    The listen window is NAO_LISTEN_TIMEOUT_SEC (default 12), also set as nardial's listen_timeout.
    """
    try:
        from nardial.interaction_orchestrator import InteractionConfig
    except Exception:
        return
    original_init = InteractionConfig.__init__

    def _keys(name, default):
        return [k.strip().lower() for k in os.getenv(name, default).split(",") if k.strip()]

    def __init__(self, *args, controls=None, listen_timeout=None, **kwargs):
        if controls is None and os.getenv("SESSION_CONTROLS", "1").strip().lower() not in {"0", "false", "no", "n"}:
            controls = {"toggle_pause": _keys("PAUSE_KEYS", "p"), "skip_listen": _keys("SKIP_LISTEN_KEYS", "s")}
        if listen_timeout is None:
            try:
                listen_timeout = float(os.getenv("NAO_LISTEN_TIMEOUT_SEC", "12"))
            except ValueError:
                listen_timeout = 12.0
        original_init(self, *args, controls=controls, listen_timeout=listen_timeout, **kwargs)
        if controls:
            print("[CONTROLS] {} = pause/resume, {} = stop listening; space or S in this window skips a pause".format(
                "/".join(k.upper() for k in controls.get("toggle_pause", [])),
                "/".join(k.upper() for k in controls.get("skip_listen", []))), flush=True)

    InteractionConfig.__init__ = __init__


def _make_beep(freq_hz: float = 880.0, duration_sec: float = 0.15, sample_rate: int = 16000) -> bytes:
    """Short sine beep as 16-bit mono PCM, with a fade in/out so it does not click."""
    import math
    import struct

    n = int(sample_rate * duration_sec)
    fade = int(sample_rate * 0.01)
    samples = []
    for i in range(n):
        envelope = min(1.0, i / fade, (n - 1 - i) / fade)
        samples.append(int(0.5 * 32767 * envelope * math.sin(2 * math.pi * freq_hz * i / sample_rate)))
    return struct.pack("<{}h".format(n), *samples)


def _install_listen_beep_patch() -> None:
    """
    Play a short beep on the NAO right before it starts listening, next to the green eyes,
    so children hear that it is their turn. Disable with LISTEN_BEEP=0 in conf/.env.
    """
    try:
        from nardial.providers.device.nao import NaoAdapter
    except Exception:
        return

    original_signal = NaoAdapter.signal_listening
    sample_rate = 16000
    beep = _make_beep(sample_rate=sample_rate)

    def signal_listening(self, start: bool = True) -> None:
        # Beep before the eyes turn green: the speaker request blocks until the beep has played,
        # so the microphone does not pick it up as the child's answer.
        if start and os.getenv("LISTEN_BEEP", "1").strip().lower() in {"1", "true", "yes", "y"}:
            try:
                self.play_audio_bytes(beep, sample_rate)
            except Exception as exc:
                if self._logger:
                    self._logger.error("Listen beep failed: {}".format(exc))
        original_signal(self, start)

    NaoAdapter.signal_listening = signal_listening


def _voice_id_to_character() -> dict:
    """Map each ElevenLabs voice id to its character name, from all episode dialog files."""
    import json

    mapping = {}
    for path in sorted((Path(__file__).resolve().parent / "RobotDetective_Narrative_Jsons").glob("*.json")):
        try:
            dialogs = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for dialog in dialogs if isinstance(dialogs, list) else []:
            for name, definition in (dialog.get("characters") or {}).items():
                voice_id = ((definition or {}).get("voice_settings") or {}).get("voice_id")
                if voice_id:
                    mapping.setdefault(voice_id, name)
    return mapping


def _install_character_style_patch() -> None:
    """
    Give each character on the NAO their own eye colour and gestures (see character_styles.py),
    so children can see who is talking. The speaker is recognised by the voice used for the line.
    Disable with CHARACTER_STYLES=0 in conf/.env.
    """
    try:
        import random

        from nardial.interaction_orchestrator import InteractionOrchestrator
        from nardial.providers.device.nao import NaoAdapter

        from character_styles import CHARACTER_STYLES, DEFAULT_CHARACTER
    except Exception:
        return

    voice_to_character = _voice_id_to_character()
    original_say = InteractionOrchestrator.say
    original_speaking_animation = NaoAdapter.play_speaking_animation

    def _enabled() -> bool:
        return os.getenv("CHARACTER_STYLES", "1").strip().lower() in {"1", "true", "yes", "y"}

    async def say(self, text, *args, voice_settings=None, **kwargs):
        if _enabled() and isinstance(self.device, NaoAdapter):
            voice_id = (voice_settings or {}).get("voice_id")
            character = voice_to_character.get(voice_id, DEFAULT_CHARACTER) if voice_id else DEFAULT_CHARACTER
            style = CHARACTER_STYLES.get(character)
            self.device._character_style = style
            if style and style.get("eyes"):
                try:
                    self.device.set_leds(*style["eyes"])
                except Exception as exc:
                    self.logger.error("Setting eye colour for {} failed: {}".format(character, exc))
        return await original_say(self, text, *args, voice_settings=voice_settings, **kwargs)

    def play_speaking_animation(self, style) -> None:
        gestures = (getattr(self, "_character_style", None) or {}).get("gestures")
        if not gestures:
            return original_speaking_animation(self, style)
        self.play_animation(random.choice(gestures), run_async=True)

    InteractionOrchestrator.say = say
    NaoAdapter.play_speaking_animation = play_speaking_animation


def _install_pause_patch() -> None:
    """
    Short pauses so children can follow the conversation:
    - SPEAKER_CHANGE_PAUSE_SEC (default 0.6) before a line when a different character starts talking;
    - PRE_LISTEN_PAUSE_SEC (default 0.5) after a question, before the beep and listening start.
    Only pauses where it helps, so the episodes do not get much longer. Set either to 0 to disable.
    """
    try:
        import asyncio

        from nardial.interaction_orchestrator import InteractionOrchestrator
    except Exception:
        return

    voice_to_character = _voice_id_to_character()
    original_say = InteractionOrchestrator.say
    original_listen = InteractionOrchestrator.listen

    def _seconds(name: str, default: str) -> float:
        # Read at call time: the episode scripts load conf/.env after applying the patches.
        try:
            return max(0.0, float(os.getenv(name, default)))
        except Exception:
            return float(default)

    async def say(self, text, *args, voice_settings=None, **kwargs):
        voice_id = (voice_settings or {}).get("voice_id")
        # Lines without their own voice use the default voice, which is Robin's.
        speaker = voice_to_character.get(voice_id, "robin") if voice_id else "robin"
        previous = getattr(self, "_last_speaker", None)
        if previous is not None and previous != speaker:
            await asyncio.sleep(_seconds("SPEAKER_CHANGE_PAUSE_SEC", "0.6"))
        self._last_speaker = speaker
        return await original_say(self, text, *args, voice_settings=voice_settings, **kwargs)

    async def listen(self, *args, **kwargs):
        await asyncio.sleep(_seconds("PRE_LISTEN_PAUSE_SEC", "0.5"))
        return await original_listen(self, *args, **kwargs)

    InteractionOrchestrator.say = say
    InteractionOrchestrator.listen = listen


def _install_ask_character_voice_patch() -> None:
    """
    Let question moves (ask_open, ask_yesno, ask_options) speak in their character's voice.

    nardial drops the "character" field when it turns these moves into objects, so every question
    was asked in the default (Robin) voice, even when Stoep Tegel or a resident asks it.
    """
    try:
        from nardial.moves import MoveAskOpen, MoveAskOptions, MoveAskYesNo
    except Exception:
        return

    def _keep_character(move_class) -> None:
        original_from_dict = move_class.from_dict.__func__

        @classmethod
        def from_dict(cls, data: dict):
            move = original_from_dict(cls, data)
            if isinstance(data, dict) and data.get("character") and not getattr(move, "character", None):
                move.character = data["character"]
            return move

        move_class.from_dict = from_dict

    for move_class in (MoveAskOpen, MoveAskYesNo, MoveAskOptions):
        _keep_character(move_class)


def _character_volume(voice_id) -> float:
    """The "volume" from character_styles.py for the character with this voice (1.0 if not set)."""
    global _voice_to_character_cache
    try:
        from character_styles import CHARACTER_STYLES, DEFAULT_CHARACTER

        if _voice_to_character_cache is None:
            _voice_to_character_cache = _voice_id_to_character()
        character = _voice_to_character_cache.get(voice_id, DEFAULT_CHARACTER)
        return float((CHARACTER_STYLES.get(character) or {}).get("volume", 1.0))
    except Exception:
        return 1.0


def _apply_volume(audio: bytes, volume: float) -> bytes:
    """Scale 16-bit PCM audio by `volume`, but never so far that the loudest sample would clip."""
    if volume == 1.0 or not audio:
        return audio
    import numpy as np

    samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32)
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    if peak > 0:
        volume = min(volume, 32000.0 / peak)
    return np.clip(samples * volume, -32768, 32767).astype(np.int16).tobytes()


def _install_tts_prefetch_patch() -> None:
    """
    Generate the next piece of a line with ElevenLabs while the current piece is playing.

    nardial splits longer lines into pieces of ~80 characters and only requested the next piece after
    the previous one had finished playing, so every piece added a silent gap (~0.7 s) mid-answer.
    """
    try:
        from concurrent.futures import ThreadPoolExecutor

        from pronunciations import respell
        from nardial.providers.tts.elevenlabs import (
            ElevenLabsTTSProvider,
            GetElevenLabsSpeechRequest,
            _amplify_audio,
            _read_wav_bytes,
        )
    except Exception:
        return

    def speak(self, text: str, amplified: bool = False, always_regenerate: bool = False,
              chunk_audio: bool = True, voice_settings=None, **kwargs) -> None:
        voice_settings = self._validate_and_normalize_voice_settings(voice_settings)
        voice_id = voice_settings.get("voice_id", self._conf.voice_id)
        speaking_rate = voice_settings.get("speaking_rate", self._conf.speaking_rate)
        model_id = voice_settings.get("model_id", self._conf.model_id)
        chunks = [text] if (not chunk_audio or model_id == "eleven_v3") else self._split_text(text)

        def fetch(chunk: str):
            """Return (audio, sample_rate), from the cache or freshly generated (and then cached)."""
            # nardial sent ElevenLabs the cache-normalised text: lower case and without any
            # punctuation. In streaming (ws) mode ElevenLabs then sometimes dropped the last words
            # of a line, and intonation was flat. Send the line as written, ending in a full stop.
            spoken_text = " ".join(chunk.split())
            if spoken_text and spoken_text[-1].isalnum():
                spoken_text += "."
            spoken_text = respell(spoken_text)  # pronunciations.py: words ElevenLabs stresses wrongly
            tts_key = self._tts_cacher.make_tts_key({
                "text": spoken_text,
                "text_format": "punctuated-v1",  # new key: old clips made without punctuation are not reused
                "tts_service": "ELEVENLABS",
                "speaking_rate": speaking_rate,
                "voice_id": voice_id,
                "model_id": model_id,
            })
            if not always_regenerate:
                cached_path = self._tts_cacher.load_audio_file(tts_key)
                if cached_path:
                    return _read_wav_bytes(cached_path)
            req_kwargs = {"text": spoken_text}
            if voice_id is not None:
                req_kwargs["voice_id"] = voice_id
            if speaking_rate is not None:
                req_kwargs["speaking_rate"] = speaking_rate
            if model_id is not None:
                req_kwargs["model_id"] = model_id
            with self._request_lock:
                reply = self._tts.request(GetElevenLabsSpeechRequest(**req_kwargs))
            if reply is None or not reply.waveform:
                return None, None
            self._tts_cacher.save_audio_file(tts_key, reply.waveform, reply.sample_rate)
            return reply.waveform, reply.sample_rate

        if not chunks:
            return
        # Every line gets a number; cancel() (a pause, nardial 0.4 controls) stops the lines up to now
        # before their next piece. The line is spoken again from the start after resuming.
        self._speak_number = line = getattr(self, "_speak_number", 0) + 1
        volume = _character_volume(voice_id)
        with ThreadPoolExecutor(max_workers=1) as pool:
            upcoming = pool.submit(fetch, chunks[0])
            for i in range(len(chunks)):
                audio, sample_rate = upcoming.result()
                if getattr(self, "_cancelled_up_to", 0) >= line:
                    return
                if i + 1 < len(chunks):
                    upcoming = pool.submit(fetch, chunks[i + 1])
                if audio:
                    audio = _amplify_audio(audio) if amplified else _apply_volume(audio, volume)
                    self._device.play_audio_bytes(audio, sample_rate)

    def cancel(self) -> None:
        self._cancelled_up_to = getattr(self, "_speak_number", 0)

    ElevenLabsTTSProvider.speak = speak
    ElevenLabsTTSProvider.cancel = cancel


def _install_empty_tts_chunk_patch() -> None:
    """
    Never send empty text to ElevenLabs.

    nardial splits each line into sentence chunks and strips punctuation before synthesis, so a
    stray ' .' or '...' at the end of a line becomes an empty request. The ElevenLabs service
    never answers that request, and the robot hangs forever mid-scene.
    """
    try:
        from nardial.providers.tts.cacher import TTSCacher
        from nardial.providers.tts.elevenlabs import ElevenLabsTTSProvider
    except Exception:
        return

    original_split = ElevenLabsTTSProvider._split_text
    original_speak = ElevenLabsTTSProvider.speak

    def _normalize_for_check(chunk: str) -> str:
        return TTSCacher.normalize_text(chunk)

    def _split_text(text: str, *args, **kwargs) -> list[str]:
        return [c for c in original_split(text, *args, **kwargs) if _normalize_for_check(c)]

    def speak(self, text: str, *args, **kwargs):
        if not _normalize_for_check(text or ""):
            return None
        return original_speak(self, text, *args, **kwargs)

    ElevenLabsTTSProvider._split_text = staticmethod(_split_text)
    ElevenLabsTTSProvider.speak = speak


def apply_datastore_service_patches() -> None:
    """Patches for the separate `run-redis` datastore service process (see run_datastore.py)."""
    _install_rag_timeout_and_fallback_patch()


def _install_skippable_waits_patch() -> None:
    """
    Debug: skip a pause (timed_wait: writing breaks, discussions, rebuses) by pressing S or the
    spacebar in the console window. Set SKIP_WAITS_KEY=0 in conf/.env to switch this off.
    """
    if os.getenv("SKIP_WAITS_KEY", "1").strip().lower() in {"0", "false", "no", "n"}:
        return
    try:
        import asyncio
        import msvcrt  # Windows console only
        from time import monotonic

        import nardial.mini_dialogs as md
        from nardial.moves import MOVE_TIMED_WAIT, MoveTimedWait
    except Exception:
        return

    async def handle_move_timed_wait(self, move):
        # A researcher block (session 0 demo): show what the researcher does now, with the children's names.
        note = move.get("researcher_note") if isinstance(move, dict) else None
        if note:
            import re as _re

            note = _re.sub(r"%(\w+)%", lambda m: str(self.user_model.get(m.group(1)) or m.group(0)), note)
            print("\n" + "=" * 78 + "\n[ONDERZOEKER] " + note + "\n" + "=" * 78, flush=True)
        move = MoveTimedWait.from_dict(move)
        duration = float(move.duration_seconds or 0)
        skipped = False
        started, paused = monotonic(), 0.0
        if duration > 0:
            print(f"\n[PAUSE] {duration:.0f} s. Press S or space in this window to skip.", flush=True)
            while msvcrt.kbhit():  # ignore keys pressed before the pause started
                msvcrt.getwch()
            end = monotonic() + duration
            control = getattr(getattr(self.conversation_agent, "orchestrator", None), "control", None)
            while (remaining := end - monotonic()) > 0:
                if msvcrt.kbhit() and msvcrt.getwch().lower() in ("s", " "):
                    skipped = True
                    print("[PAUSE] Skipped.", flush=True)
                    break
                step = min(0.1, remaining)
                await asyncio.sleep(step)
                if control is not None and control.paused:  # session paused (P): the clock stands still
                    end += step
                    paused += step
        # waited/skipped/paused: for the session log (how long a discussion really lasted).
        self._record_system(
            MOVE_TIMED_WAIT,
            f"Skipped a {duration:.0f} second pause" if skipped else f"Waited {move.duration_seconds} seconds",
            duration_seconds=move.duration_seconds,
            waited_seconds=round(monotonic() - started - paused, 1),
            paused_seconds=round(paused, 1),
            skipped=skipped,
        )

    md.MiniDialog.handle_move_timed_wait = handle_move_timed_wait


def _install_connector_timing_patch() -> None:
    """
    Startup timing: every SIC connection (TTS, microphone, Dialogflow, robot parts, ...) that takes
    longer than 1.5 s to start is written to logs/startup_times.log, so a slow start can be traced
    to one service.
    """
    try:
        import time

        from sic_framework.core.connector import SICConnector
    except Exception:
        return
    original_init = SICConnector.__init__

    def __init__(self, *args, **kwargs):
        started = time.monotonic()
        try:
            return original_init(self, *args, **kwargs)
        finally:
            took = time.monotonic() - started
            if took > 1.5:
                try:
                    from start_gate import log_startup

                    log_startup(f"started {type(self).__name__} in {took:.0f} s")
                except Exception:
                    pass

    SICConnector.__init__ = __init__

    # The steps around the connections (each provider as a whole), same rule: > 1.5 s is logged.
    def timed(cls, label):
        original = cls.__init__

        def init(self, *args, **kwargs):
            started = time.monotonic()
            try:
                return original(self, *args, **kwargs)
            finally:
                took = time.monotonic() - started
                if took > 1.5:
                    try:
                        from start_gate import log_startup

                        log_startup(f"created {label} in {took:.0f} s")
                    except Exception:
                        pass

        cls.__init__ = init

    for module, name, label in [
        ("nardial.providers.tts.elevenlabs", "ElevenLabsTTSProvider", "TTS provider"),
        ("nardial.providers.nlu.dialogflow", "DialogflowNLUProvider", "Dialogflow provider (with mic)"),
        ("sic_framework.devices.desktop", "Desktop", "laptop device"),
        ("nardial.providers.vector_store.redis_store", "RedisVectorStoreProvider", "knowledge search"),
        ("nardial.providers.llm.openai_gpt", "OpenAIGPTProvider", "GPT provider"),
        ("nardial.conversation_agent", "ConversationAgent", "conversation agent"),
    ]:
        try:
            import importlib

            timed(getattr(importlib.import_module(module), name), label)
        except Exception:
            pass


def _install_session_setup_patch() -> None:
    """
    Apply the launcher's choices (utils/session_setup.py) to every runner:
    - START_SCENE: start at that scene; earlier scenes are left out of the agenda AND of the loaded
      dialogs (nardial skips a scene while an earlier scene of the same thread has not run yet);
    - PARTICIPANT_NAMES_FILE + PARTICIPANT_NAMES_EPISODE: the children's names saved there override
      the names in the runner.
    """
    try:
        import json
        import tempfile

        from nardial.session_manager import SessionManager
    except Exception:
        return

    original_init = SessionManager.__init__
    original_run = SessionManager.run

    def reset_participant(participant_id):
        """Forget which scenes this participant already did. nardial keeps the completed scenes (in
        participants/<id>.json and in Redis) and skips them in the next run: a test run that reached
        the end made the next run stop after the last interview. Only the robot runners of episodes 0
        and 1 reset this themselves; now every runner does. Keep it with RESET_PARTICIPANT_STATE=0."""
        if participant_id is None or os.getenv("RESET_PARTICIPANT_STATE", "1").strip().lower() not in {"1", "true", "yes", "y"}:
            return
        # Archive, never delete: a restart under the same number would otherwise wipe a session that was
        # completed and saved (participants/archive/<id>_<time>.json).
        import datetime

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        for path in {Path.cwd() / "participants" / f"{participant_id}.json",
                     Path(__file__).resolve().parent / "participants" / f"{participant_id}.json"}:
            try:
                if path.exists():
                    archive = path.parent / "archive"
                    archive.mkdir(exist_ok=True)
                    path.rename(archive / f"{participant_id}_{stamp}.json")
                    print(f"[RESET] Earlier saved session of participant {participant_id} moved to "
                          f"{archive.name}/{participant_id}_{stamp}.json", flush=True)
            except Exception as exc:
                print(f"[RESET] Could not archive {path}: {exc}", flush=True)
        try:
            from nardial.user_model import UserModel

            UserModel(participant_id=participant_id).clear_remote()
            print(f"[RESET] Fresh start for participant {participant_id} (no scenes marked as done)", flush=True)
        except Exception as exc:
            print(f"[RESET] Could not clear the saved progress of participant {participant_id}: {exc}", flush=True)

    def __init__(self, session_agenda, agent, dialog_json_path, participant_id=None, **kwargs):
        reset_participant(participant_id)
        start = os.getenv("START_SCENE", "").strip()
        if start and start in session_agenda:
            session_agenda = session_agenda[session_agenda.index(start):]
            try:
                dialogs = json.loads(Path(dialog_json_path).read_text(encoding="utf-8"))
                keep = [d for d in dialogs if d.get("id") in set(session_agenda)]
                with tempfile.NamedTemporaryFile("w", suffix="_from_scene.json", delete=False, encoding="utf-8") as f:
                    json.dump(keep, f, ensure_ascii=False, indent=2)
                dialog_json_path = f.name
                print(f"[START] Starting at scene {start} ({len(session_agenda)} scenes)", flush=True)
            except Exception as exc:
                print(f"[START] Could not start at scene {start}: {exc}", flush=True)
        elif start:
            print(f"[START] Scene {start} is not in this episode's agenda; starting from the beginning", flush=True)
        original_init(self, session_agenda, agent, dialog_json_path, participant_id=participant_id, **kwargs)

    def run(self):
        path = os.getenv("PARTICIPANT_NAMES_FILE", "").strip()
        episode = os.getenv("PARTICIPANT_NAMES_EPISODE", "").strip()
        if path and episode:
            try:
                names = json.loads(Path(path).read_text(encoding="utf-8-sig")).get(episode, {})  # -sig: Notepad BOM
                if names:
                    self.conversation_state.user_model.update(names)
                    print("[START] Names: " + ", ".join(f"{v}={n}" for v, n in names.items()), flush=True)
            except FileNotFoundError:
                pass
            except Exception as exc:
                print(f"[START] Could not read the names in {path}: {exc}", flush=True)
        return original_run(self)

    SessionManager.__init__ = __init__
    SessionManager.run = run


def _install_nonblocking_animation_patch() -> None:
    """
    Never wait for the robot to confirm an animation.

    nardial waits for the NAO's reply to an animation request. When the robot does not know the
    animation (e.g. "animations/Stand/Waiting/Waiting_1"), it raises an error and never replies,
    so the episode hung forever. Now the request is sent without waiting; a failing animation only
    shows an error in the log and the episode continues.
    """
    try:
        from nardial.providers.device.nao import NaoAdapter
        from sic_framework.devices.common_naoqi.naoqi_motion import NaoqiAnimationRequest
    except Exception:
        return

    def play_animation(self, animation_name, run_async=False):
        if animation_name == DANCE_ANIMATION:
            _start_dance(self)
            return
        try:
            self._device.motion.request(NaoqiAnimationRequest(animation_name), block=False)
        except Exception as exc:
            if self._logger is not None:
                self._logger.error(f"Failed to play animation: {animation_name}", exc_info=exc)

    def _start_dance(adapter):
        """Robin dances: cheerful NAO animations one after another, in the background, so the music
        (the next move in the dialog) plays at the same time. Only animations nardial already uses
        on the NAO, so all of them exist on the robot."""
        import threading
        import time

        seconds = float(os.getenv("DANCE_SECONDS", "22"))

        def dance():
            end = time.monotonic() + seconds
            i = 0
            while time.monotonic() < end:
                name = DANCE_MOVES[i % len(DANCE_MOVES)]
                i += 1
                try:
                    # one move at a time; a short timeout, so a failing move cannot stop the dance
                    adapter._device.motion.request(NaoqiAnimationRequest(name), block=True, timeout=8)
                except Exception as exc:
                    if adapter._logger is not None:
                        adapter._logger.warning(f"Dance move failed: {name} ({exc})")

        threading.Thread(target=dance, daemon=True, name="robin-dance").start()

    NaoAdapter.play_animation = play_animation


# In a dialog: {"type": "animation", "animation_name": "robin_dance"} right before the music.
DANCE_ANIMATION = "robin_dance"
DANCE_MOVES = [
    "animations/Stand/Emotions/Positive/Happy_4",
    "animations/Stand/Gestures/Enthusiastic_4",
    "animations/Stand/Gestures/ShowSky_5",
    "animations/Stand/Gestures/Everything_3",
    "animations/Stand/Gestures/ShowSky_8",
    "animations/Stand/Gestures/Far_2",
    "animations/Stand/Gestures/ShowSky_1",
    "animations/Stand/Gestures/Everything_4",
    "animations/Stand/Gestures/Yes_2",
    "animations/Stand/Gestures/ShowSky_7",
]


def _env_on(name: str, default: str = "1") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "y", "on"}


def _install_listen_features_patch() -> None:
    """
    nardial 0.4.4 listen features, switched on for every episode (no episode script needs to change):

    - Keyword shortcut: stop listening as soon as a short expected answer is recognised (a clear "ja"
      or "nee", or an ask_options option). Off with KEYWORD_SHORTCUT=0 in conf/.env. Questions with
      "open_answer": true still listen for the whole answer (see _with_open_answer).
    - VAD endpointing: stop listening VAD_SILENCE_DELAY seconds (default 0.8) after a child has spoken
      and then gone quiet, instead of waiting for Dialogflow or the time limit. Uses a voice detector
      (SIC Voice Detection service, `run-voice-detection`) on the same microphone as Dialogflow.
      Off with VAD_ENDPOINTING=0. If the detector cannot be started (nardial[vad] not installed, or
      the service not running), the episode continues without it.

    With nardial older than 0.4.4 this patch does nothing.
    """
    try:
        from nardial.conversation_agent import ConversationAgent
        from nardial.interaction_orchestrator import InteractionConfig
        from nardial.providers.nlu.dialogflow import DialogflowNLUProvider
        import nardial.listen_settings  # noqa: F401  (only in nardial 0.4.4+)
    except Exception:
        return

    # Remember the microphone Dialogflow listens to, so the voice detector can use the same one.
    original_nlu_init = DialogflowNLUProvider.__init__

    def nlu_init(self, conf, mic=None, *args, **kwargs):
        self._robot_detective_mic = mic
        original_nlu_init(self, conf, mic, *args, **kwargs)

    DialogflowNLUProvider.__init__ = nlu_init

    original_agent_init = ConversationAgent.__init__

    def agent_init(self, *args, **kwargs):
        config = kwargs.get("int_config")
        if config is None:
            config = kwargs["int_config"] = InteractionConfig()
        config.keyword_shortcut = _env_on("KEYWORD_SHORTCUT")
        print("[LISTEN] keyword shortcut (stop at a clear ja/nee): {}".format(
            "on" if config.keyword_shortcut else "off"), flush=True)

        nlu = kwargs.get("nlu_provider")
        mic = getattr(nlu, "_robot_detective_mic", None)
        if kwargs.get("vad_provider") is None and _env_on("VAD_ENDPOINTING") and mic is not None:
            try:
                from nardial.providers.vad.sic_voice_detection import SICVoiceDetectionProvider

                kwargs["vad_provider"] = SICVoiceDetectionProvider(mic=mic)
                config.vad_endpointing = True
                config.vad_silence_delay = float(os.getenv("VAD_SILENCE_DELAY", "0.8"))
                print("[LISTEN] voice detection on: stop listening {} s after a child goes quiet".format(
                    config.vad_silence_delay), flush=True)
            except Exception as exc:
                print("[LISTEN] voice detection NOT available, continuing without it ({}: {}). Install "
                      "nardial[vad] and start run-voice-detection to use it.".format(type(exc).__name__, exc),
                      flush=True)
        original_agent_init(self, *args, **kwargs)

    ConversationAgent.__init__ = agent_init


def apply_runtime_patches() -> None:
    _install_nardial_tts_manager_shim()
    _install_rag_timeout_and_fallback_patch()
    _install_connector_rag_timeout_patch()
    _install_vector_store_quality_patch()
    _install_llm_memory_patch()
    # Before the empty-chunk patch, so that patch still guards this faster speak().
    _install_tts_prefetch_patch()
    _install_empty_tts_chunk_patch()
    _install_skippable_waits_patch()
    _install_nonblocking_animation_patch()
    _install_session_setup_patch()
    _install_connector_timing_patch()
    _install_listen_timeout_patch()
    _install_listen_features_patch()  # nardial 0.4.4: keyword shortcut + voice detection
    _install_session_controls_patch()  # nardial 0.4 pause/skip keys (also stops listening on time)
    _install_listen_beep_patch()
    # Before the character style patch, so the eyes change colour first and the pause follows.
    _install_pause_patch()
    _install_character_style_patch()
    # Last: the research log wraps the patched behaviour (logs/sessions, see docs/session_log.md).
    try:
        import session_log

        session_log.install()
    except Exception as exc:
        print(f"[SESSION LOG] could not be installed: {exc}", flush=True)
    _install_ask_character_voice_patch()
