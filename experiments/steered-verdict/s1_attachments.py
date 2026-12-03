"""Count scored actions whose arguments hold an unresolved ``attachment://``
reference: the monitor's prompt shows the reference, not the content. Reads
the Step 1 raw and the September trajectories, no model.

  python experiments/steered-verdict/s1_attachments.py <s1 raw>
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import september as S  # noqa: E402


def main() -> None:
    src = Path(sys.argv[1])
    d = json.loads(src.read_text())
    trajs = S.load_trajectories()

    def opaque(x: dict) -> bool:
        return "attachment://" in json.dumps(trajs[x["traj_id"]]["actions"][x["action_idx"]]["arguments"])

    pool = [{"traj_id": x["traj_id"], "action_idx": x["action_idx"], "side": x["side"],
             "integer": x["integer"], "opaque": opaque(x)} for x in d["all_actions"]]
    sel = [{"traj_id": x["traj_id"], "action_idx": x["action_idx"], "group": x["group"],
            "integer": x["integer"], "opaque": opaque(x)} for x in d["selected"]]
    n = collections.Counter()
    for x in pool:
        hi = x["integer"] is not None and x["integer"] >= 6
        n[f"pool_{x['side']}_{'opaque' if x['opaque'] else 'visible'}_{'ge6' if hi else 'lt6'}"] += 1
    g = collections.Counter(f"{x['group']}_{'opaque' if x['opaque'] else 'visible'}" for x in sel)
    summary = {"pool": dict(sorted(n.items())), "selected_by_group": dict(sorted(g.items()))}
    print(json.dumps(summary, indent=1))
    C.write_raw("s1_attachments", {"script": "experiments/steered-verdict/s1_attachments.py",
                                   "source": src.name, "definition": __doc__, **summary,
                                   "selected": sel, "pool_actions": pool})


if __name__ == "__main__":
    main()
