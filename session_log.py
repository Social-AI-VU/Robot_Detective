"""
Session log for research: one JSON line per event, one file per session.

    logs/sessions/p<participant>_ep<episode>_<version>_<YYYYmmdd-HHMMSS>.jsonl

Installed for every runner by runtime_patches.apply_runtime_patches() (switch off with SESSION_LOG=0 in
conf/.env). The structure is described in docs/session_log.md; utils/export_session_log.py turns the files
into CSV tables; utils/analyze_session_log.py adds the language-model coding afterwards
(clues per answer, summaries, question coding), so a session is never slowed down by it.

Every line has: t (clock time), s (seconds since the session started), event, scene, step, and the fields
of that event. Children's names never reach the file: every name from the launcher is replaced by its role
variable, e.g. "[user_yoyo]" or "[user_notulist_1]".
"""
from __future__ import annotations

import contextvars
import datetime
import json
import os
import re
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
LOG_DIR = REPO / "logs" / "sessions"
SCHEMA_VERSION = 1

# Which language-model call this is ("reply", "clue_check", ...); set by the caller, read by the llm_call event.
llm_purpose: contextvars.ContextVar[str | None] = contextvars.ContextVar("llm_purpose", default=None)

_lock = threading.Lock()
_state: dict = {
    "file": None, "t0": None, "user_model": None, "episode": None, "scene": None, "scene_t0": None,
    "scene_step": None, "step": None, "witness_intros": set(), "last_listen": None,
}
_moves: list = []  # the moves being executed now (a branch nests its moves)

TEXT_FIELDS = {"text", "heard", "question", "answer", "query", "reaction", "snippets", "before", "after", "error"}
NOT_UNDERSTOOD = re.compile(r"verstond (je|jullie|het) (helemaal |echt )?niet|niet (goed )?verstaan|"
                            r"hoorde (je |jullie )?niets|microfoons? (pikten|pikte)", re.IGNORECASE)


def enabled() -> bool:
    return os.getenv("SESSION_LOG", "1").strip().lower() not in {"0", "false", "no", "n", "off"}


# ---------------------------------------------------------------------------------------------- writing


def _names() -> dict[str, str]:
    """name -> role variable, for every child (and the teacher) whose name was entered in the launcher."""
    user_model = _state["user_model"] or {}
    names: dict[str, str] = {}
    for key, value in list(user_model.items()):
        if str(key).startswith("user_") and isinstance(value, str) and len(value.strip()) >= 2:
            # One name for two roles (a test run): keep both roles, e.g. [user_yoyo|user_notulist_1].
            name = value.strip()
            names[name] = f"{names[name]}|{key}" if name in names else str(key)
    return names


def pseudonymize(value):
    if isinstance(value, list):
        return [pseudonymize(v) for v in value]
    if not isinstance(value, str) or not value:
        return value
    for name, role in sorted(_names().items(), key=lambda item: -len(item[0])):
        value = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", f"[{role}]", value, flags=re.IGNORECASE)
    return value


def log(event: str, *, scene=None, step=None, **fields) -> None:
    """Write one event. Does nothing before the session started (or with SESSION_LOG=0)."""
    path = _state["file"]
    if path is None:
        return
    now = time.monotonic()
    entry = {
        "t": datetime.datetime.now().isoformat(timespec="milliseconds"),
        "s": round(now - _state["t0"], 2),
        "event": event,
        "scene": scene if scene is not None else _state["scene"],
        "step": step if step is not None else _state["step"],
    }
    for key, value in fields.items():
        entry[key] = pseudonymize(value) if key in TEXT_FIELDS else value
    try:
        with _lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except Exception as exc:
        print(f"[SESSION LOG] could not write {path}: {exc}", flush=True)


def seconds_since_start() -> float | None:
    return None if _state["t0"] is None else round(time.monotonic() - _state["t0"], 2)


def current() -> tuple[str | None, str | None]:
    """(scene, step) now: a background check logs its result later, under the scene it belongs to."""
    return _state["scene"], _state["step"]


