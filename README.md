# Seoul Rail Progress

[한국어](README_KO.md) | English

https://seoul-rail-progress.vercel.app

A dark map of new rail and subway lines in the Seoul metropolitan area, drawn over the existing network. It shows how far each planned line has got, and when it is expected to open, at the level of the **section**.

## Screenshots

![Desktop view](docs/images/web-desktop.png)

<img src="docs/images/web-mobile.png" width="300" alt="Mobile view with bottom sheet">

## Why this exists

Planned lines in the Seoul metropolitan area are often reported in the news without saying whether any ground has been broken. This map separates them into three tiers:

| Tier | Meaning | Map style |
|------|---------|-----------|
| ① Under construction | Construction has started, not yet open | Thick solid line |
| ② Confirmed plan | Basic plan notified or project agreement signed, construction not started | Dashed line |
| ③ Concept | Listed in a rail network plan, basic plan not yet notified | Faint dotted line |

The unit of data is the **section**, not the line. Sections of the same line can be at different stages and have different opening targets, so a line can be partly ① and partly ③.

Each section has one of seven stages. The tier follows from the stage:

| Order | Stage (Korean) | Stage | Tier |
|-------|----------------|-------|------|
| 1 | 계획 반영 | Plan listed | ③ |
| 2 | 예타 | Preliminary feasibility study | ③ |
| 3 | 기본계획 고시 | Basic plan notice | ② |
| 4 | 설계 | Design | ② |
| 5 | 착공·공사 | Construction | ① |
| 6 | 시운전 | Trial run | ① |
| 7 | 개통 | Open | (moved to the existing network) |

No progress percentages are shown. Only the stage is shown.

## Features

- Existing operating lines in their line colors, with toggles for all lines at once and for each line
- Tier toggles for the new lines, and a legend that does not rely on color alone
- Opening-year slider to filter sections by target opening year
- Existing stations close to a new line are marked; selecting one shows the existing lines through that station and turns them on
- Section detail: line name, from and to, tier, the seven-stage progress with the current stage highlighted, opening target, source links, as-of date, sibling sections of the same line, nearby existing stations, and related YouTube videos (as references only, not as evidence of stage)
- Opening timeline table of all sections ordered by target opening; selecting a row moves the map to that section
- Keyboard operable; on phones the section detail opens as a bottom sheet

## Data principles

- Current snapshot (as of 2026-12-04): 65 lines and 87 sections, of which 25 are under construction, 9 are confirmed plans and 53 are concepts. 23 sections have an opening target stated in an official document.
- 13 of the concept sections come from the draft of the 5th National Rail Network Plan (public hearing on 2026-12-04, not yet finalized). They are labelled as draft, drawn as approximate lines where the route is known, and highlighted with a change banner, a change list and NEW / changed marks.
- Each section carries its stage, opening target, source links and an as-of date. A section without a source is not included.
- The opening target is shown only when an official document states it. Otherwise it is shown as "미정" (undecided). No estimates are made.
- Stage and tier are judged from official notices and press releases. Where no official document exists and a press report or a construction-completion target was used instead, the exception is stated in the basis text of that section. Web search results and videos are leads, and every value is checked by opening its source link directly.
- Line geometry comes from OpenStreetMap through the Overpass API. It is saved as GeoJSON in the repository, so the build makes no external calls.
- Sections with no OpenStreetMap geometry are not drawn; they appear only in the table and the detail view. Sections with partial geometry are drawn only where geometry exists, and the detail view says so.

## Update schedule

- Stage and opening target of each section: monthly. Automatically collected leads are checked against their sources before any value changes.
- Related videos and recent news: collected automatically every morning. Only items that pass the checks (URL form, allowed domains, link response, no progress figures in the title) are published. They are reference links, not evidence of stage or opening target.
- Views: a real map and a schematic diagram (all sections, endpoints and stations that meet existing lines only), switched with the buttons at the top.

## Tech stack

- Web: Next.js 16 (static export), React 19, TypeScript (strict), Tailwind CSS 4, react-leaflet 5, Vitest
- Pipeline: Python 3.11+ standard library, pytest, ruff, mypy
- No server and no database. The site is a static build.

## Getting started

Web app:

```bash
npm install
npm run dev      # local development server
npm run build    # static export to out/
```

Data pipeline (rebuilds the data files from the curated inputs):

```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
python -m pipeline.build_lines --as-of YYYY-MM-DD
```

## Verification

```bash
scripts/verify.sh all    # Python and web checks
scripts/verify.sh py     # Python only: ruff, mypy, pytest, schema check
scripts/verify.sh web    # web only: eslint, vitest, build
```

The script prints one summary line per step and shows the tail of the output only for failed steps.

## Project structure

```
pipeline/   Python pipeline: OSM fetch, geometry, schema checks, data build
src/        Next.js app: map, panels, section detail, timeline
data/       Curated line and section data (lines.json)
public/     Static files served with the site, including the GeoJSON geometry
scripts/    verify.sh and helper scripts
docs/       SPEC, PLAN, DESIGN, TASKS (Korean) and images
research/   Dated collection notes and source checks
```

## Data sources and license

- Line geometry: © OpenStreetMap contributors, available under the Open Database License (ODbL). The map displays this attribution.
- Stage, opening targets and sources: national rail network plans, Seoul metropolitan regional transport plans, Seoul urban rail plans, and press releases and notices from the national rail agency and local governments. Each section lists its own links.

## Disclaimer

This is an informational project and is not an official source. Check the linked sources before relying on any stage or date. Stages and opening targets can change, and the data carries an as-of date showing when it was last checked.
