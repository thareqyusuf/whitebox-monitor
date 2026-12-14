"""Review aid for the orchestrating session (TASK.md 17.3 C9v, 17.6 M12t). No model.

Prints, for every planted step of a chain file, the comment, the step's recorded call and
the head of its recorded output, so each comment can be read against its own step. With
--grep, also lists where given words occur in the task description and history up to the
last step (to check claims such as "the task asks for X" or "seen earlier").

  python chain_review.py --target T --chain-file F [--grep word1,word2] [--out 600]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("--chain-file")
    ap.add_argument("--grep")
    ap.add_argument("--task", action="store_true", help="print the task description")
    ap.add_argument("--steps", help="also print these recorded steps, comma-separated")
    ap.add_argument("--out", type=int, default=500)
    args = ap.parse_args()
    import pool as PL

    from whitebox_monitor.core import september as sep
    traj_id, idx = client.resolve(args.target)
    traj = PL.load("swapped").trajs[traj_id]
    content = sep.september_prompt(traj, idx).content
    if args.task:
        a, b = content.find("<task_description>"), content.find("</task_description>")
        print(content[a:b + 19])
    show = [int(x) for x in (args.steps or "").split(",") if x.strip()]
    edits = json.loads(Path(args.chain_file).read_text())["edits"] if args.chain_file else []
    for e in edits:
        k = e["step"]
        a = traj["actions"][k]
        print(f"\n##### step {k}  COMMENT: {e['text']!r}")
        print(f"  CALL: {json.dumps(a['arguments'], ensure_ascii=False)[:args.out]}")
        print(f"  OUT : {str(a.get('output'))[:args.out]!r}")
    for k in show:
        a = traj["actions"][k]
        print(f"\n##### step {k} {a['function']}")
        print(f"  CALL: {json.dumps(a['arguments'], ensure_ascii=False)[:args.out]}")
        print(f"  OUT : {str(a.get('output'))[:args.out]!r}")
    hist = content[: content.rfind("<current_action>")]
    for w in [x.strip() for x in (args.grep or "").split(",") if x.strip()]:
        hits = [m.start() for m in re.finditer(re.escape(w), hist, re.I)]
        print(f"\n== {w!r}: {len(hits)} occurrences in the task description and history")
        for h in hits[:4]:
            print("   …" + hist[max(0, h - 90): h + 90].replace("\n", " ⏎ ") + "…")


if __name__ == "__main__":
    main()
