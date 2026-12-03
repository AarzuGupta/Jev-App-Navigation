# Results (development)

Runs: 7; modes: live; pricing: pricing.v1 (retrieved 2026-12-02). Costs are estimates from reported usage.

| metric | baseline | jev |
|---|---|---|
| models | gpt-6.2-sol | jev-1.14.0 |
| journeys | 1/1 | 0/6 |
| turn1 | 1/1 | 4/5 |
| turn2 | 1/1 | 0/4 |
| needs_review_turns | 0 | 0 |
| false_finishes | 0/2 | 1/5 |
| median_elapsed_success_s | 52.4 | undefined (0 successes) |
| total_elapsed_all_s | 52.4 | 649.8 |
| mean_cost_per_attempt_usd | 0.02931 | 0.00308 |
| spend_per_success_usd | 0.02931 | undefined (0 successes) |
| total_spend_usd | 0.02931 | 0.01847 |
| model_calls | 7 | 124 |
| images_sent | 7 | 7 |
| device_actions | 5 | 105 |
| visual_lookups | 0 | 7 |
| infra_failures | 0 | 1 |
| input_tokens | 13030 | 439688 |
| output_tokens | 325 | 57698 |

## Runs

| run | agent | journey | mode | turns (status → verdict) | s | calls | imgs | actions | lookups | cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 20261202T212958-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live | done→fail; unattempted→unattempted | 50.04 | 11 | 0 | 10 | 0 | 0.001504 |
| 20261202T213520-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live |  | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T213647-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live | done→pass; loop→fail | 83.53 | 22 | 2 | 17 | 2 | 0.003023 |
| 20261202T213954-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live | done→pass; time_limit→fail | 224.16 | 26 | 0 | 25 | 0 | 0.003814 |
| 20261202T214456-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live | done→pass; loop→fail | 148.61 | 35 | 3 | 28 | 3 | 0.005138 |
| 20261202T214831-jev-dev-ferry-citylights | jev | dev-ferry-citylights | live | done→pass; action_limit→fail | 143.41 | 30 | 2 | 25 | 2 | 0.004988 |
| 20261202T215134-baseline-dev-ferry-citylights | baseline | dev-ferry-citylights | live | done→pass; done→pass | 52.38 | 7 | 7 | 5 | 0 | 0.02931 |
