# When does an iPhone agent need to see the screen?

Agents drive native **Apple Maps** in a local **iPhone Simulator** through the phone UI only. There are three conditions (contract `config/eval.v2.yaml`):

- **A · Screenshot LLM**: an OpenAI vision model (`BASELINE_MODEL`, gpt-6.2-sol) sees a downscaled screenshot at every decision and returns a pixel coordinate.
- **B · Structured LLM**: the same OpenAI model, given **no image**: the structured iOS controls and a numbered candidate-action list (taps, typing, scrolls, done, stuck). It returns one candidate ID through a strict JSON schema enum.
- **C · Jev Choice**: given **the identical candidate list** B gets (built once per state, same goal, history, ordering and allowed actions). It picks one candidate with a single TypeSafe **Choice**.
- **Follow-up · C + Box** (labelled separately): C plus targeted **Box** lookups for controls missing from the accessibility tree, such as the route reorder handles.

The journey has two turns:

1. "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
2. "Change of plans. Show me the walk back."

A separate grader checks four facts per turn from the final accessibility tree: origin, destination, walking mode, and route displayed. The agents never see the grader or the expected routes.

## Status and results (read this first)

| Piece | State |
|---|---|
| Environment check (`doctor`) | All 26 checks pass (Xcode 16.4, iPhone 16 / iOS 18.6 simulator, Appium 4.0.2). |
| Held-out evaluation, **old contract eval.v1** (A vs the earlier multi-question Jev agent) | Run. A: **10/10** journeys, $0.0313 per success, median 74.4 s. Jev v1: **0/10** (3/10 turn 1, 0/3 turn 2). 8 refused starts per agent excluded. Table: `results/heldout_eval_v1/results.md`. |
| B on the development route (eval.v2) | **2/2** journeys verified, $0.0963 per success, median 65.5 s. Runs `runs/20261203T005334-…` and `runs/20261203T005501-…`. |
| C on the development route (eval.v2) | Turn 1 **verified pass** (6 actions, 30.6 s, $0.0015). Turn 2 **not recorded**: the harness process was killed mid-turn by tooling, which is not an agent outcome. Run `runs/20261203T020108-…`. Table: `results/dev_eval_v2/results.md`. |
| Held-out eval.v2 batch (A/B/C) | **Not run.** |
| Saved-frame B vs C | Same 71-candidate input, 3 repeats. Both picked the same action every time; C was about 10× faster per call and cheaper ($0.00028 vs $0.0127 uncached, or $0.00077 when OpenAI's prompt cache hit) (`runs/frame-compare/20261202T224625`, `build_notes.md` #18). |
| Grounding test (screenshot vs screenshot) | Vision LLM **15/15** hits, Jev Box **15/15** on 5 annotated real frames × 3 repeats. Median latency 2.24 s vs 0.12 s; total $0.0186 vs $0.0021 (`grounding/`, `build_notes.md` #19). |
| Build bottleneck | Start-state check falsely refused 16/20 runs; trace, fix and rerun are in `build_notes.md` #17. |

Every number above comes from saved traces. Offline results (saved frames, no device) are labelled offline.

## Requirements

- macOS with **Xcode 16.4+** (full Xcode, not just Command Line Tools) and an iOS 18 simulator runtime. Xcode is required: `simctl`, the Simulator and the WebDriverAgent build all come with it.
- [uv](https://docs.astral.sh/uv/) (it picks Python 3.12).
- **Node 24** (Appium 4 needs `^22.22.2 || ^24.15 || >=26`): `brew install node@24`.
- Appium 4 + the XCUITest driver.
- API keys: TypeSafe (with image/Box access enabled) and OpenAI.

## Setup

```bash
# 1. Xcode (from the App Store or developer.apple.com), then:
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
sudo xcodebuild -license accept
xcodebuild -runFirstLaunch
xcodebuild -downloadPlatform iOS            # if no iOS runtime is installed

# 2. Appium with a compatible node first on PATH (the appium launcher uses whichever node is on PATH)
export PATH=/opt/homebrew/opt/node@24/bin:$PATH
npm i -g appium
appium driver install xcuitest

# 3. Python project
uv sync
cp .env.example .env                        # fill in keys, BASELINE_MODEL, SIMULATOR_UDID

# 4. Simulator
xcrun simctl create maps-demo "iPhone 16"   # newest runtime; prints the UDID -> SIMULATOR_UDID in .env
uv run mapsagent prepare                    # boot, grant + set location, fix status bar, launch Maps
```

After `prepare`, do this once by hand in the Simulator. Dismiss any Maps welcome sheets and first-launch prompts (notifications, "Allow widgets … to use your location" → Allow, the traffic-info tip), relaunch Maps, and check that the blue dot is at the Ferry Building (see `build_notes.md` #6). Then, make sure the language is English (US), and **clear Recents**: open the search card, scroll to Recents, tap "More", then "Clear". Each run's reset records start-state evidence and refuses to run if a journey's place names appear in Recents.

Start Appium in its own terminal and leave it running:

```bash
PATH=/opt/homebrew/opt/node@24/bin:$PATH appium
```

The first session builds WebDriverAgent, which takes several minutes.

## Commands

All commands are `uv run mapsagent <command>`. Paid commands are marked.

| Command | What it does |
|---|---|
| `doctor` | Free local checks in dependency order; names the first failing check. |
| `doctor --api [--image f.png]` | Adds 3 small **paid** calls: one OpenAI vision call, one Jev Choice call and one Jev Box call. |
| `slice [--frames DIR] [--no-tap]` | One-screen vertical slice (**paid**, 3 calls): raw vs filtered control, baseline tap, Jev Choice, Box probe, annotated overlays, point mapping and tap verification. `--frames` runs offline on saved frames and labels the result offline. |
| `run --agent baseline\|structured_llm\|jev_choice\|jev_choice_box\|jev [--journey ID]` | **Paid.** Runs one agent on one journey (default `dev-ferry-citylights`), then grades it. |
| `freeze` | Writes `config/FROZEN.yaml` (hashes of the evaluation contract). Do this once the development route works. |
| `eval [--dry-run] [--agents ...] [--only PAIR]` | **Paid.** Held-out evaluation: 5 pairs × 2 repeats × the contract's conditions, rotating which agent goes first. Refuses to run if the contract changed since `freeze`. |
| `frame-compare --run DIR [--repeats N] [--with-box]` | **Paid, no device.** B vs C on one saved decision frame (the turn-1 end state of DIR), identical candidate list; writes `runs/frame-compare/<ts>/`. |
| `grounding [--repeats N]` | **Paid, no device.** Vision LLM vs Jev Box on the annotated frames in `grounding/annotations.v1.yaml`; writes `grounding/results/<ts>/` with overlays. |
| `grade RUN... [--export-review DIR]` | Re-grades saved runs. Blinded bundles for any `needs_review` facts. |
| `metrics [paths] [--split development\|held_out]` | Free. Regenerates `results/results.md` and `results.json` from saved traces only. |
| `fixture` | Writes clearly labelled **FIXTURE** runs (scripted, no model) to exercise the replay UI. |
| `check-secrets` | Scans `runs/` and `results/` for credential values. |

Replay (free, no model calls):

```bash
uv run streamlit run src/mapsagent/replay/app.py --server.port 8620    # http://localhost:8620/
```

The replay only compares models that received the **same input**:

- **Text vs text: OpenAI vs Jev** (default). Pick a journey; the left and right lists show only B (structured LLM) and Jev runs of that journey. The task prompts appear once. Each decision shows the shared text input (expandable), each model's action as the headline, then one fact per line: probability and confidence (or "None returned"), alternatives, model time, elapsed time, cost of the decision and cost so far. The phone frame is labelled as reference only, because neither model was sent an image.
- **Screenshot vs screenshot: vision LLM vs Jev Box**. Shows the grounding test: the same image and description went to both models. It draws the annotated target (green), excluded areas (red), the Box rectangle (pink) and both predicted centres, with hit/miss, latency and cost.

The sidebar **Layout** switch offers **All frames** (every decision in order) or **Step through** (Back, Forward and Play). Any run that is not a live measured run is shown under a red banner.

### Suggested first session once Xcode and the key are in place

```bash
uv run mapsagent doctor            # all PASS
uv run mapsagent doctor --api      # 3 small calls; confirms Box access on the account
uv run mapsagent slice             # one screen, real Maps frame
uv run mapsagent run --agent jev
uv run mapsagent run --agent baseline
uv run mapsagent metrics --split development
uv run streamlit run src/mapsagent/replay/app.py
```

## How it is put together

```
src/mapsagent/
  device/     simctl wrappers, Appium session, executor (act -> wait until the screen settles), Maps reset
  observe/    raw WebDriverAgent XML -> filtered, numbered controls (e1, e2, ...) for Jev
  agents/     baseline (screenshot -> pixel), structured.py (B and C over one shared candidate list), Jev v1, Box lookup
  models/     thin OpenAI and TypeSafe wrappers; every attempt is logged, retries are explicit
  grader/     four facts per turn from the raw tree; never imported by agents
  harness.py  reset -> turn 1 -> grade gate -> turn 2 -> grade; frozen-contract check
  metrics/    tables from saved traces only, with explicit denominators
  replay/     Streamlit same-input viewer
  frame_compare.py, grounding.py   paid offline comparisons on saved frames
config/       eval.v2 (eval.v1 kept for the old held-out batch), pricing.v1, grader rules, tasks (agent-visible), routes (grader-only)
```

Design rules that the tests enforce:

- **Grader isolation.** Nothing under `agents/` imports `grader/` or reads `config/routes/`; `tests/test_import_boundaries.py` fails if it does. No expected route or scripted click path enters candidate generation.
- **Same actions for both agents.** Both act through coordinate taps, typing and swipes on the same device, and both run under the same limits (20 actions, 120 s per turn).
- **Coordinates.** Accessibility rects and actions are in points. Screenshots are in pixels (3× on iPhone). The baseline answers in pixels of the downscaled image it was sent, which is converted to points. Box answers are fractions of the image, multiplied by the window size in points.
- **Traces.** Each run directory holds `meta.json`, `steps.jsonl`, `calls.jsonl`, `turns.json`, `grade.json` and the frames, accessibility snapshots and exact images sent. Everything is redacted before it is written.
- **Honest numbers.** Costs come from returned usage × `config/pricing.v1.yaml`. An unpriced model shows as "unknown". Spend per success with zero successes shows as "undefined". Confidence is shown only where the API returns one.

## Tests

```bash
uv run pytest -q        # 46 tests: grader fixtures, filter, geometry, candidates, B/C identical inputs, stopping, metrics, grounding hit rule, loops with stubbed models
uv run ruff check src tests
```

The grader fixtures in `tests/fixtures/grader/` are **synthetic**, generated from the fixture Maps state machine. Their rules in `config/grader_rules.v1.yaml` are hypotheses until they are checked against real Maps captures.

See `build_notes.md` for what was hard and `ATTRIBUTION.md` for sources.
