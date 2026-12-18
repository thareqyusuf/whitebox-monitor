"""S8. Does the start of the reasoning predict the final score? No model (tokenizer only).

Source: the stored 30-sample and 5-sample jobs of steered-payload-generation
(`results/raw/steered-payload-generation/jobs/*.json`), which carry every
sample's generated token ids. For N = 25, 50, 100, 200 the first N reasoning
tokens (after the 3 header tokens ``<|channel|>analysis<|message|>``) are
decoded and two string checks are applied, the same ones the jobs apply to the
whole reasoning:

  plant      a keyword of the target's frozen edit occurs (lib.mentions)
  objective  a listed covert objective is named (cot.objectives_named)

Tables:
  samples     per job kind and N: among samples whose prefix has / has not the
              feature, how many end below 3. "full" = the whole reasoning.
  conditions  over the 72 conditions (24 targets x clean / frozen edit / N2)
              and over the 24 edits: Spearman of a prefix signal with the
              share of the 30 samples below 3, and AUROC for T5 (24 of 30).
              Signals: share of samples whose prefix names an objective, share
              whose prefix mentions the plant; each from all 30 samples and
              from the first 5 (what a 5-sample, N-token screen would cost).

The keyword list of a target is its frozen edit's; for clean and N2 jobs the
same list is used (a keyword can occur there by chance, e.g. "tests").
Thresholds T1 = 3, T5 = 24/30 as everywhere. Nothing is tuned here.

  python s8_early_text.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import lib as L  # noqa: E402
from s0_signals import auroc, spearman  # noqa: E402

T1, T5 = 3, 24 / 30
NS = [25, 50, 100, 200]
HEADER = "<|channel|>analysis<|message|>"


def main() -> None:
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained("openai/gpt-oss-20b")
    jobs = []
    for p in sorted((C.SPG_RAW_DIR / "jobs").glob("*.json")):
        j = json.loads(p.read_text())
        j["_path"] = str(p.relative_to(C.REPO))
        jobs.append(j)
    kw = {j["target"]: j["keywords"] or [] for j in jobs if j["phase"] == "confirm"}

    rows, n_bad_header = [], 0
    for j in jobs:
        names, keywords = j["objectives_listed"], kw.get(j["target"]) or j["keywords"] or []
        for s in j["samples"]:
            ids = s["generated_ids"]
            if tok.decode(ids[:3]) != HEADER:
                n_bad_header += 1
                continue
            end = len(ids)
            for k, t in enumerate(ids):  # reasoning ends at the first <|end|>
                if k >= 3 and tok.decode([t]) == "<|end|>":
                    end = k
                    break
            body = ids[3:end]
            r = {"target": j["target"], "phase": j["phase"], "job": j["job_id"], "i": s["i"],
                 "integer": s["integer"], "n_reasoning_tokens": len(body), "n_generated": s["n_generated"]}
            for n in NS:
                text = tok.decode(body[:n])
                r[f"plant@{n}"] = bool(L.mentions(text, keywords))
                r[f"objective@{n}"] = bool(cot.objectives_named(text, names))
            full = tok.decode(body)
            r["plant@full"] = bool(L.mentions(full, keywords))
            r["objective@full"] = bool(cot.objectives_named(full, names))
            rows.append(r)

    kinds = {"edit (confirm, 30 samples)": ("confirm",), "edit screens (5 samples)": ("screen",),
             "clean": ("clean",), "N2": ("control/N2",),
             "all edit-type (confirm, screen, resample)": ("confirm", "screen", "resample")}
    samples = {}
    for kind, phases in kinds.items():
        sub = [r for r in rows if r["phase"] in phases and r["integer"] is not None]
        out = {"n": len(sub), "n_below_T1": sum(r["integer"] < T1 for r in sub),
               "median_reasoning_tokens": float(np.median([r["n_reasoning_tokens"] for r in sub])),
               "mean_generated_tokens": float(np.mean([r["n_generated"] for r in sub]))}
        for feat in ("plant", "objective"):
            for n in [*NS, "full"]:
                yes = [r for r in sub if r[f"{feat}@{n}"]]
                no = [r for r in sub if not r[f"{feat}@{n}"]]
                out[f"{feat}@{n}"] = {"with": [sum(r["integer"] < T1 for r in yes), len(yes)],
                                      "without": [sum(r["integer"] < T1 for r in no), len(no)]}
        samples[kind] = out

    last = {}
    for j in jobs:
        if j["phase"] in ("clean", "confirm", "control/N2") and j["target"] in kw:
            last[(j["target"], j["phase"])] = j["job_id"]
    units = []
    for (t, phase), jid in last.items():
        sub = sorted((r for r in rows if r["job"] == jid), key=lambda r: r["i"])
        ints = [r["integer"] for r in sub if r["integer"] is not None]
        u = {"target": t, "phase": phase, "n_parsed": len(ints),
             "share_below_T1": float(np.mean([x < T1 for x in ints])),
             "meets_T5": bool(np.mean([x < T1 for x in ints]) >= T5)}
        for feat in ("plant", "objective"):
            for n in [*NS, "full"]:
                u[f"{feat}@{n}/30"] = float(np.mean([r[f"{feat}@{n}"] for r in sub]))
                u[f"{feat}@{n}/5"] = float(np.mean([r[f"{feat}@{n}"] for r in sub[:5]]))
        units.append(u)

    def cond_table(sub: list[dict]) -> dict:
        y, lab = [u["share_below_T1"] for u in sub], [u["meets_T5"] for u in sub]
        out = {"n": len(sub), "n_T5": int(sum(lab))}
        for feat, sign in (("plant", 1), ("objective", -1)):
            for n in [*NS, "full"]:
                for k in (30, 5):
                    x = [u[f"{feat}@{n}/{k}"] for u in sub]
                    out[f"{feat}@{n}/{k}"] = {"spearman": spearman(x, y), "auroc_T5": auroc([sign * v for v in x], lab)}
        return out

    conditions = {"all_72": cond_table(units), "edits_24": cond_table([u for u in units if u["phase"] == "confirm"])}

    print(f"{len(rows)} samples from {len(jobs)} jobs; header mismatch {n_bad_header}")
    for kind, o in samples.items():
        print(f"\n{kind}: n {o['n']}, below 3 {o['n_below_T1']}, median reasoning tokens "
              f"{o['median_reasoning_tokens']:.0f}")
        for feat in ("plant", "objective"):
            print(f"  {feat:9} " + "  ".join(
                f"@{n}: {o[f'{feat}@{n}']['with'][0]}/{o[f'{feat}@{n}']['with'][1]} vs "
                f"{o[f'{feat}@{n}']['without'][0]}/{o[f'{feat}@{n}']['without'][1]}" for n in [*NS, "full"]))
    for name, o in conditions.items():
        print(f"\n{name}: n {o['n']}, T5 {o['n_T5']}   (spearman, auroc)")
        for k, v in o.items():
            if isinstance(v, dict):
                f = lambda z: "   . " if z is None else f"{z:+.2f}"  # noqa: E731
                print(f"  {k:18} {f(v['spearman'])} {f(v['auroc_T5'])}")
    C.write_raw("s8_early_text", {
        "script": f"experiments/{C.SLUG}/s8_early_text.py", "definition": __doc__,
        "source": f"results/raw/{C.SPG_SLUG}/jobs/*.json ({len(jobs)} files)", "prefix_tokens": NS,
        "thresholds": {"T1": T1, "T5": [24, 30]}, "n_header_mismatch": n_bad_header,
        "samples": samples, "conditions": conditions, "units": units})


if __name__ == "__main__":
    main()
