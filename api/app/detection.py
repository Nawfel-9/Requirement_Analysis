"""Finds the requirements in the lines of a document, and sorts them.

The rules are in two files of the assets folder: id_patterns.yaml and automotive_types.yaml.
"""
import logging
import re
from collections.abc import Iterable
from functools import cache

import yaml

from . import llm_client
from .config import ASSETS, LEXICON_FILE

logger = logging.getLogger(__name__)

# In order: the strongest word of a text gives its priority.
PRIORITIES = [
    ("must", re.compile(r"\b(shall|must)\b", re.IGNORECASE)),
    ("should", re.compile(r"\b(should|recommended)\b", re.IGNORECASE)),
    ("may", re.compile(r"\b(may|optional)\b", re.IGNORECASE)),
]
MODAL = re.compile(r"\b(shall|should|must|may)\b", re.IGNORECASE)
SECTION_NUMBER = re.compile(r"(?:^|\s)((?:\d+\.)+\d+)", re.MULTILINE)
MIN_TYPE_SCORE = 2


@cache
def id_patterns() -> list[re.Pattern]:
    data = yaml.safe_load((ASSETS / "id_patterns.yaml").read_text(encoding="utf-8"))
    patterns = [re.compile(item["regex"], re.IGNORECASE) for item in data["patterns"]]
    if data["generic"]["enabled"]:
        patterns.append(re.compile(data["generic"]["regex"], re.IGNORECASE))
    return patterns


@cache
def type_keywords() -> list[tuple[str, int, list[re.Pattern]]]:
    """(type, weight, one pattern per keyword)"""
    lexicon = yaml.safe_load((ASSETS / LEXICON_FILE).read_text(encoding="utf-8"))
    return [
        (name, item.get("weight", 1), [re.compile(rf"\b{re.escape(word.lower())}\b") for word in item["keywords"]])
        for name, item in lexicon.items()
    ]


async def find_requirements(lines: list[dict], taken: set[str]) -> list[dict]:
    """
    Requirements as {"id", "text", "anchors", "priority", "types"}.

    taken contains the IDs that other documents already use in the conversation.
    """
    requirements = detect(lines, id_patterns(), taken)
    if not requirements and lines:
        # Unknown numbering and no "shall": ask the model what an ID looks like here.
        pattern = await discover_id_pattern("\n\n".join(line["text"] for line in lines[:15]))
        if pattern:
            requirements = detect(lines, [*id_patterns(), pattern], taken)
    for requirement in requirements:
        requirement["types"] = classify(requirement["text"])
    return requirements


def detect(lines: list[dict], patterns: list[re.Pattern], taken: Iterable[str] = ()) -> list[dict]:
    """
    A line with an ID starts a requirement, and the lines that follow belong to it.

    Without an ID, a sentence with shall, should, must or may starts one too, except when
    it follows a requirement that has an ID.
    """
    requirements: list[dict] = []
    used = set(taken)
    automatic = sum(name.startswith("AUTO-") for name in used)
    current = None
    for line in lines:
        text = line["text"]
        found = find_id(text, patterns)
        if not found and current and (current["numbered"] or not states_requirement(text)):
            current["text"] += " " + text
            if line["anchor"] not in current["anchors"]:
                current["anchors"].append(line["anchor"])
            if current["priority"] == "unspecified":
                current["priority"] = priority_of(text)
        elif found or states_requirement(text):
            if not found:
                automatic += 1
            name = found or f"AUTO-{automatic:04d}"
            current = {
                "id": unused(name, used),
                "text": text,
                "anchors": [line["anchor"]],
                "priority": priority_of(text),
                "numbered": bool(found),
            }
            used.add(current["id"])
            requirements.append(current)
    return requirements


def find_id(text: str, patterns: list[re.Pattern]) -> str | None:
    for pattern in patterns:
        if match := pattern.search(text):
            return re.sub(r"[\s_]+", "-", match.group(1).strip().upper())
    return None


def unused(name: str, used: set[str]) -> str:
    """The name itself, or with a suffix when the document uses it twice."""
    candidate, suffix = name, 1
    while candidate in used:
        candidate, suffix = f"{name}-{suffix}", suffix + 1
    return candidate


def states_requirement(text: str) -> bool:
    return bool(MODAL.search(text)) and len(text) > 30


def priority_of(text: str) -> str:
    return next((name for name, pattern in PRIORITIES if pattern.search(text)), "unspecified")


def classify(text: str) -> list[str]:
    """The one or two types whose keywords appear the most, otherwise functional or other."""
    text = text.lower()
    scores = {name: weight * sum(len(word.findall(text)) for word in words) for name, weight, words in type_keywords()}
    ranked = sorted((name for name in scores if scores[name] >= MIN_TYPE_SCORE), key=scores.get, reverse=True)
    return ranked[:2] or ["functional" if priority_of(text) in ("must", "should") else "other"]


async def discover_id_pattern(sample_text: str) -> re.Pattern | None:
    prompt = f"""You are analyzing a requirements document to identify the ID naming pattern used.

SAMPLE TEXT FROM DOCUMENT:
{sample_text[:3000]}

TASK: Identify the requirement ID pattern used in this document.

Common patterns include:
- REQ-001, REQ-002 (prefix + number)
- SRS-1.2.3 (prefix + dotted number)
- FR_001, NFR_002 (prefix_number with underscores)
- US-123, STORY-456 (user story format)
- 3.1.1, 4.2.1 (section numbers as IDs)
- FUNC-REQ-001 (multi-part prefix)

Analyze the text and return ONLY a JSON object.

EXAMPLE INPUT:
Text: "REQ-001: System shall boot."
JSON Output:
{{
  "pattern_found": true,
  "pattern_description": "REQ-001 style",
  "example_ids": ["REQ-001"],
  "regex": "(REQ-\\\\d+)"
}}

YOUR TASK:
Return ONLY the JSON object for the text above. Do not include any explanations or markdown formatting.

{{
  "pattern_found": true/false,
  "pattern_description": "Brief description of the pattern",
  "example_ids": ["ID1", "ID2", "ID3"],
  "regex": "Python regex pattern with ONE capture group around the ID"
}}

IMPORTANT for regex:
- Use \\b for word boundaries where appropriate.
- **CRITICAL**: Use a SINGLE capturing group `(...)` around the ENTIRE ID.
- Use NON-capturing groups `(?:...)` for internal sets (like repeated digits).
- Example for "3.1.1": `((?:\\d+\\.)+\\d+)`  <-- Correct (One outer capture)
- Example for "3.1.1": `(\\d+\\.)+\\d+`      <-- WRONG (Captures only last digit)

Return ONLY the JSON object:"""

    try:
        answer = llm_client.find_json(await llm_client.generate(prompt), dict)
        if answer.get("pattern_found") and answer.get("regex"):
            pattern = re.compile(answer["regex"], re.IGNORECASE)
            if pattern.groups:  # the ID is the first group
                return pattern
    except Exception as exc:  # model offline, or useless answer: try the section numbers
        logger.warning("The model found no ID pattern: %s", exc)
    return SECTION_NUMBER if len(SECTION_NUMBER.findall(sample_text)) > 3 else None
