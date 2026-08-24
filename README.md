# 🔍 AI IFC Auditor

Audits an IFC (building-model) file in **two honest lanes**, then produces a
polished PDF report and a live web demo:

- 🔧 **Rule Engine (deterministic Python)** — fixed checks for doors, walls,
  windows, and spaces (fire ratings, escape-width, thermal performance,
  occupancy data), plus two checks that apply to **every** element regardless
  of kind: whether it's linked to a real building storey, and — for
  rooms/spaces specifically — whether it carries a department/room
  classification when other rooms in the same file do.
- 🧠 **AI Reasoning (Claude)** — judgement on every element type the rule
  engine has no fixed check for (beams, columns, slabs, roofs, railings,
  stairs, curtain walls…), reasoned from the file's real extracted data, never
  invented.

Same file, same run: the rule engine returns whatever it was coded for, and
the AI generalises to everything else. That contrast is the whole point.

## What makes this different from "just running an LLM over a file"

- **Nothing is invented.** Every AI finding must reference real element ids
  from the file's own extracted data; ids the model didn't actually see get
  stripped before they ever reach a report (`ai_reason.py`).
- **Defensive against bad source data, not just missing data.** Real exported
  IFC files sometimes store a property's own name as its placeholder value
  (e.g. `FireRating` literally containing the text `"FireRating"`). A naive
  "is this field set?" check reads that as present. This auditor treats that
  exact pattern as unset (`getprop()` in `rules.py`), so a real Autodesk-export
  defect can't quietly hide a real compliance gap — or crash the pipeline when
  the same corrupted value shows up in a numeric field (`_num()`).
- **Provenance you can trust.** The report's "generated" line comes from the
  model's own STEP header, not the filename on disk — so a later "I already
  fixed that" claim can be checked against the exact version that was audited.
- **Two extra readiness scores**, because a 3D model isn't the same as an
  operational handover: a **Digital Twin Readiness** score checks whether
  physical assets carry real COBie/FM data (manufacturer, serial number,
  warranty, install date — not just an unfilled template), and an
  **Embodied Carbon Data** score checks whether structural elements carry any
  GWP/EPD data at all. Both are computed, not guessed — if a file genuinely
  never uses a field, the score reflects that rather than manufacturing noise.

## Pipeline

```
your-file.ifc
     │
     ▼
extract.py   → facts.json (every element + property + resolved building level)
              → model.json (geometry, for the 3D viewer and report diagrams)
     │
     ▼
ai_reason.py  → ai_findings.json   (only runs if no cached review exists —
                                     see "AI reasoning: cached vs. live" below)
     │
     ▼
rules.py      → audit.json  (rule_findings + ai_findings, merged and deduped,
                              verdict, readiness scores)
     │
     ▼
report.py     → audit-report.pdf   (multi-page, provenance, both lanes, findings
                                     grouped by element family, not one row each)
```

`ifc_parse.py` is the STEP-file tokenizer everything else is built on — a
hand-written parser, no external IFC library.

## AI reasoning: cached vs. live

The AI lane can run two ways:

1. **Cached** — if `demo_cache/<filename>.ai.json` exists (a reasoning pass a
   human already reviewed once), it's replayed instantly. This repo doesn't
   ship any cached files or sample `.ifc` files, so on a fresh clone this path
   never triggers — see below.
2. **Live** — otherwise, `ai_reason.py` builds a prompt from the file's real
   unruled elements (grouped by kind with real ids, not dumped one-by-one for
   large files) and calls the `claude` CLI headlessly (`claude -p`) with a
   JSON schema, so the response is structured, not free text to parse. This
   is what actually runs by default for anyone cloning this repo — it needs
   the `claude` CLI installed and authenticated on the machine running
   `server.py`; if it's missing, the AI lane degrades to "no findings" and
   the rule engine still runs and reports normally.

## Files

| File | Role |
|---|---|
| `ifc_parse.py` | STEP tokenizer — no external IFC library |
| `extract.py` | Elements + properties + geometry + level association → `facts.json`, `model.json` |
| `rules.py` | Deterministic checks, readiness scores, jargon linter, dedup → `audit.json` |
| `ai_reason.py` | Live AI reasoning over rule-uncovered elements via the `claude` CLI |
| `report.py` | Multi-page PDF report generator |
| `viewer.html` | 3D model viewer + two-lane findings panel |
| `server.py` | Stdlib-only HTTP server behind the live web demo |
| `demo.html` | Live web demo — pipeline visualization, run log, results dashboard |
| `test_rules.py` | Automated regression tests for the rule engine's guards and checks |
| `make_beam.py` | Generates `structural-beam.ifc`, a minimal file with elements no rule covers |
| `CLAUDE.md` | Instructions for the manual, Claude-Code-driven audit workflow |

`.ifc` files, and everything the pipeline generates from them (`facts.json`,
`model.json`, `audit.json`, `*.pdf`, `demo_cache/`), are intentionally not
committed — see `.gitignore`. Bring your own IFC file to try it.

## Running it

**Manual, inside Claude Code** — open this folder in Claude Code, drop in an
`.ifc` file, and say "audit this." `CLAUDE.md` tells Claude how to run the
pipeline and reason about the elements the rules don't cover.

**Live web demo** — starts a local server and a browser UI where you type
(or click) a filename and watch the pipeline run:
```
python3 server.py          # or double-click demo.bat on Windows
```
then open **http://localhost:8750/**. Put an `.ifc` file in this folder first
(the input box will resolve `Audit yourfile.ifc` to it).

**One-shot CLI:**
```
./audit.sh yourfile.ifc      # mac/linux
audit.bat yourfile.ifc       # windows
```
This runs extract → rules → report, then serves `viewer.html` for the 3D view.

**Tests:**
```
python3 test_rules.py
```

## Scope

Proof of concept. Handles common IFC geometry (extrusions, triangulated
meshes) and the property-set patterns seen in real Autodesk/SketchUp/Geometry
Gym/RDF exports. Not a substitute for sign-off by a qualified fire or
structural engineer.