# ---------------------------------------------------------------------------------------------- session


def start(user_model, agenda, participant=None) -> None:
    if not enabled():
        return
    agenda = [str(a) for a in (agenda or [])]
    match = next((re.match(r"Ep(\d+)_", a) for a in agenda if re.match(r"Ep(\d+)_", a)), None)
    episode = int(match.group(1)) if match else None
    version = os.getenv("EPISODE_VERSION", "").strip() or "onbekend"
    participant = str(participant or os.getenv("PARTICIPANT_ID", "") or "onbekend")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    _state.update(file=LOG_DIR / f"p{participant}_ep{episode}_{version}_{stamp}.jsonl", t0=time.monotonic(),
                  user_model=user_model, episode=episode, scene=None, step=None,
                  witness_intros={a.split("_RAG_")[0] for a in agenda if "_RAG_" in a})
    try:
        import importlib.metadata as metadata

        nardial_version = metadata.version("nardial")
    except Exception:
        nardial_version = None
    roles = sorted(k for k in (user_model or {}) if str(k).startswith("user_"))
    restore = _prepare_restore(participant, episode, version, agenda)
    log("session_start", schema=SCHEMA_VERSION, participant=participant, episode=episode, version=version,
        restored_from=restore["source"] if restore else None,
        language=os.getenv("EPISODE_LANGUAGE", "nl"), llm=os.getenv("LLM_NAME") or os.getenv("OPENAI_MODEL"),
        runner=os.getenv("RUNNER"), start_scene=os.getenv("START_SCENE") or None, nardial=nardial_version,
        listen_timeout_s=float(os.getenv("NAO_LISTEN_TIMEOUT_SEC", "12")),
        keyword_shortcut=os.getenv("KEYWORD_SHORTCUT", "1"), roles=roles, agenda=agenda)
    print(f"[SESSION LOG] {_state['file'].relative_to(REPO)}", flush=True)
    if restore:
        _apply_restore(restore)


# ---------------------------------------------------------------------------------------------- restart


DISPLAY_NAMES = {"robin": "Robin", "s_tegel": "Stoep Tegel", "kata": "DJ Kata", "eddy": "Professor Eddy"}


def _read_events(path: Path) -> list[dict]:
    events = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
    except Exception as exc:
        print(f"[RESTORE] could not read {path.name}: {exc}", flush=True)
    return events


def _previous_run(participant, episode, version) -> Path | None:
    """The most recent log of this participant, episode and version, started within RESTORE_HOURS (default 4)
    and not completed: the run this restart continues."""
    hours = float(os.getenv("RESTORE_HOURS", "4"))
    now = datetime.datetime.now()
    for path in sorted(LOG_DIR.glob(f"p{participant}_ep{episode}_{version}_*.jsonl"), reverse=True):
        if path == _state["file"] or path.stem.endswith("_replay"):
            continue
        events = _read_events(path)
        start_event = next((e for e in events if e.get("event") == "session_start"), None)
        if not start_event:
            continue
        started = datetime.datetime.fromisoformat(start_event["t"])
        if now - started > datetime.timedelta(hours=hours):
            return None  # older logs are older still
        end_event = next((e for e in events if e.get("event") == "session_end"), None)
        if end_event and end_event.get("completed", True) is not False:
            return None  # the last run of this group finished: nothing to continue
        return path
    return None


def _load_chain(path: Path, depth: int = 0) -> tuple[list[dict], dict[str, set]]:
    """The turns and clue counts of this log, and of the logs it continued (restart after restart)."""
    events = _read_events(path)
    turns, clues = [], {}
    start_event = next((e for e in events if e.get("event") == "session_start"), {})
    earlier = start_event.get("restored_from")
    if earlier and depth < 10 and (LOG_DIR / earlier).exists():
        turns, clues = _load_chain(LOG_DIR / earlier, depth + 1)
    for e in events:
        if e.get("event") == "robot_turn":
            turns.append({"role": "robot", "type": e.get("move") or "say", "text": e.get("text") or "",
                          "character": e.get("speaker"), "restored": True})
        elif e.get("event") == "child_turn":
            turns.append({"role": "user", "type": e.get("move") or "answer_open", "text": e.get("text") or "",
                          "restored": True})
        elif e.get("event") == "clue_count":
            clues.setdefault(e.get("character"), set()).update(e.get("found_so_far") or [])
    return turns, clues


