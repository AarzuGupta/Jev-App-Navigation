# Apple Maps, same task

GPT-6.2 Sol and Jev each drive **Apple Maps** in a local **iPhone Simulator**. Every test below gives both the same input. The numbers are correctness, latency, and cost from saved traces. Cost is reported usage times `config/pricing.v1.yaml` (retrieved 2026-12-02).

The task has two turns:

1. "I'm at the Ferry Building in San Francisco. Show me walking directions to City Lights Bookstore."
2. "Change of plans. Show me the walk back."

```mermaid
flowchart TD
  goal[Same goal] --> obs[Same screenshot and accessibility tree]
  obs --> actions[Same legal actions]
  actions --> sol[GPT-6.2 Sol]
  actions --> jev[Jev]
  sol --> act[Same phone actions]
  jev --> act
  act --> obs
  act --> grade[Same grader]
```

The grader checks origin, destination, walking mode, and that a route is shown. Neither model sees the grader or the expected route.

## Same journey

One live run of the development route. Both received the goal, the history, the screenshot, and the same action list.

| | GPT-6.2 Sol | Jev Choice, jev-1.14.0 |
|---|---|---|
| Journey | Pass | Fail |
| Way there | Pass | Pass |
| Way back | Pass | Fail. Declared done. From was still My Location and To was still City Lights. |
| Wall clock | 137.0 s | 53.2 s |
| Model time, sum of calls | 36.6 s | 1.52 s |
| Median call | 1.92 s | 0.13 s |
| Cost | $0.209 | $0.00332 |
| Calls | 18 | 11 |

Runs `20261203T115202-structured_llm-dev-ferry-citylights` and `20261203T115438-jev_choice-dev-ferry-citylights`. One run each, on the development route, not a held-out batch.

## Same decision

One saved screen, the request to walk back, 71 legal actions, three repeats. Nothing was tapped. Both chose the same action every time: type "Ferry Building" into the To field.

| | GPT-6.2 Sol | Jev Choice, jev-1.14.0 |
|---|---|---|
| Same action | 3/3 | 3/3 |
| Median latency | 1.65 s | 0.16 s |
| Cost, 3 calls | $0.0142 | $0.00083 |

`runs/frame-compare/20261202T224625`. The first GPT-6.2 Sol call cost $0.0127. The two cached repeats cost $0.00077 each. Each Jev call cost $0.00028.

## Same image, point at a control

Five saved screens, three repeats. Both received the same image and the same description. A hit is a point inside the annotated target.

| | GPT-6.2 Sol | Jev Box, jev-1.14.0 |
|---|---|---|
| Hits | 15/15 | 15/15 |
| Median latency | 2.24 s | 0.12 s |
| Cost, 15 calls | $0.0186 | $0.0021 |

`grounding/results/20261203T020844`. Five screens, so this is the result on that set.

## Use it

macOS with Xcode 16.4+ and an iOS 18 simulator, [uv](https://docs.astral.sh/uv/), Node 24, and Appium 4 with the XCUITest driver. API keys for TypeSafe and OpenAI.

```bash
uv sync
cp .env.example .env          # TYPESAFE_API_KEY, OPENAI_API_KEY, BASELINE_MODEL, SIMULATOR_UDID
uv run mapsagent doctor
uv run mapsagent prepare      # boot the simulator, set the Ferry Building, launch Maps
```

In the Simulator, once: dismiss Maps prompts, set English (US), and clear Recents. Start Appium and leave it running (`appium` on Node 24). The first session builds WebDriverAgent.

```bash
uv run mapsagent run --agent jev_choice
uv run mapsagent run --agent structured_llm
uv run streamlit run src/mapsagent/replay/app.py
```

| Command | What it does |
|---|---|
| `doctor` | Local checks. `doctor --api` adds one OpenAI call, one Choice call, and one Box call. |
| `prepare` | One-time simulator setup. Not part of a timed run. |
| `run --agent baseline\|structured_llm\|jev_choice\|jev_choice_box\|jev` | One agent on `dev-ferry-citylights`. |
| `frame-compare --run DIR` | Both models on one saved decision. No device. |
| `grounding` | Both models on the annotated frames in `grounding/`. No device. |
| `metrics` | Rebuild `results/` from saved traces. |

`runs/` stays on disk and out of git. What was hard is in `build_notes.md`. Sources are in `ATTRIBUTION.md`.

```bash
uv run pytest -q
uv run ruff check src tests
```
