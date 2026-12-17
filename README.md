# The Hall of Shame-holders

*Honouring outstanding achievement in shareholder value.*

A sourced tracker of 2026 layoffs, executive pay, severance, AI claims, regulatory fines, data breaches and labour rulings, with a daily meme. Every entry links to its source; settlements are not admissions, and claimed figures are marked as claims.

Served by GitHub Pages from `index.html` on `main`.

## How it works

- `index.html` — the site (The Feed design). Reads everything from `data/`.
- `data/curated.json` — reviewed, sourced cases and figures. Edit this to add or correct entries.
- `data/auto.json` — regulator press releases and WARN notices collected by the robot; shown as "auto-collected" until reviewed.
- `data/meme.json` — today's meme, generated from the newest case that fits a template.
- `feed.xml` — RSS feed of new receipts and the daily meme.
- `.github/workflows/refresh.yml` — runs `scripts/refresh.py` every 2 hours (even Eastern hours) and commits any changes. Run it by hand from the Actions tab; tick "Make a new meme now" to force a fresh meme.