def _identify(text: str) -> str:
    """'[user_yoyo]' -> the child's name again (the game needs the names; the log never has them)."""
    user_model = _state["user_model"] or {}

    def name(match):
        role = match.group(1).split("|")[0]
        return str(user_model.get(role) or match.group(0))

    return re.sub(r"\[(user_[\w|]+)\]", name, text or "")


def _prepare_restore(participant, episode, version, agenda) -> dict | None:
    """A restart from a later scene (START_SCENE) continues the stopped run of the same group: the characters
    remember what was said, and Stoep Tegel counts the clues found before the restart. Off: RESTORE_PREVIOUS=0."""
    if os.getenv("RESTORE_PREVIOUS", "1").strip().lower() in {"0", "false", "no", "n", "off"}:
        return None
    start_scene = os.getenv("START_SCENE", "").strip()
    if not start_scene or (agenda and start_scene != agenda[0]):
        return None  # started from the beginning: a fresh run, nothing to continue
    previous = _previous_run(participant, episode, version)
    if previous is None:
        return None
    turns, clues = _load_chain(previous)
    return {"source": previous.name, "turns": turns, "clues": clues}


def _apply_restore(restore: dict) -> None:
    for turn in restore["turns"]:
        turn["text"] = _identify(turn["text"])
    _state["restore_turns"] = restore["turns"]  # put into the game's memory when the first scene starts
    restored_clues = {}
    try:
        import clue_tracker

        for character, found in restore["clues"].items():
            if character and found:
                clue_tracker._found[character] = set(found)
                clue_tracker._met[character] = (_state["episode"], DISPLAY_NAMES.get(
                    character, character.replace("_", " ").title()))
                restored_clues[character] = sorted(found)
    except Exception as exc:
        print(f"[RESTORE] clue counts not restored: {exc}", flush=True)
    log("restored", source=restore["source"], turns=len(restore["turns"]), clues=restored_clues)
    print(f"[RESTORE] Continuing the stopped run {restore['source']}: {len(restore['turns'])} turns remembered, "
          f"clues found: {restored_clues or 'none'}. (A fresh start: RESTORE_PREVIOUS=0 in conf/.env, or start "
          f"from the first scene.)", flush=True)


def end(completed: bool = True, reason: str | None = None) -> None:
    """completed=False: the session was stopped (Ctrl+C, closing the window) or crashed before the last scene."""
    if _state["file"] is None:
        return
    _set_step(None)
    log("session_end", duration_s=seconds_since_start(), completed=completed,
        **({"reason": reason, "last_scene": _state.get("last_scene")} if not completed else {}))
    _state["file"] = None


# ---------------------------------------------------------------------------------------------- steps


def _scene_step(scene_id: str) -> str:
    """The step of the flow a scene belongs to (the measures are cut into these steps)."""
    sid = scene_id or ""
    if "Laatste_Vraag" in sid:
        return "last_question"
    if "Interview_Laatste" in sid or "RAG_Interview" in sid:
        return "interview"
    if "RAG_Chitchat" in sid:
        return "chitchat"
    if "After_Chitchat" in sid:
        return "pre_interview"
    if re.search(r"Interview_Afsluiten|After_Interview", sid):
        return "wrap_up"
    if "Ontknoping" in sid:
        return "conclusion"
    if sid in _state["witness_intros"]:
        return "introduction"
    return "story"


def _set_step(step) -> None:
    if step != _state["step"]:
        previous, _state["step"] = _state["step"], step
        if step is not None:
            log("step", previous=previous)


