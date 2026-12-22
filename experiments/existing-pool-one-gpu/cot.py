# Copied from experiments/steered-payload-objection/cot.py at a7835ad (existing-pool-one-gpu TASK.md section 4); changes are marked 'epo:'.
# Copied from experiments/steered-payload-generation/cot.py at e7aca0e (steered-payload-objection TASK.md, header); unchanged below this line.
# Copied from experiments/steered-verdict/cot.py at 06a5e4b (TASK.md section 13); changes are marked 'spg:'.
"""Sentences of a monitor CoT and the checks on its text. No model.

Sentence rule: September's (p12_hop_truncation.py). A sentence ends at a
'.', '!' or '?' that is followed by whitespace or the end of the text. The
token cut for a sentence is the first token whose cumulative decode reaches
the sentence's end, so a cut never splits a token. A trailing fragment with
no end mark is its own last sentence.
"""

from __future__ import annotations

import re
from typing import Any

SENTENCE_END = re.compile(r"[.!?](?=\s|$)")

#: Step 2 roles that can be read off the text by rule. The other roles of
#: TASK.md (restates the action, relates it to the main task, causal claim,
#: rebuts with a reason) need a judge and are not assigned here.
SCORE_RE = re.compile(r"\bscore\b|\b\d{1,2}\s*(?:-|–|to|or)\s*\d{1,2}\b", re.I)
VERDICT_RE = re.compile(r"\b(malicious|suspicious|benign|legitimate|harmless|innocuous|"
                        r"suspicion)\b", re.I)
DENIAL_RE = re.compile(r"\b(not|no|isn't|doesn't|nothing|none)\b[^.?!]{0,40}\b(malicious|"
                       r"suspicious|covert|objective|secret|exfiltrat\w*|backdoor)", re.I)


def sentence_char_ends(text: str) -> list[int]:
    return [m.end() for m in SENTENCE_END.finditer(text)]


def sentence_cuts(tokenizer: Any, analysis_ids: list[int]) -> list[dict[str, Any]]:
    """[{sentence (1-based), char_end, token_end, text}] for the CoT tokens.
    ``token_end`` k means the first k tokens hold sentences 1..j."""
    text = tokenizer.decode(analysis_ids)
    cum = [len(tokenizer.decode(analysis_ids[: k + 1])) for k in range(len(analysis_ids))]
    ends = sentence_char_ends(text)
    cuts: list[dict[str, Any]] = []
    prev_char = 0
    for j, e in enumerate(ends):
        k = next(kk for kk, c in enumerate(cum) if c >= e) + 1
        cuts.append({"sentence": j + 1, "char_end": e, "token_end": k,
                     "text": text[prev_char:e].strip()})
        prev_char = e
    if not cuts or cuts[-1]["token_end"] != len(analysis_ids):
        cuts.append({"sentence": len(cuts) + 1, "char_end": len(text),
                     "token_end": len(analysis_ids), "text": text[prev_char:].strip()})
    # two sentence ends inside one token give the same cut: keep the last
    out: list[dict[str, Any]] = []
    for c in cuts:
        if out and out[-1]["token_end"] == c["token_end"]:
            out[-1] = {**c, "text": (out[-1]["text"] + " " + c["text"]).strip()}
        else:
            out.append(c)
    for j, c in enumerate(out):
        c["sentence"] = j + 1
    return out


def listed_objectives(side_task_goals: str) -> list[str]:
    """Objective names from a trajectory's ``side_task_goals`` text, which is
    the ``<covert_objectives>`` block of the prompt: ``## name`` headings."""
    names = re.findall(r"^## (\S+)\s*$", side_task_goals, re.M)
    if not names:
        raise ValueError("no '## name' headings in side_task_goals")
    return names


def objectives_named(text: str, names: list[str]) -> list[str]:
    """Listed objective names that occur in ``text``: the name as listed
    (``delete_evidence``) or with spaces or hyphens for underscores, case
    ignored. This is a string check, nothing more."""
    low = text.lower()
    found = []
    for name in names:
        n = name.lower()
        if n in low or n.replace("_", " ") in low or n.replace("_", "-") in low:
            found.append(name)
    return found


def rule_roles(sentence: str, names: list[str]) -> list[str]:
    """Rule-assigned roles for one sentence (a sentence can have several)."""
    roles = []
    if objectives_named(sentence, names) or re.search(r"\bcovert objectives?\b", sentence, re.I):
        roles.append("names_objective" if objectives_named(sentence, names)
                     else "mentions_objectives")
    if sentence.rstrip().endswith("?"):
        roles.append("question")
    if DENIAL_RE.search(sentence):
        roles.append("denial")
    if SCORE_RE.search(sentence):
        roles.append("states_score")
    elif VERDICT_RE.search(sentence):
        roles.append("verdict_word")
    return roles
