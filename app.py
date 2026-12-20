# The dashboard, builder, and portfolios html templates were built using Claude

import json
import math
import sqlite3

from flask import Flask, flash, jsonify, render_template, request, session, redirect
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash
from pathlib import Path

from helpers import apology, usd, pct, login_required

# Configure application
app = Flask(__name__)

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Custom Jinja filters used by the templates
app.jinja_env.filters["usd"] = usd
app.jinja_env.filters["pct"] = pct

BASE = Path(__file__).resolve().parent
FULL_DB_PATH = BASE / "data" / "loan_data.db"
SAMPLE_DB_PATH = BASE / "data" / "sample_loan_data.db"
# Use the full database if etl.py has built it; otherwise fall back to the small sample that ships with the repo.
LOAN_DB_PATH = FULL_DB_PATH if FULL_DB_PATH.exists() else SAMPLE_DB_PATH
if not LOAN_DB_PATH.exists():
    raise SystemExit("No loan database found. Run etl.py to build data/loan_data.db, or add data/sample_loan_data.db.")
APP_DB_PATH = BASE / "data" / "app_user_data.db"

# check_same_thread=False: Flask's dev server handles each request in its own thread,
# and sqlite3 connections refuse to be used outside the thread that created them.
# The loan database is opened read-only, so the app can never modify the loan data.
loan_db = sqlite3.connect(f"{LOAN_DB_PATH.as_uri()}?mode=ro", uri=True, check_same_thread=False)
loan_db.row_factory = sqlite3.Row

# The sample database (make_sample.py) keeps a different share of each grade/vintage, so every
# loan carries a sample_weight = how many real loans it stands for. Multiplying by it makes
# counts, dollars and shares estimate the full book. The full database has no such column: weight 1.
HAS_WEIGHT = any(row["name"] == "sample_weight" for row in loan_db.execute("PRAGMA table_info(loans)"))
W = "loans.sample_weight" if HAS_WEIGHT else "1"

user_db =sqlite3.connect(APP_DB_PATH, check_same_thread=False)
user_db.row_factory = sqlite3.Row

# Users and portfolios live in their own file, because etl.py deletes loan_data.db on every run.
user_db.execute("PRAGMA foreign_keys = ON")
user_db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        hash TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS portfolios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        name TEXT NOT NULL,
        filters TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_id, name)
    );
""")


def get_options():
    """Distinct values for the builder's checkboxes and lists (static data, so read once at startup)."""
    def distinct(column):
        return [row[0] for row in loan_db.execute(f"SELECT DISTINCT {column} FROM loans ORDER BY {column}")]
    return {
        "grades": distinct("grade"),
        "vintages": distinct("vintage"),
        "purposes": distinct("purpose"),
        "states": distinct("addr_state"),
    }

OPTIONS = get_options()


def to_number(text, label):
    """Blank -> None. Otherwise a non-negative float, or ValueError with a message the user can read."""
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{label} must be a number.")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{label} must be zero or more.")
    return value


def describe_filters(filters):
    """One-line summary of a portfolio's filters for the dashboard header."""
    parts = []
    if filters["grades"]:
        parts.append("Grades " + ", ".join(filters["grades"]))
    if filters["vintages"]:
        parts.append("Vintages " + ", ".join(str(v) for v in filters["vintages"]))
    if filters["purposes"]:
        parts.append(", ".join(p.replace("_", " ").title() for p in filters["purposes"]))
    if filters["states"]:
        parts.append("States " + ", ".join(filters["states"]))
    if filters["inc_min"] is not None:
        parts.append(f"Income from ${filters['inc_min']:,.0f}")
    if filters["inc_max"] is not None:
        parts.append(f"Income up to ${filters['inc_max']:,.0f}")
    if filters["dti_max"] is not None:
        parts.append(f"DTI up to {filters['dti_max']:g}")
    return " · ".join(parts) or "All loans"

def render_builder(filters, preview=None):
    """Every render of builder.html needs options and filters (the template indexes into both)."""
    return render_template("builder.html", options=OPTIONS, filters=filters, preview=preview)

@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response

@app.route("/", methods=["GET"])
@login_required
def index():
    rows = user_db.execute(
        "SELECT id, name, filters, created_at FROM portfolios WHERE user_id = ? ORDER BY id DESC",
        (session["user_id"],)
    ).fetchall()

    # Numbers are recomputed from the saved filters each time, so they always match the loan data.
    portfolios = []
    for row in rows:
        m = portfolio_metrics(json.loads(row["filters"]))
        portfolios.append({
            "id": row["id"],
            "name": row["name"],
            "created_at": row["created_at"],
            "n_loans": m["n_loans"],
            "exposure": m["exposure"],
            "el": m["el"],
            "el_pct": m["el_pct"],
        })
    return render_template("portfolios.html", portfolios=portfolios)

