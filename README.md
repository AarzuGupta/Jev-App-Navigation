# When does an iPhone agent need to see the screen?

A screenshot agent looks at every frame and points at a pixel. Jev does not. It chooses among the controls the phone already exposes, and looks at the screen only when the control it needs is missing from that list.

This repo runs both on **Apple Maps** in a local **iPhone Simulator**, on one shared journey:

1. "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
2. "Change of plans. Show me the walk back."

A grader checks four facts on the finished screen: origin, destination, walking mode, and that a route is shown. The agents never see the grader or the expected route.

## How a step works

The phone is observed once. Legal actions are built once from that accessibility tree: tap a control, type into a field, scroll, dismiss the keyboard, done, or stuck. Models then differ only in how they pick.

```mermaid
flowchart TD
  goal[User goal] --> obs[Observe the simulator]
  obs --> tree[Accessibility tree]
  obs --> shot[Screenshot]
  tree --> actions[Build legal actions once]
  actions --> jev[Jev Choice]
  actions --> text[Structured LLM, no image]
  shot --> vision[Screenshot LLM, a pixel]
  jev -->|control missing from the tree| box[Jev Box]
  jev --> act[Tap, type, or swipe]
  box --> act
  text --> act
  vision --> act
  act -->|next step| obs
  act -->|turn ends| grade[Grade the route. Hidden from the agent.]
```

| Agent | What it is given | What it returns |
|---|---|---|
| Screenshot LLM | The screenshot | A pixel |
| Structured LLM | The same action list as Jev, and no image | One action id |
| Jev Choice | That same action list | One action id, from a TypeSafe Choice |
| Jev Choice + Box | Choice, then a screenshot only for a missing control | A rectangle, tapped at its center |

Choice is the whole decision when the control is already on screen. Box is the exception, not the loop.

## Use it

macOS with Xcode 16.4+ and an iOS 18 simulator, [uv](https://docs.astral.sh/uv/), Node 24, and Appium 4 with the XCUITest driver. API keys for TypeSafe (Choice and Box) and OpenAI.

```bash
uv sync
cp .env.example .env          # TYPESAFE_API_KEY, OPENAI_API_KEY, BASELINE_MODEL, SIMULATOR_UDID
uv run mapsagent doctor       # free local checks
uv run mapsagent prepare      # boot the simulator, set the Ferry Building, launch Maps
```

In the Simulator, once: dismiss Maps prompts, set English (US), and clear Recents. Start Appium and leave it running (`appium` on Node 24). The first session builds WebDriverAgent.

```bash
uv run mapsagent run --agent jev_choice          # paid
uv run mapsagent run --agent structured_llm      # paid, same actions, no image
uv run mapsagent run --agent baseline            # paid, screenshot to a pixel
uv run streamlit run src/mapsagent/replay/app.py # free, from saved runs
```

| Command | What it does |
|---|---|
| `doctor` | Local checks. `doctor --api` adds one small OpenAI call, one Choice call, and one Box call. |
| `prepare` | One-time simulator setup. Not part of a timed run. |
| `run --agent baseline\|structured_llm\|jev_choice\|jev_choice_box\|jev` | One agent, one journey. Default journey is `dev-ferry-citylights`. |
| `slice` | One screen: filtered controls, a baseline tap, a Choice, and a Box probe. |
| `frame-compare --run DIR` | Same saved decision, structured LLM against Choice. No device. |
| `grounding` | Screenshot LLM against Box on the annotated frames in `grounding/`. No device. |
| `notree` | Choice with no accessibility tree. Box runs only when the choice is to look. |
| `metrics` | Rebuild `results/` from saved traces. Free. |
| `eval` | Held-out batch. Refuses to run until `freeze` locks the contract. |

`runs/` stays on disk and out of git. The replay's Play view uses `recordings/way-there-side-by-side.mp4` only when that file is present locally.

Saved numbers are in `results/`. What was hard is in `build_notes.md`. Sources are in `ATTRIBUTION.md`.

```bash
uv run pytest -q
uv run ruff check src tests
```
