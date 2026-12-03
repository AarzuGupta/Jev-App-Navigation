# Attribution

## Sources

- **TypeSafe / Jev documentation and the `typesafe-sdk` package (0.7.6):** the `system_one` request shape; the Choice, Box and Noul answer types; the Box image requirements (`jev-1.14.0`, the `TypeSafe-Danger-Zone-Images` header, 280–1568 px per side); pricing; and the documented "jaggedness" caveats (option-order sensitivity, long-context degradation).
- **`typesafe-computer-use` (reference repo):** ideas reused, code not copied: several Choice questions in one request (action kind vs. target), offering only executable actions, row context for duplicate labels, an "already tried on this screen" list, signature-based stall and loop detection, and an import-boundary test that keeps the grader away from the agent.
- **`typesafe-mario` (reference repo):** ideas reused: structured JSON state, a Choice over legal actions, JSONL logging of the full distribution, and a dashboard that shows the alternatives next to the chosen action.
- **OpenAI Responses API docs** (structured outputs with a strict JSON schema, image input) and the **OpenAI pricing page** (platform.openai.com/docs/pricing, retrieved 2026-12-02). Prices are recorded with their sources in `config/pricing.v1.yaml`.
- **Appium XCUITest driver docs:** `mobile: tap`, `mobile: dragFromToForDuration`, and the page-source format.
- **Apple `simctl`:** `location set`, `privacy grant`, `status_bar override`, `ui appearance`.
- Libraries: Appium-Python-Client, openai, Pillow, pydantic, PyYAML, Streamlit, pytest, ruff.

Apple Maps is used unmodified as the target app through the simulator UI. No Maps data is redistributed. Saved frames under `runs/` are local and git-ignored.

## How Cursor helped (honest note)

The code, configs, tests and these documents were written with Cursor's agent (Claude) over one long session: first a plan, then implementation. In practice:

- **What it did well:** it scaffolded the repo structure, wrote most modules and the tests, and kept the constraints visible: grader isolation, no invented numbers, and fixtures labelled as fixtures. It ran the checks (`pytest`, `ruff`, `doctor`, a real OpenAI smoke call, a headless Streamlit test, and a browser screenshot of the replay) and fixed what they caught. Examples: a wrong expected value in one test, keyboard keys being counted under the wrong drop reason, a replay slider that ignored the step buttons, a broken metrics table when there are zero runs, and lint findings.
- **Where I had to stay skeptical:**
  - Several "facts" needed checking against the installed packages rather than being taken from memory: the SDK retry default, Appium's Node engine range, and the model ID the API actually returns.
  - One `doctor` run inside Cursor's sandbox reported the Appium driver as missing. It passed when run outside the sandbox, so it was a tooling artifact, not a machine problem.
- **What it could not do:** install Xcode, supply the TypeSafe key, or produce live Maps traces. Everything that depends on them is marked as not run, rather than simulated.
