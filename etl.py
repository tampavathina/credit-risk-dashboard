import pandas as pd
from pathlib import Path
import sqlite3

def main():
    pd.set_option("display.max_columns", None)
    BASE = Path(__file__).resolve().parent
    CSV_PATH = BASE / "data" / "raw" / "accepted_2007_to_2018Q4.csv"
    DB_PATH = BASE / "data" / "loan_data.db"

    DB_PATH.unlink(missing_ok=True)
    reader = pd.read_csv(CSV_PATH, chunksize=100_000, low_memory=False, usecols=["id", "issue_d", "term", "grade", "sub_grade", "int_rate", "funded_amnt", "purpose", "addr_state", "annual_inc", "dti", "fico_range_low", "fico_range_high", "emp_length", "home_ownership", "verification_status", "delinq_2yrs", "inq_last_6mths", "revol_util", "loan_status", "total_rec_prncp", "recoveries", "collection_recovery_fee"])
    conn = sqlite3.connect(DB_PATH)
    for chunk in reader:
        chunk = transform(chunk)
        chunk.to_sql("loans", conn, if_exists="append", index=False)

    conn.execute("""
    CREATE TABLE pd_table AS
    SELECT grade, AVG(default_flag) AS pd, COUNT(*) AS n
    FROM loans
    WHERE vintage IN (2013, 2014)
    GROUP BY grade
    """)
    conn.commit()

    conn.execute("""
    CREATE TABLE lgd_table AS
    SELECT grade, AVG(lgd) AS lgd, AVG(outstanding_share) AS ead_factor, COUNT(*) AS n
    FROM loans
    WHERE vintage IN (2013, 2014) AND default_flag = 1
    GROUP BY grade
    """)
    conn.commit()

    for col in ["grade", "issue_date", "purpose", "addr_state"]:
        conn.execute(f"CREATE INDEX idx_loans_{col} ON loans({col})")
    conn.commit()

    conn.close()

def transform(df):
    #----Data----
    accepted_issue_years = [2013, 2014, 2015]
    mapping = {
        "Charged Off": 1,
        "Default": 1,
        "Does not meet the credit policy. Status:Charged Off": 1,
        "Fully Paid": 0,
        "Does not meet the credit policy. Status:Fully Paid": 0,
    }

    # ---- Filters ----
    df = df[df["term"].str.strip() == "36 months"]
    df = df[df["loan_status"].isin(mapping.keys())]

    df["issue_date"] = pd.to_datetime(df["issue_d"], format="%b-%Y")
    df["vintage"] = df["issue_date"].dt.year
    df = df[df["vintage"].isin(accepted_issue_years)].copy()

    # ---- Derived columns ----
    df["issue_date"] = df["issue_date"].dt.strftime("%Y-%m-%d")

    df["default_flag"] = df["loan_status"].map(mapping)

    df["fico"] = (df["fico_range_low"] + df["fico_range_high"]) / 2

    denom = df["funded_amnt"] - df["total_rec_prncp"]
    has_lgd = (df["default_flag"] == 1) & (denom > 0)
    df.loc[has_lgd, "lgd"] = 1 - (df["recoveries"] - df["collection_recovery_fee"]) / denom
    df["lgd"] = df["lgd"].clip(0, 1)

    has_outstanding_share = (df["default_flag"] == 1) & (df["funded_amnt"] > 0)
    df.loc[has_outstanding_share, "outstanding_share"] = (df["funded_amnt"] - df["total_rec_prncp"]) / df["funded_amnt"]

    # ---- Cleanup ----
    df = df.drop(columns=["issue_d", "fico_range_low", "fico_range_high"])
    return df

if __name__ == "__main__": main()