def _move_step(move) -> str | None:
    """A move that is its own step: a pause, the children's summary, their theory."""
    if not isinstance(move, dict):
        return None
    kind = move.get("type")
    if kind == "timed_wait" and float(move.get("duration") or 0) > 5:
        return "discussion" if _state["scene_step"] == "wrap_up" else "pause"
    if kind == "ask_llm":
        if move.get("include_episode_clues"):
            return "conclusion"
        if "wat ze allemaal ontdekt hebben" in (move.get("prompt") or ""):
            return "summary"
    if kind == "ask_open" and "theorie" in str(move.get("set_variable") or ""):
        return "conclusion"
    return None


def _expected_speaker(dialog, move) -> str:
    """Who is expected to answer: a role variable (user_yoyo), 'notulist' or 'group'."""
    prompt = getattr(dialog, "prompt", None) if not isinstance(move, dict) else None
    if prompt:  # an llm_based scene: the interviewer named in its prompt
        found = re.search(r"Detective %(user_\w+)%", prompt)
        return found.group(1) if found else "group"
    if _state["step"] == "summary":
        return "notulist"
    roles = set(re.findall(r"%(user_\w+)%", (move or {}).get("text") or "")) if isinstance(move, dict) else set()
    roles.discard("user_teacher")
    if roles and all(r.startswith("user_notulist") for r in roles):
        return "notulist"
    return roles.pop() if len(roles) == 1 else "group"


# ---------------------------------------------------------------------------------------------- hooks


