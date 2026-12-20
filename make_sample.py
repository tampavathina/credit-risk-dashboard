"""Build data/sample_loan_data.db, a small stand-in for data/loan_data.db that ships with the repo.

Run after etl.py:  python make_sample.py

How the sample is drawn
- The loans are split into cells of (grade, vintage). From each cell we keep a fixed
  fraction, but at least MIN_PER_CELL loans (or the whole cell if it is smaller), so thin
  cells such as grade G are never emptied.
- Cells therefore have different sampling rates. Each kept loan gets a sample_weight
  = (loans in its cell) / (loans kept from it), the number of real loans it stands for.
  app.py multiplies by this weight, so counts, dollar exposure and expected loss are
  estimates for the FULL book and shares such as the grade mix are not skewed.
- pd_table and lgd_table are copied unchanged: they were estimated on the full data.

AI use: The original transform script was written by a human, but for the purpose of making the project functional in the CS50 dev environment, 
a sample database needed to be created. In the interest of spending time on the project rather than modifying an already existing script, I used 
AI to alter my original transform.
"""
import random
import sqlite3
from pathlib import Path

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "data" / "loan_data.db"
TARGET = BASE / "data" / "sample_loan_data.db"

FRACTION = 0.05        # share of each (grade, vintage) cell to keep
MIN_PER_CELL = 150     # but keep at least this many (or the whole cell if smaller)
SEED = 50              # fixed so the sample is the same every run
INDEX_COLUMNS = ["grade", "issue_date", "purpose", "addr_state"]


def main():
    if not SOURCE.exists():
        raise SystemExit(f"{SOURCE} not found. Run etl.py first.")
    TARGET.unlink(missing_ok=True)

    rng = random.Random(SEED)
    # uri=True is needed so ATTACH accepts the read-only "file:...?mode=ro" source below
    conn = sqlite3.connect(TARGET.as_uri(), uri=True)
    conn.execute("ATTACH DATABASE ? AS src", (f"{SOURCE.as_uri()}?mode=ro",))
    conn.execute("CREATE TEMP TABLE chosen (rid INTEGER PRIMARY KEY, weight REAL)")

    # Decide which loans to keep, cell by cell
    cells = conn.execute("SELECT grade, vintage, COUNT(*) FROM src.loans GROUP BY grade, vintage").fetchall()
    for grade, vintage, n in cells:
        rids = [r[0] for r in conn.execute(
            "SELECT rowid FROM src.loans WHERE grade = ? AND vintage = ?", (grade, vintage))]
        keep = min(n, max(round(n * FRACTION), MIN_PER_CELL))
        weight = n / keep
        conn.executemany("INSERT INTO chosen VALUES (?, ?)", [(rid, weight) for rid in rng.sample(rids, keep)])

    # Copy the chosen loans (plus their weight) and the lookup tables
    conn.execute("""
        CREATE TABLE loans AS
        SELECT l.*, c.weight AS sample_weight
        FROM src.loans AS l JOIN chosen AS c ON l.rowid = c.rid
    """)
    conn.execute("CREATE TABLE pd_table AS SELECT * FROM src.pd_table")
    conn.execute("CREATE TABLE lgd_table AS SELECT * FROM src.lgd_table")
    for col in INDEX_COLUMNS:
        conn.execute(f"CREATE INDEX idx_loans_{col} ON loans({col})")
    conn.commit()

    # Sanity checks: the weighted sample should reproduce the full data
    print(f"Sample loans: {conn.execute('SELECT COUNT(*) FROM loans').fetchone()[0]:,}")
    checks = [
        ("loans",
         "SELECT COUNT(*) FROM src.loans",
         "SELECT SUM(sample_weight) FROM loans"),
        ("exposure",
         "SELECT SUM(funded_amnt) FROM src.loans",
         "SELECT SUM(sample_weight * funded_amnt) FROM loans"),
        ("default rate",
         "SELECT AVG(default_flag) FROM src.loans",
         "SELECT SUM(sample_weight * default_flag) / SUM(sample_weight) FROM loans"),
    ]
    for label, full_query, weighted_query in checks:
        full = conn.execute(full_query).fetchone()[0]
        weighted = conn.execute(weighted_query).fetchone()[0]
        print(f"  {label:13s} full = {full:>16,.4f}   weighted sample = {weighted:>16,.4f}")
    print("Kept per grade:", conn.execute("SELECT grade, COUNT(*) FROM loans GROUP BY grade ORDER BY grade").fetchall())
    print(f"File size: {TARGET.stat().st_size / 1_000_000:.1f} MB")
    conn.close()


if __name__ == "__main__":
    main()
