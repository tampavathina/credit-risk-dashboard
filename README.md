# CS50 Final Project - Credit Risk Dashboard

#### Video Demo: <[your YouTube URL](https://youtu.be/cfSp42TjB04)>

#### Description:
Equity markets have some of the lowest barriers to entry in the world. Once you turn 18, you can trade any number of equities, gaining a real-world understanding of public markets. For those interested in credit markets, however, that open accessibility doesn't exist. As a student interested in finance, I wanted to make a tool to explore credit, so I decided to make a credit dashboard that simulates the risk-to-reward relationship of different loan portfolios. This relationship is a key concept for anyone learning finance, and it was intuitive to me and easy to display.

Using data from Lending Club (https://www.kaggle.com/datasets/wordsforthewise/lending-club), I was able to access loan data from 2007 to 2018. I wanted to use this data to allow users to construct different loan portfolios and then have a program derive a variety of statistics from them. A future extension of my idea would be to make the risk estimates more accurate through a logistic regression model, making the derived statistics more representative, and therefore more educational, of the real workings of credit.

To better understand this project, a few metrics must be understood. A loan's 'grade' is simply shorthand for its quality. A is the best grade, denoting trustworthy borrowers, and G is the worst. Accordingly, the interest rates on A-grade loans are lower than those on G-grade loans. This is because of three main statistics that define the expected loss of a loan: probability of default (PD), exposure at default (EAD), and loss given default (LGD). The worse a loan's grade, the higher its PD. EAD simply refers to the average amount left to pay back when the borrower defaults, and LGD is the final loss held by the lender after default.

Expected loss (EL) = PD * EAD * LGD. This was the technical core of the project that defined the risk to reward relationship I outlined previously and is the basic math behind the metrics shown to users for each portfolio.

The first challenge I ran into when starting this project was the breadth of the data set. There was too much data, so it needed to be cut down. I decided to select only loans issued between 2013 and 2015 with 36-month terms. I also filtered for the completion of the loans: current loans were dropped since their outcome was obscure, which was not useful for the scope of this project. Using Jupyter and pandas in `explore.ipynb`, I looked through the data set, using Claude and Google to learn more about the more obscure loan-related data, and eventually decided what data was needed. I outlined these choices in `data_dictionary.md`.

However, actually trimming the data needed a Python script, so I wrote `etl.py`. This differed from what I learned in CS50, as I decided to forgo CS50's library for SQL, and I used `pathlib` for the first time. `etl.py` had two main functions: trim the data set, and make a working database. This created a central `loans` table with ~550,000 rows and two lookup tables with averages for probability of default (PD) and loss given default (LGD), two averages calculated per loan grade to allow the program to later compute portfolio statistics. 


At this point, certain design choices needed to be made. Despite this project being very barebones and therefore never going to scale for any real users, I wanted to build the habits and skills to create something scalable. 

Hence, the first design choice I made was to store user portfolios as the set of filters they used to define their portfolio rather than the actual id's of the loans within them. This condenses each portfolio into one line rather than hundreds of thousands. This also makes the program more modular as portfolios never get stale and update if new data is added. However, one downside is the extra runtime to run these filters again every time the portfolio needs to be viewed.

I also decided to only include final-status loans as mentioned above. Since their outcome was not yet determined, they would make the default rate overly optimistic, especially for lower grade loans. This same concept applied to my choice to make the PD, LGD and EAD, calculations all stem from earlier (2013-2014) vintages. This allowed for two things: the future addition of a backtesting model (it cannot be trained on 2015 data since thats what I want it to predict) and also more accurate statistics as the later a loan is issued, the less accurate its current state is (newer loans are less likely to be defaulted on).


After trimming and transforming the data, I got to work on the design of the web app. In the interest of efficiency, I reused the CSS and various HTML templates from my CS50 'Finance' project and used Claude to quickly change them to reflect their new use. I decided to use Claude here because I wanted to focus on the backend scope of this project which was more interesting to me and because the changes to these templates were minimal in effort but tedious. However, some templates were fully created by Claude such as `builder.html`, `dashboard.html`, and `portfolios.html`. I don't believe this takes away from the essence of the project as the core modelling decisions and app direction were all personal creative choices.

Now that the frontend design was done, I got to work on the backend app routes I had already mapped out. Here, a key issue cropped up. `etl.py` loads the CSV in chunks, and after each raw chunk is transformed, it is appended to the database. Any rerun of the script would therefore duplicate data, so I made the script build the database from the ground up on every run. This means user data has to be stored in a separate file to be permanent. At this point I also realized that, to submit this project to CS50, I needed a data set small enough to be workable when uploaded to the cloud.

So, I got to work on the user database and integrating sessions and logins into the app, while I used Claude to create `make_sample.py`, a revamp of `etl.py` for a smaller database. Having already worked through `etl.py`, I decided to use Claude for this to save myself redundant work in creating another data-trimming function. However, I committed to understanding the mechanism behind making the database functional but smaller. This mechanism simply entailed stratified sampling by things such as grade and vintage to make a `sample_weight`, ensuring grades with fewer data points still worked in the smaller data set.

Finally, I finished the app routes. The app lets users create and manage their own portfolios, and build several to compare. I used Claude here to help with the `portfolio_metrics` function due to my relative lack of expertise translating credit concepts to code and also with the builder app route.


#### Limitations:

- **No backtest yet.** PD is fitted on 2013–2014 loans, with 2015 held out to test it. That comparison is planned but not built, so the dashboard's predictions haven't been checked against 2015 outcomes. Default rates rose each year (12.3%, 13.7%, 14.9%), so the fitted PD likely understates 2015 risk.
- **PD depends only on grade.** Filtering by income, DTI, state or purpose changes expected loss only through the resulting mix of grades, not through any extra risk signal. A logistic regression on origination-time fields is the planned fix.
- **LGD and EAD are grade averages.** LGD is about 0.88 for every grade, so it adds little differentiation between portfolios.
- **Stress slider is simplistic.** It scales PD uniformly and ignores correlated defaults, so it shows sensitivity and not a forecast. Expected loss is an average, not a worst case.
- **Narrow sample of history.** Only 36-month loans from 2013–2015 with a final status are used. Loans still `Current` were dropped, which may bias the results in a direction I haven't measured.


#### Design choices:

- **Fit on 2013–2014, hold out 2015.** PD and LGD come from the earlier vintages only, so 2015 can later test them on loans the model never saw.
- **Final-status loans only.** Loans still `Current` are dropped, because their outcome isn't known yet and would blur the default rates.
- **Rebuild the loan database on every run.** `etl.py` loads in chunks and appends, so a rerun would duplicate loans. Rebuilding from scratch avoids that.
- **Two databases.** Loan data is read-only in `loan_data.db`, while accounts and saved portfolios live in `app_user_data.db`, so rebuilding the loans never deletes user data.
- **Portfolios are saved as filters.** Metrics are recomputed from the filters on each visit, so saved portfolios always match the current data and need no copy of the loans.
- **Weighted sample for the repo.** `make_sample.py` keeps a stratified sample with a `sample_weight` per loan, so the app runs from a small file and still reproduces the full-data figures.


#### How to run:

From the project folder:

1. `pip install -r requirements.txt`
2. `flask run`
3. Open the address Flask prints, register an account, then use **Build Portfolio** to filter the loan book, preview the result and save it. Saved portfolios appear under **My Portfolios**, each with its own dashboard.

The app uses `data/loan_data.db` if it exists and otherwise falls back to the bundled `data/sample_loan_data.db`, so a fresh clone runs with no extra setup. `data/app_user_data.db` (accounts and saved portfolios) is created automatically on first run.

To rebuild from the full data, download `accepted_2007_to_2018Q4.csv` from the Kaggle dataset linked above, place it in `data/raw/`, then run `python etl.py` (several minutes, since it reads about 1.6 GB in chunks) and, optionally, `python make_sample.py` to regenerate the sample.

#### Note on the sample data:

The bundled sample database holds about 28,000 of the 546,018 loans, each carrying a `sample_weight` for the number of real loans it stands for, so all dashboard figures are weighted estimates. They closely match the full-data results. For example, whole-book expected loss is 6.28% of exposure in both, and filtered portfolios differ by only a few hundredths of a percentage point.


#### Files:

**`etl.py`** builds the loan database from the raw Lending Club CSV, which is too large to include in the repo. It reads the file in 100,000-row chunks with pandas and filters each chunk to 36-month loans with a final status (fully paid or charged off) issued in 2013–2015. It also derives the columns the app needs, including `default_flag`, `fico`, `lgd` and `outstanding_share`. It appends each chunk to a `loans` table in `data/loan_data.db`. Afterwards it uses SQL to build two lookup tables per loan grade: `pd_table` (the share of loans that defaulted) and `lgd_table` (the average loss on defaulted loans and the average share of the loan still outstanding at default). Both are fit on 2013–2014 loans only, so 2015 can later be used as a holdout. It also adds indexes on the columns the app filters by. The script deletes and rebuilds the database on every run, so a rerun can never duplicate loans.

**`make_sample.py`** creates `data/sample_loan_data.db`, a small copy of the loan database that fits in the repo so the project runs without the 1.6 GB raw file. It keeps a random 5% of the loans within each (grade, vintage) group, with a minimum of 150 per group so rare grades survive. Each kept loan gets a `sample_weight` equal to the number of real loans it represents, so weighted totals reproduce the full-data numbers.

**`app.py`** is the Flask application. It handles registration, login and logout, and the portfolio builder, where users filter the loan book by grade, vintage, purpose, state, income, and DTI. It also saves portfolios and shows the dashboard for each. It opens the loan database read-only, preferring the full database and falling back to the sample. It keeps users and saved portfolios in a separate `data/app_user_data.db`. Portfolios are stored as JSON filters instead of loan lists, and their metrics are recomputed from the filters on each visit. `portfolio_metrics` joins the loans to the PD and LGD tables and computes the expected loss, exposure, concentration, and the breakdowns shown on the dashboard.

**`helpers.py`** holds the shared helpers carried over from my Finance project: the `apology` error page, the `login_required` decorator and the `usd` formatter, plus a `pct` formatter.

**`templates/`** contains the Jinja pages: `layout.html` (shared page and navigation), `login.html`, `register.html`, `portfolios.html` (the list of saved portfolios), `builder.html` (the filter form and preview), `dashboard.html` (metric cards, charts and the stress slider) and `apology.html` (error page). **`static/styles.css`** holds the small amount of custom styling.

**`data/data_dictionary.md`** records which columns of the raw file I kept and why. **`requirements.txt`** lists the Python packages; pandas is only needed to run `etl.py`.

`explore.ipynb`, the notebook I used to inspect the raw data, is kept locally and is not part of the repository.


#### Data source and license:

Loan data comes from the "All Lending Club loan data" dataset on Kaggle (https://www.kaggle.com/datasets/wordsforthewise/lending-club), uploaded by Nathan George from LendingClub's published data and listed there under CC0 (public domain). The full 1.6 GB file is not included in this repository; only a small weighted sample (`data/sample_loan_data.db`) is, for educational use in this CS50 project.

