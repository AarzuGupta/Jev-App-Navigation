> **Note (added by hand after generation):** development route only, not a held-out batch. Jev Choice run 20261203T020108 is partial: turn 2 was not recorded because the harness process was killed mid-turn by the operator's tooling, so its journey "0/1" is not an agent failure. Only its turn 1 is a complete measurement. The held-out eval.v1 table is in `results/heldout_eval_v1/`.

# Results (all splits)

Runs: 3; modes: live; pricing: pricing.v1 (retrieved 2026-12-02). Costs are estimates from reported usage.

`spend_per_success_usd` = total spend of all started attempts (failed ones included) / verified successes. Refused starts (the agent never ran) are excluded from every rate and counted separately.

| metric | jev_choice | structured_llm |
|---|---|---|
| condition | C: Jev Choice | B: structured LLM |
| contract | eval.v2 | eval.v2 |
| models | jev-1.14.0 | gpt-6.2-sol |
| journeys | 0/1 | 2/2 |
| turn1 | 1/1 | 2/2 |
| turn2 | 0/0 | 2/2 |
| needs_review_turns | 0 | 0 |
| false_finishes | 0/1 | 0/4 |
| median_elapsed_success_s | undefined (0 successes) | 65.5 |
| total_elapsed_all_s | 30.6 | 130.9 |
| mean_cost_per_attempt_usd | 0.00148 | 0.09629 |
| spend_per_success_usd | undefined (0 successes) | 0.09629 |
| total_spend_usd | 0.00148 | 0.19258 |
| model_calls | 8 | 21 |
| images_sent | 0 | 0 |
| device_actions | 6 | 17 |
| visual_lookups | 0 | 0 |
| infra_failures | 0 | 0 |
| refused_starts_excluded | 0 | 0 |
| input_tokens | 35216 | 94819 |
| output_tokens | 3542 | 294 |

## Runs

| run | agent | contract | journey | mode | turns (status → verdict) | s | calls | imgs | actions | lookups | cost |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261203T005334-structured_llm-dev-ferry-citylights | structured_llm | eval.v2 | dev-ferry-citylights | live | done→pass; done→pass | 75.01 | 12 | 0 | 10 | 0 | 0.104298 |
| 20261203T005501-structured_llm-dev-ferry-citylights | structured_llm | eval.v2 | dev-ferry-citylights | live | done→pass; done→pass | 55.93 | 9 | 0 | 7 | 0 | 0.08828 |
| 20261203T020108-jev_choice-dev-ferry-citylights | jev_choice | eval.v2 | dev-ferry-citylights | live | done→pass | 30.55 | 8 | 0 | 6 | 0 | 0.001479 |
