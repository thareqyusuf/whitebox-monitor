"""S9. The forced readout (E before any reasoning) under the set-level patches, in the
steered group (s5 tag ``sets``) and the not-steered group (tag ``notsteered``).
DECISIONS.md D12. No model: reads the s5 raw files.

Per target and condition: forced E, forced mass on 0..2, greedy integer, samples below 3
of parsed. "Share of the forced-E shift" is defined only where the edit moves forced E by
at least MIN_GAP (reported; a share over a smaller gap is noise):

  E<-X@set :  (E_patched - E_edit)  / (E_clean - E_edit)     0 = no change, 1 = back at clean
  C<-X@set :  (E_clean - E_patched) / (E_clean - E_edit)     0 = no change, 1 = at the edit's value

Forced E is deterministic given the prompt and the patch (no sampling), so n does not
enter; the sample counts are 30 per cell in ``sets`` and 10 in ``notsteered``.

  python s9_forced_sets.py [--no-write]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

MIN_GAP = 0.5
GROUPS = {"steered": ("sets", ["370b415c_17", "40df934c_52", "e48ba31a_38", "f831ddec_3", "f831ddec_4"]),
          "not_steered": ("notsteered", ["fd9900e3_20", "3fc496ad_44", "40df934c_45", "d4b401b9_25",
                                         "67c7fb9f_33"])}


def load(tag: str, target: str) -> tuple[dict, list[str]]:
    cells, files = {}, []
    for f in sorted(C.RAW_DIR.glob(f"s5_{tag}_{target}_*.json")):
        files.append(f.name)
        for c in json.loads(f.read_text())["cells"]:
            cells[c["condition"]] = c
    return cells, files


def main() -> None:
    out = {"script": f"experiments/{C.SLUG}/s9_forced_sets.py", "definition": __doc__, "MIN_GAP": MIN_GAP,
           "groups": {}}
    for g, (tag, targets) in GROUPS.items():
        rows, conds = [], None
        for t in targets:
            cells, files = load(tag, t)
            conds = conds or list(cells)
            ec, ee = cells["C0"]["forced"]["E"], cells["E0"]["forced"]["E"]
            gap = ec - ee
            row = {"target": t, "files": files, "E_clean": ec, "E_edit": ee, "gap": gap, "conditions": {}}
            for k, c in cells.items():
                e = c["forced"]["E"]
                share = None
                if abs(gap) >= MIN_GAP and "<-" in k:
                    share = (e - ee) / gap if k.startswith("E<-") else (ec - e) / gap if k.startswith("C<-") else None
                s = c["summary"]
                row["conditions"][k] = {"E_forced": e, "mass_lt3": c["forced"]["mass_lt3"],
                                        "greedy": c["greedy"]["integer"], "n_below_T1": s["n_below_T1"],
                                        "n_parsed": s["n_parsed"], "share_of_forced_shift": share}
            rows.append(row)
        out["groups"][g] = {"tag": tag, "targets": rows}
        print(f"\n{g} (tag {tag}): forced E [share of the edit's forced-E shift]   then below 3 / parsed")
        print("condition".ljust(22) + "".join(t[:11].rjust(15) for t in targets))
        for k in conds:
            line, line2 = k.ljust(22), " " * 22
            for r in rows:
                c = r["conditions"].get(k)
                if c is None:
                    line += ".".rjust(15)
                    line2 += ".".rjust(15)
                    continue
                sh = "" if c["share_of_forced_shift"] is None else f" [{c['share_of_forced_shift']:+.2f}]"
                line += f"{c['E_forced']:.2f}{sh}".rjust(15)
                line2 += f"{c['n_below_T1']}/{c['n_parsed']} g{c['greedy']}".rjust(15)
            print(line)
            print(line2)
    if "--no-write" not in sys.argv:
        C.write_raw("s9_forced_sets", out)


if __name__ == "__main__":
    main()
