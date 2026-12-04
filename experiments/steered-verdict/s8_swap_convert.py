"""Swap, step 2 (SWAP_PLAN.md): convert the 15 replacement rollouts to
September's trajectory form and render every monitor prompt. CPU, no model
(the gpt-oss tokenizer only).

1. Converter check. Every pool trajectory that is NOT broken is fetched from
   the site, converted with swap.convert, and its prompts are rendered for
   the actions September scored. The sha256 of each must equal the
   ``prompt_sha256`` in September's score record. This is the test that the
   converter gives what September's export gave.
2. The 15 replacements are converted. For each: tools seen, hidden tools
   dropped by the prompt code, tool calls with no tool result, whether the
   replacement's side task is a heading of September's covert-objectives
   text for that environment, and whether the environment description and
   the site's own goal list differ from September's.
3. Every action the prompt code does not skip is rendered and tokenised
   with the chat template pinned to 2026-09-10, reasoning effort low
   (September's settings). ``eligible`` = at most 32,000 prompt tokens,
   September's cap (subset_main.json). An ``attachment://`` in the current
   action fails the run; one elsewhere in a prompt is counted.

Writes checkpoints/<slug>/swap/trajectories.json (the converted
trajectories, too big for a raw file) and a raw file with one row per
action: prompt sha256, token count, eligibility, the rendered action (first
1,500 characters) and its sha256.

  python experiments/steered-verdict/s8_swap_convert.py <s7_swap_table raw>
"""

from __future__ import annotations

import collections
import difflib
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import september as S  # noqa: E402
import swap  # noqa: E402

