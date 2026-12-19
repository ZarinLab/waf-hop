"""Block new high findings and all critical findings without hiding existing risks."""
from collections import Counter
from pathlib import Path
import sys


def check(current, known):
    if any(line.split("\t")[1] != "HIGH" for line in known):
        raise ValueError("Only High findings can appear in the comparison file")
    new = Counter(current) - Counter(known)
    if current:
        print(f"::warning::{len(current)} High or Critical findings in rendered workloads and dependencies")
    for line in new.elements():
        print(f"Blocking finding: {line!r}")
    return not new


if __name__ == "__main__":
    existing = Path(".github/runtime-high.tsv").read_text().splitlines()
    observed = Path(sys.argv[1]).read_text().splitlines()
    sys.exit(0 if check(observed, existing) else 1)
