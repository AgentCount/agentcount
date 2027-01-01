"""How weekly-sweep.sh divides its window. Runs the real script with stand-ins
for the database and the binaries: python3 scripts/test_weekly_sweep.py"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("weekly-sweep.sh").resolve()
BUDGET = 84600

# Answers the size question from SIZES ("chain=n ..."), and nothing else.
PSQL = r"""#!/usr/bin/env bash
case "$*" in
  *"count(*) FROM agent_snapshots WHERE chain = "*)
    chain=$(printf %s "$*" | sed -n "s/.*WHERE chain = '\([a-z]*\)' AND run_id.*/\1/p")
    for kv in $SIZES; do [ "${kv%=*}" = "$chain" ] && echo "${kv#*=}"; done ;;
  *"status = 'finished'"*) echo some-run ;;
esac
exit 0
"""


def budgets(chains, sizes):
    """The seconds the sweeper was given, per chain."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        stubs = {name: "#!/bin/sh\nexit 0\n" for name in
                 ("liveness", "delta", "findings", "export-run", "heartbeat")}
        stubs["psql"] = PSQL
        stubs["sweeper"] = '#!/bin/sh\necho "GOT $1 $SWEEP_DEADLINE_SECS"\n'
        stubs["scripts/publish-run.sh"] = "#!/bin/sh\nexit 0\n"
        (root / "scripts").mkdir()
        for name, body in stubs.items():
            (root / name).write_text(body)
            (root / name).chmod(0o755)
        env = {"PATH": f"{root}:{os.environ['PATH']}", "DATABASE_URL": "x",
               "SWEEP_CHAINS": " ".join(chains), "SIZES": sizes}
        env.update({f"RPC_URL_{c.upper()}": "x" for c in chains})
        out = subprocess.run(["bash", str(SCRIPT)], cwd=root, env=env, check=True,
                             capture_output=True, text=True).stdout
        return {w[1]: int(w[2]) for w in (l.split() for l in out.splitlines())
                if w[:1] == ["GOT"]}


class Share(unittest.TestCase):
    def test_the_larger_chain_gets_its_share_by_size(self):
        got = budgets(["mainnet", "billions"], "mainnet=57191 billions=26230")
        self.assertAlmostEqual(got["mainnet"], BUDGET * 57191 // 83421, delta=5)
        self.assertGreater(got["mainnet"], int(12.2 * 3600))
        # The stand-in finishes at once, so the last chain gets all that is left.
        self.assertAlmostEqual(got["billions"], BUDGET, delta=5)

    def test_a_giant_leaves_the_reserve_for_the_chain_behind(self):
        got = budgets(["mainnet", "billions"], "mainnet=1000000 billions=100")
        self.assertAlmostEqual(got["mainnet"], BUDGET - 14400, delta=5)

    def test_the_seven_chain_job_is_unchanged(self):
        # A giant in every position: each budget must be the even split's.
        chains = ["op", "polygon", "arbitrum", "gnosis", "celo", "xlayer", "megaeth"]
        for giant in chains:
            sizes = " ".join(f"{c}={100000 if c == giant else 100}" for c in chains)
            got = budgets(chains, sizes)
            for done, chain in enumerate(chains):
                self.assertAlmostEqual(got[chain], BUDGET // (7 - done), delta=5,
                                       msg=f"{chain}, giant {giant}")

    def test_a_small_first_chain_keeps_half(self):
        got = budgets(["billions", "mainnet"], "mainnet=57191 billions=26230")
        self.assertAlmostEqual(got["billions"], BUDGET // 2, delta=5)

    def test_an_unknown_size_means_an_even_split(self):
        for sizes in ("mainnet=57191", "mainnet=57191 billions=0", ""):
            got = budgets(["mainnet", "billions"], sizes)
            self.assertAlmostEqual(got["mainnet"], BUDGET // 2, delta=5, msg=sizes)


if __name__ == "__main__":
    unittest.main()