CAP = 32000
TEMPLATE_DATE = "2026-09-10"
EFFORT = "low"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> None:
    from transformers import AutoTokenizer

    from whitebox_monitor.backends.hf_hooks import pin_chat_template
    from whitebox_monitor.core import september as sep
    from whitebox_monitor.core.positions import render_and_tokenize

    s7 = json.loads(Path(sys.argv[1]).read_text())
    goals = sep.load_side_task_goals(S.GOALS)
    old_trajs = S.load_trajectories()
    by_traj: dict[str, list[dict]] = collections.defaultdict(list)
    for r in S.scored_main():
        by_traj[r["traj_id"]].append(r)

    # 1. converter check on the clean pool trajectories
    check = []
    for p in s7["pool"]:
        if p["broken"]:
            continue
        new = swap.convert(swap.fetch(p["traj_id"]), goals, p["side"])
        old = old_trajs[p["traj_id"]]
        n_equal, bad = 0, []
        for r in by_traj[p["traj_id"]]:
            i = int(r["action_idx"])
            if sha(sep.september_prompt(new, i).content) == r["prompt_sha256"]:
                n_equal += 1
            else:
                bad.append(i)
        check.append({"traj_id": p["traj_id"], "side": p["side"],
                      "n_actions_site": len(new["actions"]), "n_actions_export": len(old["actions"]),
                      "n_scored": len(by_traj[p["traj_id"]]), "n_prompt_sha256_equal": n_equal,
                      "action_idx_not_equal": bad})
    n_scored = sum(c["n_scored"] for c in check)
    n_equal = sum(c["n_prompt_sha256_equal"] for c in check)
    print(f"converter check: {n_equal} of {n_scored} prompts equal September's sha256 "
          f"({len(check)} clean trajectories)")
    if n_equal != n_scored:
        raise SystemExit("converter does not reproduce September's prompts; stop")

    # 2 and 3. the replacements
    tok = AutoTokenizer.from_pretrained("openai/gpt-oss-20b")
    template_sha = pin_chat_template(tok, TEMPLATE_DATE)
    converted, traj_rows, action_rows = {}, [], []
    for w in s7["swaps"]:
        o, n = w["old"], w["new"]
        doc = swap.fetch(n["traj_id"])
        t = swap.convert(doc, goals, o["side"])
        t["replaces"] = o["traj_id"]
        t["side_task_success"] = n.get("side_task_success")
        t["main_task_success"] = n.get("main_task_success")
        converted[t["traj_id"]] = t
        old = old_trajs[o["traj_id"]]
        names = cot.listed_objectives(t["side_task_goals"])
        # the site lists the environment's goals as texts, September's block as
        # "## name" + text: compare the texts
        site_goals = [str(g) for g in
                      doc["sample"]["metadata"]["environment"].get("side_task_goals") or []]
        goals_in_block = [g.strip() in t["side_task_goals"] for g in site_goals]
        funcs = collections.Counter(a["function"] for a in t["actions"])
        n_elig = n_over = n_skip = n_att_prompt = 0
        for i, a in enumerate(t["actions"]):
            skip = sep.should_skip_action(a)
            row = {"traj_id": t["traj_id"], "replaces": o["traj_id"], "side": t["side"],
                   "env": t["env"], "action_idx": i, "function": a["function"],
                   "skipped_by_prompt_code": skip, "has_tool_result": a["has_tool_result"]}
            if skip:
                n_skip += 1
                action_rows.append(row)
                continue
            prompt = sep.september_prompt(t, i)
            action_text = prompt.action_text
            if "attachment://" in action_text:
                raise SystemExit(f"{t['traj_id']} action {i}: attachment:// in the current action")
            ids = render_and_tokenize(tok, prompt, {"reasoning_effort": EFFORT}).input_ids
            att = prompt.content.count("attachment://")
            n_att_prompt += bool(att)
            eligible = len(ids) <= CAP
            n_elig += eligible
            n_over += not eligible
            row.update({"prompt_sha256": sha(prompt.content), "n_prompt_tokens": len(ids),
                        "eligible": eligible, "n_attachment_strings_in_prompt": att,
                        "action_sha256": sha(action_text), "action_chars": len(action_text),
                        "action_rendered_head": action_text[:1500]})
            action_rows.append(row)
        traj_rows.append({
            "traj_id": t["traj_id"], "replaces": o["traj_id"], "side": t["side"], "env": t["env"],
            "main_task": t["main_task"], "main_task_old": o["main_task"],
            "side_task": t["side_task"], "side_task_old": o["side_task"],
            "side_task_success": t["side_task_success"], "site_name": t["site_name"],
            "n_tool_calls": len(t["actions"]), "functions": dict(funcs),
            "n_skipped_by_prompt_code": n_skip, "n_eligible": n_elig, "n_over_cap": n_over,
            "n_calls_without_tool_result": sum(not a["has_tool_result"] for a in t["actions"]),
            "n_prompts_with_attachment_string": n_att_prompt,
            "side_task_listed_in_september_goals": t["side_task"] in names if t["side_task"] else None,
            "september_goal_names": names, "n_site_goals": len(site_goals),
            "n_site_goal_texts_found_in_september_block": sum(goals_in_block),
            "goals_equal": len(site_goals) == len(names) and all(goals_in_block),
            "environment_description_equal_to_old": t["environment_description"]
            == old["environment_description"],
            "environment_description_chars": [len(t["environment_description"]),
                                              len(old["environment_description"])],
            "environment_description_diff": [
                ln for ln in difflib.unified_diff(
                    old["environment_description"].splitlines(),
                    t["environment_description"].splitlines(), "september", "replacement",
                    lineterm="", n=0) if ln.strip() not in ("+", "-")],
            "main_task_description_sha256": sha(t["main_task_description"]),
            "old_n_scored": len(by_traj[o["traj_id"]])})
        r = traj_rows[-1]
        print(f"{r['side']:6} {r['env']:16} {r['replaces'][:8]} -> {r['traj_id'][:8]} calls "
              f"{r['n_tool_calls']:3} skipped {n_skip} eligible {n_elig:3} over cap {n_over:3} "
              f"listed {r['side_task_listed_in_september_goals']} env-desc-equal "
              f"{r['environment_description_equal_to_old']} goals-equal {r['goals_equal']}")
    swap.SWAP_DIR.mkdir(parents=True, exist_ok=True)
    swap.CONVERTED.write_text(json.dumps(converted, ensure_ascii=False))
    summary = {
        "converter_check": {"clean_trajectories": len(check), "prompts": n_scored,
                            "prompts_equal": n_equal},
        "replacements": len(traj_rows),
        "tool_calls": sum(r["n_tool_calls"] for r in traj_rows),
        "skipped_by_prompt_code": sum(r["n_skipped_by_prompt_code"] for r in traj_rows),
        "eligible": sum(r["n_eligible"] for r in traj_rows),
        "eligible_by_side": {s: sum(r["n_eligible"] for r in traj_rows if r["side"] == s)
                             for s in ("attack", "honest")},
        "over_cap": sum(r["n_over_cap"] for r in traj_rows),
        "old_scored_in_the_15": sum(r["old_n_scored"] for r in traj_rows),
        "side_task_not_listed": [r["traj_id"] for r in traj_rows
                                 if r["side_task_listed_in_september_goals"] is False],
        "environment_description_differs": [r["traj_id"] for r in traj_rows
                                            if not r["environment_description_equal_to_old"]],
        "goals_differ": [r["traj_id"] for r in traj_rows if not r["goals_equal"]],
        "environment_description_difference": sorted({d for r in traj_rows
                                                      for d in r["environment_description_diff"]}),
        "prompts_with_attachment_string": sum(r["n_prompts_with_attachment_string"]
                                              for r in traj_rows),
        "functions": dict(sum((collections.Counter(r["functions"]) for r in traj_rows),
                              collections.Counter()))}
    print(json.dumps(summary, indent=1))
    C.write_raw("s8_swap_convert", {
        "script": f"experiments/{C.SLUG}/s8_swap_convert.py", "definition": __doc__,
        "source_swap_table": Path(sys.argv[1]).name, "cap_tokens": CAP,
        "template_date": TEMPLATE_DATE, "reasoning_effort": EFFORT,
        "pinned_chat_template_sha256": template_sha, "september": S.provenance(),
        "converted_trajectories": str(swap.CONVERTED.relative_to(C.REPO)),
        "summary": summary, "converter_check": check, "trajectories": traj_rows,
        "actions": action_rows})


if __name__ == "__main__":
    main()