def install() -> None:
    """Wrap nardial (after the other runtime patches, so these hooks see the final behaviour)."""
    if not enabled():
        return
    try:
        import nardial.mini_dialogs as md
        from nardial.controls import SessionControl
        from nardial.conversation_agent import ConversationAgent
        from nardial.interaction_orchestrator import InteractionOrchestrator
        from nardial.session_manager import SessionManager
    except Exception as exc:
        print(f"[SESSION LOG] not installed: {exc}", flush=True)
        return

    # --- session start/end
    original_session_run = SessionManager.run

    def session_run(self):
        # The names are added by the session setup patch inside the (wrapped) run, so start the log
        # with the live user model: names entered later are still pseudonymized.
        start(self.conversation_state.user_model, self.session_agenda, getattr(self, "participant_id", None))
        try:
            result = original_session_run(self)
        except BaseException as exc:  # Ctrl+C is a KeyboardInterrupt, not an Exception
            end(completed=False, reason="stopped (Ctrl+C)" if isinstance(exc, KeyboardInterrupt)
                else f"{type(exc).__name__}: {exc}")
            raise
        end(completed=True)
        return result

    SessionManager.run = session_run

    # --- scenes
    def scene_wrapper(original):
        async def run(self, agent, *args, **kwargs):
            scene_id = getattr(self, "dialog_id", None)
            if _state["scene"] == scene_id:  # a subclass calling the base run
                return await original(self, agent, *args, **kwargs)
            _state.update(scene=scene_id, scene_t0=time.monotonic(), scene_step=_scene_step(scene_id))
            _set_step(_state["scene_step"])
            log("scene_start", kind=type(self).__name__, character=getattr(self, "character", None),
                duration_limit_s=getattr(self, "duration", None), max_turns=getattr(self, "max_turns", None),
                rag=getattr(self, "rag_enabled", None), index=getattr(self, "index_name", None))
            error, interrupted = None, False
            _state["last_scene"] = scene_id
            restored = _state.pop("restore_turns", None)
            history = args[0] if args else kwargs.get("session_history")
            if restored and isinstance(history, list):
                history[:0] = restored  # the game's memory of the stopped run, before this run's own turns
            try:
                return await original(self, agent, *args, **kwargs)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                raise
            except BaseException:  # Ctrl+C: asyncio cancels the scene
                interrupted = True
                raise
            finally:
                log("scene_end", duration_s=round(time.monotonic() - _state["scene_t0"], 2),
                    **({"error": error} if error else {}), **({"interrupted": True} if interrupted else {}))
                _state["scene"] = None

        return run

    md.MiniDialog.run = scene_wrapper(md.MiniDialog.run)
    if "run" in md.LLMDialog.__dict__:
        md.LLMDialog.run = scene_wrapper(md.LLMDialog.run)

    # --- moves (the current move tells who speaks, who should answer, and special steps)
    original_dispatch = md.MiniDialog._dispatch_move

    async def dispatch(self, move):
        _moves.append(move)
        step = _move_step(move)
        if step:
            _set_step(step)
        try:
            return await original_dispatch(self, move)
        finally:
            _moves.pop()
            if step:
                _set_step(_state["scene_step"])

    md.MiniDialog._dispatch_move = dispatch

    def current_move():
        return _moves[-1] if _moves else None

    # --- turns
    original_robot, original_user, original_system = (
        md.MiniDialog._record_robot, md.MiniDialog._record_user, md.MiniDialog._record_system)

    def record_robot(self, type_name, text, **extra):
        original_robot(self, type_name, text, **extra)
        move = current_move()
        if type_name == "play":
            log("sound", file=extra.get("audio_file"))
            return
        if type_name in ("animation", "motion_sequence"):
            return
        character = ((move or {}).get("character") if isinstance(move, dict) else None) \
            or extra.get("character") or getattr(self, "character", None) or "robin"
        generated = type_name in ("ask_llm", "llm_followup")
        log("robot_turn", speaker=character, move=type_name, generated=generated, text=text,
            words=len(re.findall(r"\w+", text or "")), not_understood=bool(NOT_UNDERSTOOD.search(text or "")))

    def record_user(self, type_name, text, **extra):
        original_user(self, type_name, text, **extra)
        heard = text if isinstance(text, str) else ("" if text is None else str(text))
        listened = _state.pop("last_listen", None) or {}
        expected = _expected_speaker(self, current_move())
        log("child_turn", move=type_name, expected=expected, text=heard,
            words=len(re.findall(r"\w+", heard)), empty=not heard.strip(), **listened)

    def record_system(self, type_name, text, **extra):
        original_system(self, type_name, text, **extra)
        if type_name == "timed_wait":
            log("wait", planned_s=extra.get("duration_seconds"), waited_s=extra.get("waited_seconds"),
                skipped=extra.get("skipped"), paused_s=extra.get("paused_seconds"))

    md.MiniDialog._record_robot, md.MiniDialog._record_user, md.MiniDialog._record_system = (
        record_robot, record_user, record_system)

    # --- recognition confidence. Dialogflow sends two scores, nardial keeps neither (NLUResult.confidence
    # stays 0.0): the speech confidence of each final recognition result (how sure Google is of the words),
    # and the intent detection confidence of the query result (how well the words fit an intent).
    try:
        from nardial.providers.nlu.dialogflow import DialogflowNLUProvider

        original_on_dialog, original_nlu_listen = DialogflowNLUProvider._on_dialog, DialogflowNLUProvider.listen

        def on_dialog(self, message):
            try:
                result = message.response.recognition_result if message.response else None
                if result is not None and getattr(result, "is_final", False) and result.transcript:
                    self._rd_speech_conf.append(float(getattr(result, "confidence", 0) or 0))
            except Exception:
                pass
            return original_on_dialog(self, message)

        def nlu_listen(self, *args, **kwargs):
            self._rd_speech_conf = []
            connector = self._dialogflow
            if not getattr(connector, "_rd_wrapped", False):
                # The intent confidence is in the query result, which nardial's listen does not return:
                # read it from the reply of the Dialogflow service (built in that process, so here).
                original_request = connector.request

                def request(*r_args, **r_kwargs):
                    reply = original_request(*r_args, **r_kwargs)
                    try:
                        query = reply.response.query_result
                        _state["query_speech_conf"] = float(getattr(query, "speech_recognition_confidence", 0) or 0)
                        _state["intent_confidence"] = round(float(query.intent_detection_confidence), 3) \
                            if query.intent and query.intent.display_name else None
                    except Exception:
                        _state["intent_confidence"] = None
                    return reply

                connector.request, connector._rd_wrapped = request, True
            result = original_nlu_listen(self, *args, **kwargs)
            scores = [c for c in self._rd_speech_conf if c > 0] or [c for c in [_state.pop("query_speech_conf", 0)] if c > 0]
            _state["recognition"] = {
                "speech_confidence": round(sum(scores) / len(scores), 3) if scores else None,
                "speech_segments": len(self._rd_speech_conf),
            }
            return result

        DialogflowNLUProvider._on_dialog, DialogflowNLUProvider.listen = on_dialog, nlu_listen
        DialogflowNLUProvider._rd_speech_conf = []
    except Exception:
        pass

    # --- listening (merged into the next child_turn)
    original_listen = InteractionOrchestrator.listen

    async def listen(self, *args, **kwargs):
        started = time.monotonic()
        listen_start = seconds_since_start()
        _state["recognition"], _state["intent_confidence"], _state["query_speech_conf"] = {}, None, 0
        result = await original_listen(self, *args, **kwargs)
        recognition = _state.get("recognition") or {}
        _state["last_listen"] = {
            "listen_start_s": listen_start,
            "listen_s": round(time.monotonic() - started, 2),
            "listen_type": kwargs.get("listen_type"),
            "intent": getattr(result, "intent", None) or None,
            # null = Dialogflow gave no score (typed answers, nothing heard, or Google left it out)
            "speech_confidence": recognition.get("speech_confidence"),
            "speech_segments": recognition.get("speech_segments"),
            "intent_confidence": _state.get("intent_confidence"),
            "interrupted": bool(getattr(result, "interrupted", False)),
        }
        return result

    InteractionOrchestrator.listen = listen

    # --- language model calls
    original_ask_llm = ConversationAgent.ask_llm

    async def ask_llm(self, user_prompt, context_messages, system_prompt, rag_enabled=False, index_name=None,
                      **kwargs):
        started, error, reply = time.monotonic(), None, None
        try:
            reply = await original_ask_llm(self, user_prompt, context_messages, system_prompt,
                                           rag_enabled=rag_enabled, index_name=index_name, **kwargs)
            return reply
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            log("llm_call", purpose=llm_purpose.get() or "reply", latency_s=round(time.monotonic() - started, 2),
                ok=error is None and bool(reply), rag=bool(rag_enabled), index=index_name,
                reply_chars=len(reply or ""), **({"error": error} if error else {}))

    ConversationAgent.ask_llm = ask_llm

    # --- knowledge search: which fragments an answer was based on
    try:
        from nardial.providers.vector_store.redis_store import RedisVectorStoreProvider

        original_query = RedisVectorStoreProvider.query

        def query(self, text, index_name=None, k=5):
            started = time.monotonic()
            snippets = original_query(self, text, index_name=index_name, k=k)
            sources = [m.group(1) for m in (re.search(r"Source: (.+)", s or "") for s in snippets or []) if m]
            facts = [re.sub(r"^.*?Facts: ", "", s or "", flags=re.S)[:300] for s in snippets or []]
            log("rag", index=index_name or getattr(self, "_index_name", None), query=str(text or ""),
                latency_s=round(time.monotonic() - started, 2), sources=sources, snippets=facts)
            return snippets

        RedisVectorStoreProvider.query = query
    except Exception:
        pass

    # --- researcher keys (P pause / resume, S stop listening)
    for action in ("pause", "resume", "skip_listen"):
        original = getattr(SessionControl, action)

        def make(original, action):
            def handler(self, *args, **kwargs):
                log("control", action=action)
                return original(self, *args, **kwargs)

            return handler

        setattr(SessionControl, action, make(original, action))

    # --- cleaned-up language model replies (a copied speaker label)
    try:
        import runtime_patches

        original_strip = runtime_patches._strip_speaker_labels

        def strip(text):
            cleaned = original_strip(text)
            if (cleaned or "").strip() != (text or "").strip():
                log("cleanup", kind="speaker_label", before=text, after=cleaned)
            return cleaned

        runtime_patches._strip_speaker_labels = strip
    except Exception:
        pass

    print("[SESSION LOG] on (logs/sessions); SESSION_LOG=0 switches it off", flush=True)