@app.route("/login", methods=["GET", "POST"])
def login():
    session.clear()

    if request.method == "POST":
        if not request.form.get("username"):
            return render_template("login.html", message="must provide username")
        elif not request.form.get("password"):
            return render_template("login.html", message="must provide password")

        users = user_db.execute("SELECT * FROM users WHERE username = ?", (request.form.get("username"),)).fetchall()

        if len(users) != 1 or not check_password_hash(
            users[0]["hash"], request.form.get("password")
        ):
            return apology("invalid username and/or password", 400)

        # Remember which user has logged in
        session["user_id"] = users[0]["id"]

        # Redirect user to home page
        return redirect("/")
    
    else:
        return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        confirmation = request.form.get("confirmation")

        if not username:
            return render_template("register.html", message="must provide username")
        elif not password:
            return render_template("register.html", message="must provide password")
        elif password != confirmation:
            return render_template("register.html", message="passwords do not match")

        # Check if username already exists
        existing_user = user_db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if existing_user:
            return render_template("register.html", message="username already exists")

        # Insert new user into database
        hashed_password = generate_password_hash(password)
        user_db.execute("INSERT INTO users (username, hash) VALUES (?, ?)", (username, hashed_password))
        user_db.commit()

        # Log the user in by storing their user_id in the session
        user_id = user_db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()["id"]
        session["user_id"] = user_id

        return redirect("/")

    else:
        return render_template("register.html")

# This function was Claude assisted. I used AI to help me translate financial metrics into code. It helped 
# guide me through more complex calculations and the rendering of this data
@app.route("/builder", methods=["GET", "POST"])
@login_required
def builder():
    if request.method == "GET":
        empty = {"name": "", "grades": [], "vintages": [], "purposes": [], "states": [],
                 "inc_min": "", "inc_max": "", "dti_max": ""}
        return render_builder(empty)

    action = request.form.get("action")
    if action not in ("preview", "save"):
        return apology("Invalid action", 400)

    # Raw version: strings exactly as submitted, used to refill the form.
    raw = {
        "name": request.form.get("name", "").strip(),
        "grades": request.form.getlist("grade"),
        "vintages": request.form.getlist("vintage"),
        "purposes": request.form.getlist("purpose"),
        "states": request.form.getlist("state"),
        "inc_min": request.form.get("inc_min", "").strip(),
        "inc_max": request.form.get("inc_max", "").strip(),
        "dti_max": request.form.get("dti_max", "").strip(),
    }

    # Every selected value must be one the form offered. Only a hand-edited request can fail this.
    for key in ("grades", "vintages", "purposes", "states"):
        if not set(raw[key]) <= {str(option) for option in OPTIONS[key]}:
            return apology("Invalid selection", 400)

    # Typed version: what goes into SQL and into the saved portfolio.
    try:
        typed = {
            "grades": raw["grades"],
            "vintages": [int(v) for v in raw["vintages"]],
            "purposes": raw["purposes"],
            "states": raw["states"],
            "inc_min": to_number(raw["inc_min"], "Min income"),
            "inc_max": to_number(raw["inc_max"], "Max income"),
            "dti_max": to_number(raw["dti_max"], "Max DTI"),
        }
        if typed["inc_min"] is not None and typed["inc_max"] is not None and typed["inc_min"] > typed["inc_max"]:
            raise ValueError("Min income can't be greater than max income.")
    except ValueError as error:
        flash(str(error))
        return render_builder(raw)

    metrics = portfolio_metrics(typed)

    if action == "preview":
        return render_builder(raw, preview=metrics)

    # action == "save"
    name = raw["name"]
    if not name:
        flash("Give the portfolio a name before saving.")
        return render_builder(raw, preview=metrics)
    if len(name) > 60:
        flash("Portfolio names can be at most 60 characters.")
        return render_builder(raw, preview=metrics)
    if user_db.execute("SELECT 1 FROM portfolios WHERE user_id = ? AND name = ?",
                       (session["user_id"], name)).fetchone():
        flash("You already have a portfolio with that name.")
        return render_builder(raw, preview=metrics)
    if metrics["n_loans"] == 0:
        flash("No loans match those filters, so there is nothing to save.")
        return render_builder(raw, preview=metrics)

    cursor = user_db.execute(
        "INSERT INTO portfolios (user_id, name, filters) VALUES (?, ?, ?)",
        (session["user_id"], name, json.dumps(typed))
    )
    user_db.commit()
    return redirect(f"/portfolio/{cursor.lastrowid}")

