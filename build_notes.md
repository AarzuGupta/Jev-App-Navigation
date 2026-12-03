# Build notes: what made this hard to build

These notes cover only bottlenecks that actually happened. Each entry gives its evidence and says whether the cause is **confirmed** or a **hypothesis**.

The investigation categories (missing candidates, duplicate labels, useful structure lost to filtering, underspecified Box target, stale coordinates, pixel-to-point errors, premature done, action loops, extra network calls) are instrumented in the traces. Observed so far on live Apple Maps runs:
- a missing control: the ≡ drag handle (#12);
- structure lost to filtering: the From/To roles (#10);
- a false finish: the navigation screen in run 1 (#9, #11);
- action loops on the return turn (#12);
- slow reads that stalled settling (#11);
- a harness check that wrongly refused 16 of 20 held-out runs (#17, the bottleneck write-up).

The three-condition design and its results are in #18; the screenshot grounding test is in #19.

The rest are listed under "Not yet observed" at the end.

---

## 1. The project could not start on this Mac: no Xcode

- **Expected:** a Mac that runs Python and Node can run the iPhone Simulator.
- **What happened / how noticed:** `mapsagent doctor` failed at `xcode-select`, which points at `/Library/Developer/CommandLineTools`. All simulator, Appium-server and session checks are skipped because of it. The disk had 37 GiB free (`df -h /`), which is tight for a full Xcode install plus an iOS runtime.
- **Evidence:** `doctor` output: `[FAIL] xcode-select  points at /Library/Developer/CommandLineTools (Command Line Tools)`. The simulator, Appium server, XCUITest session, screenshot, accessibility tree, viewport and coordinate tap checks all show `[SKIP] ... blocked by Xcode check`.
- **Confirmed or hypothesis:** confirmed.
- **What changed:** `doctor` checks in dependency order and names the *first* failing check instead of printing a wall of downstream errors. The offline track was built in parallel: trace schema, redaction, grader, metrics, replay and a fixture state machine. Status: **resolved.** Xcode 16.4 is installed, and on 2026-12-02 `doctor` passed all 26 checks.
- **How to teach it:** before anything else, run `xcode-select -p` and check free disk space. Command Line Tools alone are not enough for `simctl` or WebDriverAgent.

## 2. Appium 4 silently needs a newer Node than the one on PATH

- **Expected:** `npm i -g appium` on the default Node just works.
- **What happened / how noticed:** the default Node (v23 at the time) does not satisfy Appium 4's `engines` field (`^22.22.2 || ^24.15 || >=26`). The `appium` launcher uses whichever `node` is first on PATH, so a working install can still fail at launch.
- **Evidence:** the npm registry metadata for `appium@4.0.2`, and the install itself, which needed `PATH=/opt/homebrew/opt/node@24/bin:$PATH` to add the `xcuitest` driver (13.8.5). `doctor` now reports the node it found: `[PASS] node for appium  /opt/homebrew/opt/node@24/bin/node v24.23.0`.
- **Confirmed or hypothesis:** confirmed.
- **What changed:** `NODE_BIN_DIR` in `.env.example`. `doctor` checks the node that Appium will actually use and warns about a mismatched node on PATH. The README starts Appium with node@24 first on PATH.
- **How to teach it:** for a Node CLI, check `engines` and the shebang, not just whether the install succeeded.

## 3. The TypeSafe SDK retries silently by default (hidden network calls)

- **Expected:** one `system_one(...)` call is one HTTP request, so call counts and cost per attempt in the results match what was sent.
- **What happened / how noticed:** while writing the call wrapper I inspected the SDK signatures. `RetryPolicy` defaults to `max_retries=2` with backoff, retrying on timeouts, connection errors and some HTTP statuses. A single logical call could therefore be up to three requests that the trace would never see. That would distort the "extra network calls offset image savings" comparison.
- **Evidence:** `typesafe-sdk` 0.7.6: `inspect.signature(typesafe_sdk.RetryPolicy)` returns `(max_retries: int = 2, backoff_initial: float = 0.5, backoff_max: float = 5.0, ..., timeout: float | None = 30.0)`.
- **Confirmed or hypothesis:** the default is confirmed from the SDK. Whether retries actually fire against the live API is not observed, because no key was available.
- **What changed:** `JevClient` builds the client with `RetryPolicy(max_retries=0)` and does one explicit retry on transient errors. Each attempt is its own `ModelCall` row with an `attempt` number, so retries show up in the call counts and cost. The OpenAI client is likewise created with `max_retries=0`. Fixed by design, but not yet exercised live.
- **How to teach it:** when cost or call counts are a result, disable library retries and retry where you log. Check every SDK client constructor for a retry default.

## 4. The baseline answered "finish" when the instruction was phrased as a question

- **Expected:** for the one-screen slice, asked "Which control should be tapped to start searching for a place?", the baseline would tap the search field.
- **What happened / how noticed:** the slice check `expected a tap` failed. The model returned `action: "finish"`, but its own `reason` described the tap it should have made.
- **Evidence:** `runs/slice-20261202T203147/slice_report.json`, mode **offline-fixture**, on a synthetic placeholder frame, not Apple Maps. `gpt-6.2-sol`, 1,701 input / 46 output tokens: `{"action": "finish", "x": null, "y": null, "reason": "Tap the “Search Maps” field near the bottom of the screen."}`. After the baseline instruction was changed to the imperative "Start searching for a place.", `runs/slice-20261202T203203/slice_report.json` shows `{"action": "tap", "x": 192, "y": 1140}` on the 723×1568 image. That maps to (104.4, 619.4) pt, inside the field's accessibility rect (16, 600, 361×44).
- **Confirmed or hypothesis:** **hypothesis.** It is one call before the change and one after (n = 1 each), on a fixture frame. The cause may be the question phrasing ("answer, then finish") or plain sampling variation.
- **What changed:** the slice gives the baseline an instruction, not a question; the journey turns are already instructions. The baseline's `finish` is never trusted anyway: the grader checks the final screen, and a `finish` on a wrong screen counts as a false finish.
- **How to teach it:** log the model's `reason` next to its `action`. Here the reason was right and the action was wrong, which you only see if both are logged.

## 5. No TypeSafe key at first, so Jev and Box were untested live

- **Expected:** `doctor --api` makes one Choice call and one Box call to confirm access, including the `TypeSafe-Danger-Zone-Images` header and `jev-1.14.0`.
- **What happened / how noticed:** `runs/smoke-20261202T202923/smoke_report.json` contains `"jev_choice": {"ok": false, "error": "TYPESAFE_API_KEY is not set"}`, and the same for `jev_box`. The OpenAI call in the same smoke run succeeded.
- **Confirmed or hypothesis:** confirmed (environment).
- **What changed:** once the key was added, `runs/smoke-20261202T212858` ran all three calls on a **real Apple Maps home screen**, captured through Appium:
  - **Choice:** returned `jev-1.14.0`; 2,430 input / 192 output tokens; 0.12 s. It picked the search field `e11`.
  - **Box:** accepted the 723×1568 downscaled frame with the images header; 3,242 input / 36 output tokens; 0.33 s. It returned a box centred at (172.9, 506.9) pt, confidence 0.77, with the paired Noul "visible" at 0.99.
  - **Baseline:** returned `gpt-6.2-sol`; 1,694 input / 39 output tokens; 3.5 s. Its tap (105.5, 504.8) pt was on the same field.
  
  Status: **resolved.**
- **How to teach it:** make `doctor --api` the very first paid step. It costs about \$0.004 and fails with a specific message.

## 6. `prepare` set the simulated location, but Maps showed Durham, NC

- **Expected:** after `mapsagent prepare`, which sets the location and then launches Maps, the blue dot would be at the Ferry Building.
- **What happened / how noticed:** a screenshot of the freshly created simulator showed the dot at Duke University, Durham. Running `simctl location set` again changed nothing visible until Maps was terminated and relaunched. The relaunch then raised a new system alert, "Allow widgets from 'Maps' to use your location?", plus a "Looking for Traffic Info?" tip. After those were dismissed, setting the location and relaunching Maps put the dot at the Ferry Building.
- **Evidence:** simulator screenshots taken at the time (not kept in the repo), and `runs/doctor/doctor_screenshot.png`, which shows the dot at the Ferry Building.
- **Confirmed or hypothesis:** the symptom is confirmed. The cause is a **hypothesis**: on a first boot, Maps may ignore a simulated location until location consent and first-launch prompts are resolved, or until it relaunches.
- **What changed:** the per-run reset already terminates Maps, sets the location and relaunches it. The README's one-time manual prep now has to include dismissing these prompts. A start-state check that the dot is near the expected origin would be a stronger guard; it is not built yet.
- **How to teach it:** after any simulator setup, look at a screenshot before trusting a command that reported success. `simctl` exits 0 even when the app has not applied the change.

## 7. The first WebDriverAgent session took 261 s

- **What happened:** `doctor` reported `xcuitest session opened in 261.4s` on the first session, which includes the WDA build. This is far longer than one 120 s turn budget.
- **Confirmed:** yes, from `doctor` output.
- **What changed:** session start time is not counted in agent time; the turn clock starts after reset. Always run `doctor` once after a reboot or Xcode update, before any timed runs.

## 8. Choice probabilities saturate on an easy screen (observation, not a failure)

- **What happened:** on the Maps home screen, the Choice for "which control starts a search" returned probability 1.0 for the search field and 0.0 for all 19 other controls (`runs/smoke-20261202T212858/smoke_report.json`).
- **Why it matters:** a distribution like this carries no uncertainty signal, so the `low_target_probability` → visual lookup rule (0.35) will only trigger on genuinely ambiguous screens. Whether that happens on the route card (the swap control, mode buttons) is still unobserved.
- **Confirmed or hypothesis:** the 1.0 / 0.0 output is confirmed for one call. How often it happens elsewhere is unknown.

## 9. The grader's guesses were wrong on the first real capture

- **Expected:** the grader rules written from documentation (endpoint order by vertical position; "route displayed" requires a Go button) would recognise a correct Maps route screen.
- **What happened / how noticed:** in the first live Jev run, the outbound screen after tapping Walk was correct by eye. The grader failed it:
  - **Origin and destination:** it matched "City Lights Bookstore" on the map pin (`WayPointInfo-0`, y = 193) instead of the destination row (y = 557), and concluded the route was "reversed".
  - **Route displayed:** it marked this needs_review because iOS 18 walking routes show "Steps", not "Go".
- **Evidence:** `tests/fixtures/grader/real/ios18_outbound_walk_route.xml` (copied from `runs/20261202T212958-jev-dev-ferry-citylights/ax/t1_s09_pre.xml`).
- **Confirmed or hypothesis:** confirmed.
- **What changed:**
  - The grader reads the route rows' `placeholderValue="From"` / `"To"` fields first, and ignores map annotations (`VKPointFeature`, `WayPointInfo`).
  - A visible `RouteOverviewCell` with a duration counts as a displayed route.
  - Three regression tests use real captures: the correct outbound screen passes; the same screen graded as the return fails; the turn-by-turn navigation screen fails.
- **How to teach it:** grader rules are hypotheses until one real positive and one real negative capture pass through them.

## 10. The filter hid the "From" / "To" roles from Jev (structure lost during filtering)

- **What happened:** on the return turn, Jev repeatedly edited a stop without knowing which one it was. Its control list showed two text fields valued "My Location" and "City Lights Bookstore", but not that one is From and the other To. The filter showed a placeholder only when a field was empty, and in Maps these filled fields name their role *only* through their placeholder. The grader read that placeholder, but the agent never saw it.
- **Evidence:** `runs/20261202T213647-jev-dev-ferry-citylights/obs/t2_s01_observation.json`: e32 has `"placeholder": "From"` in the parsed control, but the Choice option text omits it.
- **Confirmed or hypothesis:** the omission is confirmed. Its effect on behaviour is a hypothesis: the next run still edited the wrong stop (#12).
- **What changed:** placeholders are kept whenever they differ from the value and label, in options and in action history (`Control.short()`). There is a regression test on the real capture.
- **How to teach it:** diff what the grader reads against what the agent is shown. Any field the grader depends on but the agent never sees is a bug.

## 11. Two bad settings: a slow WebDriverAgent wait, and a done threshold that rejected correct screens

- **Slow reads:** in one step, the action took 10.7 s and settling took 88.5 s, although settle is capped at 2 s. One `page_source()` call blocked while WDA waited for Maps to stop animating, and the cap is only checked between reads. *Fix:* the session sets `waitForIdleTimeout: 1` and `animationCoolOffTimeout: 0.5`. In the next run the slowest step took 6.7 s. Confirmed: `runs/20261202T213954-…` vs `runs/20261202T214456-…`, `timings` in `steps.jsonl`.
- **Done threshold:** on two correct screens Jev's goal-met Noul was 0.65: the outbound route in run 1, and the reversed route at step 14 of `runs/20261202T213954-…`, where the grader passes the screen. The 0.8 gate rejected the second one, and the fallback tap moved off the correct screen. Meanwhile, on the wrong navigation screen in run 1, before the prompt change, goal-met was 0.92–0.94. *So goal-met does not cleanly separate right from wrong screens.* Fix: threshold 0.8 → 0.6, a development-route change made before the freeze. This rests on few data points.

## 12. Return turn: iOS 18 has no swap button, and Jev cannot reverse the route by editing

- **Expected (plan):** reversing would use a swap control, possibly unlabeled, which Box would find.
- **What happened:**
  - **No swap button.** iOS 18.6 Maps has none. The route rows have ≡ drag handles instead, and **the handles are not in the accessibility tree at all**.
  - **Box behaved correctly.** Jev's `swap_endpoints` lookup came back "not visible" (Noul) every time, and the step became a logged no-op, never a hallucinated tap. Seven lookups were rejected across runs.
  - **Editing instead of dragging failed.** Jev reversed by editing the stops. In four runs it never completed the reversal. It kept reopening the **From** stop and typing "Ferry Building" or "City Lights Bookstore", and never opened **To**. At one point both stops were City Lights Bookstore. In the latest run it chose the From field over the To field six times. Where the two were close, the margin was small (for example From 0.44 vs To 0.36), with From listed first.
  - **The screenshot baseline passed turn 2 in one action.** It swiped up from the ≡ handle of the City Lights row ("Move City Lights Bookstore above My Location to reverse the walking route."). The run: `runs/20261202T215134-baseline-dev-ferry-citylights`.
- **Confirmed or hypothesis:** the missing handle and the baseline's drag are confirmed. That Jev's From-preference is option-order bias is a **hypothesis**.
- **Why it matters for the talk:** this is the direct answer to "when does an iPhone agent need to see the screen?" On this route, the one control that reverses directions exists only in pixels.

## 13. Recents leak between runs

- **What happened:** the second Jev run was refused by the start-state check. Recents showed "City Lights Bookstore, From My Location", a one-tap shortcut to turn 1's answer left by the previous run.
- **Evidence:** `runs/20261202T213520-jev-dev-ferry-citylights/meta.json` → `infra_failures`.
- **What changed:** the per-run reset swipe-deletes every Recents cell through the UI, before the agent starts, and records `recents_cleared` in the start evidence. The check then runs again. Confirmed working in every run since.

## 14. Drag lookup added for the ≡ handle (a limitation of the comparison)

- **What changed:** after #12, Jev's lookup list gained two entries: the drag handle on the start row and on the destination row. A new Choice decides what to do with the found control: tap, drag up or drag down. Drags use the baseline's swipe primitive. There is a unit test with stubbed responses.
- **Limitation:** these entries were added **after** seeing this route's UI on the development route, so Jev's lookup list is partly fitted to it. The baseline needed no change. Any Jev success on the return turn should be read with that in mind.
- **Status:** exercised, never as a drag. In `runs/20261202T220855-jev-dev-ferry-citylights` (Jev v1), turn 2, step 7, the lookup found `start_row_handle`, but the action Choice picked **tap**, not drag. In the saved-frame follow-up (`runs/frame-compare/20261202T224625`), C+box chose the handle lookup in 1 of 3 repeats. Box found it (confidence 0.51, visible 0.86, accepted), but again with "tap". No run has yet reversed the route this way.

## 15. Tap point on a container cell, and wrong visibility flags

- **Tap point.** Jev tapped a search result at the centre of its cell: (196.5, 218.5). That point lies inside the nested "Featured in 4 Guides" button (x 56–218, y 217–236), which opened a Guides sheet. Earlier turn-1 passes had escaped this sheet with "close", landing on the search list, which shows a Directions button. *Fix:* a tap point inside the chosen control that avoids smaller nested tappables. Regression test on the real capture `tests/fixtures/grader/real/ios18_search_result.xml`.
- **Visibility.** With the tap fixed, the real place card opened. Its directions button is labelled "6 min, driving" (internal name `ActionRowItemTypeDirections`), and WDA reported it, the card's Close and other card buttons as `visible="false"` while an "Add to Your Library" tip overlapped the card. The filter dropped them, so the directions control was missing from Jev's list. *Fix:* keep accessible buttons that are on screen even when `visible="false"`, and add one shared convention for both agents: "on a place card, the button labelled with a travel time opens directions."
- **Confirmed or hypothesis:** both are confirmed from the raw XML and screenshots. A fixture test that had assumed "invisible means hidden" was changed to mark its hidden node non-accessible too.

## 16. Agents change persistent Maps state, and the result list varies between runs

- **Persistent state.** One Jev run tapped "add" on a place card, which pinned City Lights Bookstore to the Home card's Library row. The next run's start check refused to start. *Fix:* the reset also unpins Library places (long-press, then "Unpin") and records `library_unpinned`. This worked in `runs/20261202T220509-…`.
- **List variance.** The same search ("City Lights Bookstore") returned a result row **with** Look Around / Directions buttons in some runs and **without** them in others. In the second layout, a tap on the address line, outside the Guides link's rectangle, still opened the Guides sheet (`runs/20261202T220509-…`, step 2: tap at (178.5, 184.5) pt; the Guides link is at y 197–216). The cause is **unknown**. Possibilities: the layout changed between observation and tap, or the whole row opens Guides in this variant.
- **Effect:** turn 1, which passed four times, failed in the last three Jev runs at this step. Jev landed on the Guides sheet and chose to scroll or declare stuck instead of closing it.

## 17. Bottleneck write-up: the start check refused 16 of 20 held-out runs (map labels counted as Recents)

This is the bottleneck chosen for the write-up: one real failure, its trace, the fix, and what happened next.

- **What happened:** the first held-out batch, `runs/eval-20261202T221218`, finished in 6.6 minutes instead of about an hour. **16 of its 20 runs never started an agent.** All four runs of each of these four pairs were refused: `ho-unionsq-yerbabuena`, `ho-oraclepark-salesforcepark`, `ho-dolorespark-missiondolores` and `ho-dragongate-coittower`. Only `ho-ghirardelli-pier39` ran.
- **Trace:** each refused run's `meta.json` has an `infra_failures` entry, "start state not equivalent: …". For example, `runs/eval-20261202T221218/20261202T221222-jev-ho-unionsq-yerbabuena/meta.json` lists `'recents_leak': ['Dragon Gate', 'Union Sq', 'Union Square']`. Its `ax/start.xml` shows where these came from: map annotations, not Recents rows. One node is `<XCUIElementTypeOther name="VKPointFeature" label="Dragon Gate" …>`; another is `<… name="VKPointFeature" label="Apple Union Square" …>`. These are points of interest drawn on the map near the simulated start location. The other pairs show the same thing: "Oracle Park", "Mission Dolores" and "Union Square" are map labels near their own start points.
- **Cause (confirmed):** `start_evidence` in `src/mapsagent/device/reset.py` matched every journey's place names against the labels of *all* on-screen controls. Map annotations name nearby places, so any start location near another journey's place was refused. The dev route never hit this because nothing near the Ferry Building matched.
- **Fix:** skip controls of node type `Other` (map annotations) in the leak check. Recents rows are cells and buttons, so they are still checked.
- **After the fix, offline first:** I re-ran the check on all 20 saved `ax/start.xml` files from the refused batch, and all 20 now pass. The two dev runs that *really* had leftover state are still refused: `runs/20261202T213520-…` (a Recents row) and `runs/20261202T220226-…` (a Library pin). Both still report `['City Lights', 'City Lights Bookstore']`.
- **After the fix, live:** the four refused pairs were rerun with `eval --only …` as `runs/eval-20261202T221907`. **0 of 16 runs were refused,** and all 16 have graded journeys. The metrics count refused starts separately (`refused_starts_excluded`) and leave them out of every rate, so the 16 refusals don't count as agent failures.
- **Cost of the bug:** almost none in model spend, because refused runs make no model calls. The cost was time: about 25 minutes for the rerun, plus a batch that looked complete when it wasn't. I caught it only because the batch was too fast.

## 18. eval.v2: three conditions (A screenshot LLM, B structured LLM, C Jev Choice)

- **Why:** comparing A with Jev v1 mixes two variables: the input (pixels vs. controls) and the model (OpenAI vs. Jev). B separates them by using the same model as A on the same structured input as C.
- **What each condition gets:**
  - **A** (`baseline`) is unchanged: a screenshot at every decision. `baseline.py` and its prompt text are byte-identical to eval.v1.
  - **B** (`structured_llm`) uses the same `BASELINE_MODEL` and reasoning effort as A, text only. It returns one candidate id through a strict JSON schema whose only field is an enum of the ids.
  - **C** (`jev_choice`) is one Jev Choice whose criteria are the same ids and descriptions.
- **One candidate list per state:** `src/mapsagent/agents/structured.py:build_candidates` runs once per state. B and C receive the same state (conversation, latest request, filtered controls, previous actions, already-tried list), instructions, candidate ids, descriptions and order, including `done` and `stuck`. Each candidate's device action is fixed when the list is built, so the shared executor does the same thing whichever model picks it. `tests/test_structured.py::test_b_and_c_receive_identical_candidate_lists` asserts that the enum, the criteria, the descriptions, the state and the instructions are identical, and that neither gets an image.
- **Same rules for both:** B and C use the same executor, grader, stopping rules and limits as A. B's one retry on an invalid id uses the same `baseline_max_retries` as A, and the Jev client retries transient errors once.
- **Box is off in the primary B-vs-C comparison.** `jev_choice_box` (C+box) adds lookup candidates and is reported separately. Its row-handle drag entries carry the #14 limitation.
- **Differences from Jev v1:** C has no `goal_met` done gate and no low-probability → Box rule. Both were Jev-only extras that B could not have.
- **Contract:** `config/eval.v2.yaml`, frozen in `config/FROZEN.yaml`. The eval.v1 freeze is kept in `config/FROZEN.v1.yaml`. Held-out runs made under v1 (A vs Jev v1) are labelled `contract: eval.v1` in `results/heldout_eval_v1/` and are not mixed with v2 data.
- **Saved-frame comparison:** `mapsagent frame-compare` output is in `runs/frame-compare/20261202T224625`. The frame is the real turn-1 end state of `runs/20261202T220855-jev-dev-ferry-citylights`: the outbound walking route on screen, with "Show me the walk back." as the new request. There are 71 candidates and no device actions. **Both B and C picked the same candidate in all 3 repeats:** `a54`, type "Ferry Building" into the **To** field. That is a sensible first edit, but it is only half of a reversal; the From field still says My Location.

  | | B: structured LLM (gpt-6.2-sol) | C: Jev Choice (jev-1.14.0) |
  |---|---|---|
  | pick | a54, a54, a54 | a54, a54, a54 |
  | probability of the pick | not returned by the API | 0.36, 0.31, 0.33 (runner-up a56 "Ferry Building in San Francisco" → To, 0.15–0.22) |
  | latency | 1.82 s, 1.65 s, 1.51 s | 0.16 s, 0.09 s, 0.19 s |
  | usage per call | 6,266 input / 14 output tokens (6,263 cached on repeats 2–3) | 6,570 input / 649 output |
  | est. cost per call | $0.01267 uncached; $0.00077 cached | $0.00028 |

  The overlay, `runs/frame-compare/20261202T224625/overlay.png`, shows the selected To row outlined on the phone screen for each condition.
- **Full journeys on the development route (not held-out):** each agent followed its own choices and was graded independently. Table: `results/dev_eval_v2/results.md`.
  - B `runs/20261203T005334-structured_llm-dev-ferry-citylights`: both turns verified pass (turn 1 6 actions, 41.6 s; turn 2 4 actions, 33.4 s). B reversed the route by typing Ferry Building into To and City Lights into From. The final frame shows City Lights → Ferry Building, walking, 19 min.
  - B `runs/20261203T005501-structured_llm-dev-ferry-citylights`: both turns verified pass (3 + 4 actions, 24.2 s + 31.7 s).
  - C `runs/20261203T020108-jev_choice-dev-ferry-citylights`: turn 1 verified pass (6 actions, 30.6 s, $0.0015; it closed a Guides sheet it had opened). **Turn 2 was not recorded**: the operator's tooling killed the harness process mid-turn. This is not an agent outcome, and it is noted in the run's `meta.json`. C's return turn is therefore **unmeasured** under eval.v2.
  - No eval.v2 held-out batch was run.

## 19. Grounding test: vision LLM vs Jev Box on the same image and description (offline, saved frames)

- **Set:** `grounding/annotations.v1.yaml`, five real frames copied from earlier runs. It has two easy targets (search field, Walk button), one ambiguous target (the Coit Tower result row, whose nested "Featured in 3 Guides" link is excluded), and two divergence screens: the Guides sheet close button (#18 divergence evidence) and the route's start-row ≡ handle (#12, #14). Target bounds come from the accessibility tree. The handle is not in that tree, so its bounds are the row area right of the text field, with the glyph checked visually. The annotations were committed (`9082be8`) **before either model was called**. `grounding/annotations_check.png` draws them.
- **Method:** `mapsagent grounding --repeats 3`. Both models get the same `prepare_for_model` image (1568 px long side) and the same description string. The vision LLM is `BASELINE_MODEL` with a strict `{x, y}` schema in sent-image pixels. Jev Box is the agent's own `box_lookup` (Box plus companion Noul). Both are normalized to screenshot pixels. A hit is a centre inside the target and outside the excluded rect. Call order alternates.
- **Result** (`grounding/results/20261203T020844/results.json`, overlays `overlay_<id>_r<n>.png`):

  | | Vision LLM (gpt-6.2-sol) | Jev Box (jev-1.14.0) |
  |---|---|---|
  | hits | 15/15 | 15/15 |
  | median latency | 2.24 s | 0.12 s |
  | total cost (15 calls) | $0.0186 | $0.0021 |
  | cost per call | $0.0031 first call per frame, about $0.0003 on repeats (OpenAI image cache) | about $0.00014 |
  | confidence | none returned | Box 0.74–0.83 on four targets; 0.28–0.39 on the ≡ handle |

- **What it shows:** on these five screens, locating the control was not the difference. Both models found every target, including the ambiguous row and the handle that is missing from the accessibility tree. Jev Box was faster and cheaper per call. Its confidence on the handle was low: in repeat 3 it fell below the agent's acceptance threshold (0.28), so the C+box agent would **not** have tapped it even though the centre was a hit. This set is small (5 frames), so it does not support a general accuracy claim. It is separate from journey results.

---

## Design constraints taken from documentation (not failures)

- **Image size.** Box takes images between 280 and 1568 px per side. The simulator's iPhone 16 screenshot via Appium is 1178×2556 px for a 393×852 pt window, so the ratio is 2.997 px/pt, not exactly 3. The scale is therefore computed from the actual sizes, never hard-coded. Both agents get the same downscaled 723×1568 frame, and coordinates are converted back to points. Verified live for both the baseline tap and the Box centre on the real home screen.
- **Box has no "not found" output.** It always returns a box, so each Box question is paired with a Noul "is it visible?" question. A Box answer is used only if visibility ≥ 0.5 and confidence ≥ 0.3; otherwise the step is a logged no-op, never a tap. Untested live.
- **Choice option order.** Choice is known to be sensitive to option order. Controls are listed in reading order with their region and row context. Shuffling the options is a planned consistency check (extension E5), not built.

## Not yet observed (instrumented, waiting for live runs)

| Category | Where it would show up |
|---|---|
| Duplicate labels | `beside` and `context` fields in the filtered observation (`obs/`) |
| Stale coordinates after card animation | `settle_s` per step; pre and post frames side by side in the replay |
| Pixel-to-point error | tap dot vs. control rect in the replay overlay (none seen so far) |
| Extra calls offsetting image savings | `model_calls`, `images_sent`, tokens and cost per agent in `results.md`. Not measurable until Jev completes a journey. |
