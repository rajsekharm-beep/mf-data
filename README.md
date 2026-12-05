# mf-data: your own NAV store for the MF Terminal app

GitHub runs the scripts in this repository on a schedule, saves every fund's NAV history as small files on a branch
called `data`, and GitHub Pages serves them. The MF Terminal app reads those files first and falls back to MFapi.in
for anything missing.

What it holds: Growth plans, ETFs and FoFs (IDCW, payout and bonus plans are skipped). One file per fund
(`nav/<scheme code>.json`) plus `index.json` (the scheme list) and `_state/` (progress and flags).

## One-time setup (about 15 minutes of clicking, then it runs by itself)

1. **Create the repository.** On github.com: New repository, name it `mf-data`, set it to **Public**, tick "Add a README"
   only if you want (it will be replaced).
2. **Upload these files.** Open the new repository, choose Add file > Upload files, and drag in everything from this folder,
   including the hidden `.github` folder (it holds the three workflows). If your computer hides `.github`, create the three
   files by hand with Add file > Create new file, using the paths `.github/workflows/probe.yml`, `backfill.yml` and
   `daily.yml`, and paste in their contents. Commit to the `main` branch.
3. **Let the jobs save data.** Settings > Actions > General > Workflow permissions: choose **Read and write permissions**, Save.
4. **Test the sources first (2 minutes).** Actions tab > "probe-sources" > Run workflow. When it finishes, open the run and read
   its summary page. Copy the whole report and send it to Claude: it shows which sources work from GitHub's servers
   (AMFI, MFapi, AUM pages, quote sources, fund house sites). This decides the next jobs (AUM, quotes, holdings).
5. **Create the data files quickly (about 10 minutes).** Actions tab > "daily-update" > Run workflow. This builds the first data
   branch with the latest NAV of every fund, so you can switch on the website and test the app right away.
6. **Turn on the website.** Settings > Pages > Build and deployment: Source "Deploy from a branch", Branch `data`, folder
   `/ (root)`, Save. After a minute or two your files are at `https://YOURNAME.github.io/mf-data/`. Check that
   `https://YOURNAME.github.io/mf-data/index.json` opens in your browser.
7. **Connect the app.** In the MF Terminal app: Tools > Set data source (GitHub URL), paste
   `https://YOURNAME.github.io/mf-data/` (with the last slash). The top bar then says "Data: your GitHub store, NAV to <date>".
   Funds that only have one day of data so far are loaded from MFapi until the history download finishes.
8. **Download the history.** Actions tab > "backfill-history" > Run workflow. It fetches every fund's full history, about
   5.5 hours per round, and **starts the next round by itself** until nothing is left. It is safe to stop it and start it again.
   Watch progress in the run log ("... total, ... failed").
9. **Daily updates run by themselves** from now on, about 23:15 and 08:00 Indian time. Each run adds the new NAVs; running it twice
   never duplicates anything.

## What to expect and what to watch
* The history comes from MFapi.in at a polite pace, so the first fill takes many hours. Funds whose history cannot be read after
  3 tries are listed in `_state/backfill.json` under `failed` and the app falls back to MFapi for them.
* `_state/flags.json` lists days when a NAV moved by more than 35% (possible splits, bonus units or bad data).
* The data branch is rewritten as one fresh commit on every run, so the repository stays small. If the website does not update
  after a run, check the Actions tab for an error and re-run the workflow. If it still does not refresh, tell Claude: the fix is a
  personal access token, which is not normally needed.
* GitHub can pause scheduled workflows on a public repository that has no activity for a long time. If daily updates stop,
  open the Actions tab and press Enable, or run "daily-update" once.
* Size: expect a few hundred MB. GitHub Pages sites have a size limit of about 1 GB; the backfill log prints counts so we can
  check early.
* Check AMFI's terms of use before sharing the data site publicly. This is research software, not investment advice.

## Test the scripts on your own computer (no internet needed)
    pip install -r requirements.txt
    python -m unittest discover -s tests -v