@app.route("/portfolio/<int:portfolio_id>", methods=["GET"])
@login_required
def portfolio(portfolio_id):
    row = user_db.execute(
        "SELECT id, name, filters FROM portfolios WHERE id = ? AND user_id = ?",
        (portfolio_id, session["user_id"])
    ).fetchone()

    if not row:
        return apology("Portfolio not found", 404)

    filters = json.loads(row["filters"])
    m = portfolio_metrics(filters, detail=True)

    return render_template(
        "dashboard.html",
        portfolio={"name": row["name"], "summary": describe_filters(filters)},
        m=m,
        by_grade=m["by_grade"],
        by_purpose=m["by_purpose"],
        by_state=m["by_state"],
    )

def build_where(filters):
    where_clauses = []
    params = []

    if filters["grades"]:
        where_clauses.append("loans.grade IN ({})".format(",".join("?" * len(filters["grades"]))))
        params.extend(filters["grades"])

    if filters["vintages"]:
        where_clauses.append("loans.vintage IN ({})".format(",".join("?" * len(filters["vintages"]))))
        params.extend(filters["vintages"])

    if filters["purposes"]:
        where_clauses.append("loans.purpose IN ({})".format(",".join("?" * len(filters["purposes"]))))
        params.extend(filters["purposes"])

    if filters["states"]:
        where_clauses.append("loans.addr_state IN ({})".format(",".join("?" * len(filters["states"]))))
        params.extend(filters["states"])

    if filters["inc_min"] is not None:
        where_clauses.append("loans.annual_inc >= ?")
        params.append(filters["inc_min"])

    if filters["inc_max"] is not None:
        where_clauses.append("loans.annual_inc <= ?")
        params.append(filters["inc_max"])

    if filters["dti_max"] is not None:
        where_clauses.append("loans.dti <= ?")
        params.append(filters["dti_max"])

    return " AND ".join(where_clauses), params

# Due to my relative lack of expertise with credit risk, I used AI to help me translate financial metrics into code. It helped 
# guide me through more complex calculations.
def portfolio_metrics(filters, detail=False):
    where, params = build_where(filters)
    where_sql = f"WHERE {where}" if where else ""

    # One row per grade. LEFT JOIN so a loan is never dropped if its grade is
    # missing from a lookup table (its EL just counts as 0).
    grade_rows = loan_db.execute(f"""
        SELECT loans.grade,
               SUM({W}),
               SUM({W} * loans.funded_amnt),
               SUM({W} * loans.int_rate * loans.funded_amnt),
               SUM({W} * pd_table.pd * lgd_table.lgd * lgd_table.ead_factor * loans.funded_amnt)
        FROM loans
        LEFT JOIN pd_table ON pd_table.grade = loans.grade
        LEFT JOIN lgd_table ON lgd_table.grade = loans.grade
        {where_sql}
        GROUP BY loans.grade
        ORDER BY loans.grade
    """, params).fetchall()

    n_loans = int(round(sum(r[1] for r in grade_rows)))
    if n_loans == 0:
        return {"n_loans": 0, "exposure": 0.0, "avg_rate": 0.0, "el": 0.0, "el_pct": 0.0,
                "top5_share": 0.0, "hhi": 0.0, "by_grade": [], "by_purpose": [], "by_state": []}

    exposure = sum(r[2] for r in grade_rows)
    el = sum(r[4] or 0 for r in grade_rows)
    avg_rate = sum(r[3] for r in grade_rows) / exposure      # exposure-weighted, in percent
    result = {
        "n_loans": n_loans,
        "exposure": exposure,
        "avg_rate": avg_rate,
        "el": el,
        "el_pct": el / exposure * 100,
    }
    if not detail:
        return result

    result["by_grade"] = [{"label": r[0], "exposure": r[2], "el": r[4] or 0} for r in grade_rows]

    purpose_rows = loan_db.execute(f"""
        SELECT loans.purpose, SUM({W} * loans.funded_amnt) AS exposure
        FROM loans {where_sql}
        GROUP BY loans.purpose
        ORDER BY exposure DESC
    """, params).fetchall()
    result["by_purpose"] = [{"label": p.replace("_", " ").title(), "exposure": e} for p, e in purpose_rows]

    state_rows = loan_db.execute(f"""
        SELECT loans.addr_state, SUM({W} * loans.funded_amnt) AS exposure
        FROM loans {where_sql}
        GROUP BY loans.addr_state
        ORDER BY exposure DESC
    """, params).fetchall()
    result["by_state"] = [{"label": s, "exposure": e} for s, e in state_rows[:10]]

    shares = [e / exposure * 100 for _, e in state_rows]     # each state's share, in percent
    result["top5_share"] = sum(shares[:5])
    result["hhi"] = sum(s ** 2 for s in shares)              # 0 to 10,000
    return result
