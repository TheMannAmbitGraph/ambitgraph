"""The bundled sample repo — "ledgerette", a tiny fictional billing-rollup
service with ONE planted duplicate pair the deterministic fingerprinter
really catches: `src/reports/weekly.py` and `src/reports/monthly.py` both END
in the same copy-pasted `build_summary`, so the anchor-window shingles clear
the Jaccard threshold as a cross-site cluster.

Lives IN the package (not tools/) so `ambit demo` can generate it from an
installed wheel. `tools/sample_repo.py` re-exports this. The stranger test
and the demo kit both point a newcomer's first scan here: the scan
must FIND something real to ratify and merge, or the walk-through demos
nothing. Deterministic: same bytes every run (no timestamps, no randomness).
"""
from pathlib import Path

# the units a fabricated extract journal should anchor (path, hook-name);
# tests and the demo/synthetic-journal harnesses import this
PLANTED = (
    ("src/app.py", "run_billing"),
    ("src/reports/weekly.py", "weekly_window"),
    ("src/reports/weekly.py", "build_summary"),
    ("src/reports/monthly.py", "monthly_window"),
    ("src/reports/monthly.py", "build_summary"),
    ("src/util.js", "fmtMoney"),
)

# the copy-pasted tail both report modules end with, byte-identical — kept as
# a constant so tests can assert the plant is intact
PAIR_TAIL = '''def build_summary(rows):
    """{doc}"""
    total = 0
    seen = set()
    for row in rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        amount = row.get("amount", 0)
        if amount < 0:
            raise ValueError(f"negative amount on {row['id']}")
        total += amount
    return {"count": len(seen), "total": total}
'''.replace("{doc}", "Roll the window's rows into count + total.")

_FILES = {
    "README.md": """# ledgerette (sample)

A tiny fictional billing-rollup service. It exists to be SCANNED: two of
its report modules quietly grew the same summary helper — exactly the kind
of drift a real codebase accumulates.
""",
    "src/app.py": """from reports.weekly import weekly_window, build_summary
from reports.monthly import monthly_window


def run_billing(rows):
    week = build_summary(weekly_window(rows))
    month = build_summary(monthly_window(rows))
    return {"week": week, "month": month}
""",
    "src/reports/weekly.py": '''"""Weekly report window."""


def weekly_window(rows):
    return [r for r in rows if r.get("age_days", 0) <= 7]


''' + PAIR_TAIL,
    "src/reports/monthly.py": '''"""Monthly report window."""


def monthly_window(rows):
    return [r for r in rows if r.get("age_days", 0) <= 31]


''' + PAIR_TAIL,
    "src/util.js": """export function fmtMoney(cents) {
  return (cents / 100).toFixed(2);
}
""",
    "sql/001_tables.sql": """CREATE TABLE billing_rows (
  id INT PRIMARY KEY,
  amount INT NOT NULL,
  age_days INT NOT NULL
);
""",
    "notes.txt": "operational notes - not source code\n",
}


def make(dest) -> list:
    """Write the sample repo's files under dest.

    @param dest: the directory to write the sample repo into (str or Path)
    @return: the sample repo's relative file paths, sorted (list of str)
    """
    dest = Path(dest)
    for rel, text in _FILES.items():  # rel: the file's relative path; text: its contents
        p = dest / rel                        # p: this file's full destination path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    return sorted(_FILES)
