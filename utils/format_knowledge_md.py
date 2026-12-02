"""
Format the knowledge files (Detective_Data/Episode_<n>_Detective_Data/*/*.txt) as readable Markdown.

Only formatting is added (headings, bold labels, list markers, blank lines, a title); the words stay
exactly the same. The script checks that for every file and leaves a file alone if it would change
anything else. The files stay .txt, because the ingestion and the clue count (clue_tracker.py) read
.txt files.

    python utils/format_knowledge_md.py           # show what would change, write nothing
    python utils/format_knowledge_md.py --write   # format the files

Re-ingest afterwards (RAG_Vectors/RAG_Ingestion_Episode_<n>.py), so the knowledge base gets the new text.
"""
import re
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "Detective_Data"

SECTION = re.compile(
    r"^(personal history|personal relationships|interpersonal relationships|mystery knowle?d?ge?|mystery knowlegde"
    r"|conversation guidelines|clues|beschuldiging|wie woont waar\?|wat is er allemaal te vinden in de flat\?"
    r"|uiterlijken van de personages|voorbeeld van intro)(?:\s.*)?$", re.IGNORECASE)
SUBSECTION = re.compile(r"^ep\d+\s+mystery\s+knowle?d?ge?\b.*$", re.IGNORECASE)
CLUE = re.compile(r"^(clue\s*\d+\s*(?:\([^)]*\))?\s*:)\s*(.*)$", re.IGNORECASE)
LABEL = re.compile(r"^([A-Z][\w'’ &.-]{1,28}):\s+(\S.*)$")           # "Dak: Het observatorium"
NAME_DASH = re.compile(r"^([A-Z][\w'’ &.]{1,28}?)\s+-\s+(\S.*)$")     # "Hazel - gepensioneerde ..."
SPEAKERS = {"robin", "jennifer", "trudy", "eddy", "yoyo", "kata", "dj kata", "heike", "choukri", "shukri",
            "hazel", "toon", "rami", "leen", "stoep tegel", "s. tegel", "kinderen"}


def title_for(path: Path) -> str:
    if "algemene kennis" in path.stem.lower():
        return "De Smaragd – Algemene kennis"
    name = re.sub(r"^Ep\d+_", "", path.parent.name).replace("_", " ")
    return {"Dj Kata": "DJ Kata", "S Tegel": "Stoep Tegel"}.get(name, name)


def is_heading_line(line: str, next_line: str) -> bool:
    """A short line without end punctuation, followed by a longer paragraph (e.g. a name in the relationships)."""
    s = line.strip()
    return (0 < len(s) <= 32 and len(s.split()) <= 3 and not re.search(r"[.,;:!]$", s)
            and not s.startswith(("*", "-", "("))
            and len(next_line.strip()) > 60)


def to_markdown(text: str, title: str) -> str:
    lines = text.replace("﻿", "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = [f"# {title}", ""]
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        s = line.strip()
        nxt = next((l for l in lines[i + 1:] if l.strip()), "")
        if not s:
            if out and out[-1] != "":
                out.append("")
            continue
        if SECTION.match(s) and len(s) <= 60:
            out += ["", f"## {s}", ""]
        elif SUBSECTION.match(s):
            out += ["", f"### {s}", ""]
        elif CLUE.match(s):
            label, body = CLUE.match(s).groups()
            out.append(f"- **{label}** {body}".rstrip())
        elif re.match(r"^\*\s+", s):
            indent = "  " if len(line) - len(line.lstrip()) >= 2 else ""
            out.append(indent + "- " + re.sub(r"^\*\s+", "", s))
        elif LABEL.match(s) and LABEL.match(s).group(1).lower() not in SPEAKERS and len(s) <= 90:
            label, body = LABEL.match(s).groups()
            out.append(f"- **{label}:** {body}")
        elif NAME_DASH.match(s) and len(NAME_DASH.match(s).group(1)) <= 28:
            name, body = NAME_DASH.match(s).groups()
            out.append(f"- **{name}** - {body}")
        elif is_heading_line(s, nxt):
            out += ["", f"### {s}", ""]
        else:
            if out and out[-1] and not out[-1].startswith(("#", "- ", "  - ")):
                out.append("")  # one paragraph per line, as in the original
            out.append(s)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return re.sub(r"(\n- [^\n]*)\n\n(?=- |  - )", r"\1\n", text)  # keep list items together


def words(text: str) -> list[str]:
    """The words of a text without any formatting, to check that only formatting changed."""
    text = text.replace("﻿", "")
    text = re.sub(r"(?m)^\s*#+\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*]\s+", "", text)
    text = text.replace("**", "")
    return text.split()


def main() -> int:
    write = "--write" in sys.argv[1:]
    files = sorted(p for p in DATA_DIR.glob("Episode_*_Detective_[Dd]ata/*/*.txt"))
    changed = skipped = 0
    for path in files:
        original = path.read_bytes().decode("utf-8", errors="strict")
        if original.lstrip("﻿").startswith("# "):
            print(f"skip   {path.relative_to(DATA_DIR)} (already Markdown)")
            continue
        title = title_for(path)
        md = to_markdown(original, title)
        if words(md) != title.split() + words(original):
            skipped += 1
            print(f"CHECK  {path.relative_to(DATA_DIR)}: the words would change; left alone")
            continue
        changed += 1
        if write:
            path.write_text(md, encoding="utf-8", newline="\n")
        print(f"{'wrote ' if write else 'would '} {path.relative_to(DATA_DIR)}")
    print(f"\n{changed} file(s) {'formatted' if write else 'to format'}, {skipped} left alone"
          + ("" if write else "  (run with --write to apply)"))
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(main())
