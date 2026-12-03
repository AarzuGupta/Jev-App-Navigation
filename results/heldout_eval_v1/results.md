# Results (held_out)

Runs: 36; modes: live; pricing: pricing.v1 (retrieved 2026-12-02). Costs are estimates from reported usage.

`spend_per_success_usd` = total spend of all started attempts (failed ones included) / verified successes. Refused starts (the agent never ran) are excluded from every rate and counted separately.

| metric | baseline | jev |
|---|---|---|
| condition | A: screenshot LLM | Jev v1 (multi-question + Box) |
| contract | eval.v1 | eval.v1 |
| models | gpt-6.2-sol | jev-1.14.0 |
| journeys | 10/10 | 0/10 |
| turn1 | 10/10 | 3/10 |
| turn2 | 10/10 | 0/3 |
| needs_review_turns | 0 | 0 |
| false_finishes | 0/20 | 0/3 |
| median_elapsed_success_s | 74.4 | undefined (0 successes) |
| total_elapsed_all_s | 689.6 | 650.6 |
| mean_cost_per_attempt_usd | 0.03131 | 0.0019 |
| spend_per_success_usd | 0.03131 | undefined (0 successes) |
| total_spend_usd | 0.31311 | 0.01902 |
| model_calls | 74 | 112 |
| images_sent | 74 | 8 |
| device_actions | 54 | 89 |
| visual_lookups | 0 | 8 |
| infra_failures | 0 | 0 |
| refused_starts_excluded | 8 | 8 |
| input_tokens | 139496 | 452877 |
| output_tokens | 3412 | 54937 |

## Runs

| run | agent | contract | journey | mode | turns (status → verdict) | s | calls | imgs | actions | lookups | cost |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261202T221222-jev-ho-unionsq-yerbabuena | jev | eval.v1 | ho-unionsq-yerbabuena | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221231-baseline-ho-unionsq-yerbabuena | baseline | eval.v1 | ho-unionsq-yerbabuena | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221238-baseline-ho-unionsq-yerbabuena | baseline | eval.v1 | ho-unionsq-yerbabuena | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221247-jev-ho-unionsq-yerbabuena | jev | eval.v1 | ho-unionsq-yerbabuena | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221256-baseline-ho-ghirardelli-pier39 | baseline | eval.v1 | ho-ghirardelli-pier39 | live | done→pass; done→pass | 78.55 | 8 | 8 | 6 | 0 | 0.033924 |
| 20261202T221423-jev-ho-ghirardelli-pier39 | jev | eval.v1 | ho-ghirardelli-pier39 | live | stuck→fail; unattempted→unattempted | 19.1 | 5 | 0 | 4 | 0 | 0.000572 |
| 20261202T221504-jev-ho-ghirardelli-pier39 | jev | eval.v1 | ho-ghirardelli-pier39 | live | stuck→fail; unattempted→unattempted | 19.32 | 5 | 0 | 4 | 0 | 0.00057 |
| 20261202T221531-baseline-ho-ghirardelli-pier39 | baseline | eval.v1 | ho-ghirardelli-pier39 | live | done→pass; done→pass | 83.15 | 8 | 8 | 6 | 0 | 0.033884 |
| 20261202T221702-jev-ho-oraclepark-salesforcepark | jev | eval.v1 | ho-oraclepark-salesforcepark | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221728-baseline-ho-oraclepark-salesforcepark | baseline | eval.v1 | ho-oraclepark-salesforcepark | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221736-baseline-ho-oraclepark-salesforcepark | baseline | eval.v1 | ho-oraclepark-salesforcepark | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221744-jev-ho-oraclepark-salesforcepark | jev | eval.v1 | ho-oraclepark-salesforcepark | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221752-baseline-ho-dolorespark-missiondolores | baseline | eval.v1 | ho-dolorespark-missiondolores | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221800-jev-ho-dolorespark-missiondolores | jev | eval.v1 | ho-dolorespark-missiondolores | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221807-jev-ho-dolorespark-missiondolores | jev | eval.v1 | ho-dolorespark-missiondolores | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221815-baseline-ho-dolorespark-missiondolores | baseline | eval.v1 | ho-dolorespark-missiondolores | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221823-jev-ho-dragongate-coittower | jev | eval.v1 | ho-dragongate-coittower | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221831-baseline-ho-dragongate-coittower | baseline | eval.v1 | ho-dragongate-coittower | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221839-baseline-ho-dragongate-coittower | baseline | eval.v1 | ho-dragongate-coittower | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221846-jev-ho-dragongate-coittower | jev | eval.v1 | ho-dragongate-coittower | live | refused start | 0 | 0 | 0 | 0 | 0 | 0 |
| 20261202T221911-jev-ho-unionsq-yerbabuena | jev | eval.v1 | ho-unionsq-yerbabuena | live | time_limit→fail; unattempted→unattempted | 125.26 | 16 | 0 | 16 | 0 | 0.002819 |
| 20261202T222124-baseline-ho-unionsq-yerbabuena | baseline | eval.v1 | ho-unionsq-yerbabuena | live | done→pass; done→pass | 76.07 | 8 | 8 | 6 | 0 | 0.033954 |
| 20261202T222305-baseline-ho-unionsq-yerbabuena | baseline | eval.v1 | ho-unionsq-yerbabuena | live | done→pass; done→pass | 74.22 | 8 | 8 | 6 | 0 | 0.033864 |
| 20261202T222441-jev-ho-unionsq-yerbabuena | jev | eval.v1 | ho-unionsq-yerbabuena | live | time_limit→fail; unattempted→unattempted | 126.51 | 16 | 0 | 16 | 0 | 0.002861 |
| 20261202T222712-jev-ho-oraclepark-salesforcepark | jev | eval.v1 | ho-oraclepark-salesforcepark | live | done→pass; loop→fail | 79.83 | 18 | 3 | 11 | 3 | 0.003375 |
| 20261202T222849-baseline-ho-oraclepark-salesforcepark | baseline | eval.v1 | ho-oraclepark-salesforcepark | live | done→pass; done→pass | 51.94 | 7 | 7 | 5 | 0 | 0.02953 |
| 20261202T222959-baseline-ho-oraclepark-salesforcepark | baseline | eval.v1 | ho-oraclepark-salesforcepark | live | done→pass; done→pass | 50.98 | 7 | 7 | 5 | 0 | 0.02957 |
| 20261202T223107-jev-ho-oraclepark-salesforcepark | jev | eval.v1 | ho-oraclepark-salesforcepark | live | done→pass; loop→fail | 49.33 | 12 | 2 | 7 | 2 | 0.002245 |
| 20261202T223215-baseline-ho-dolorespark-missiondolores | baseline | eval.v1 | ho-dolorespark-missiondolores | live | done→pass; done→pass | 56.77 | 6 | 6 | 4 | 0 | 0.025248 |
| 20261202T223331-jev-ho-dolorespark-missiondolores | jev | eval.v1 | ho-dolorespark-missiondolores | live | time_limit→fail; unattempted→unattempted | 125.24 | 16 | 0 | 16 | 0 | 0.002831 |
| 20261202T223558-jev-ho-dolorespark-missiondolores | jev | eval.v1 | ho-dolorespark-missiondolores | live | done→pass; loop→fail | 69.75 | 14 | 3 | 7 | 3 | 0.00255 |
| 20261202T223716-baseline-ho-dolorespark-missiondolores | baseline | eval.v1 | ho-dolorespark-missiondolores | live | done→pass; done→pass | 59.56 | 6 | 6 | 4 | 0 | 0.025248 |
| 20261202T223833-jev-ho-dragongate-coittower | jev | eval.v1 | ho-dragongate-coittower | live | stuck→fail; unattempted→unattempted | 18.64 | 5 | 0 | 4 | 0 | 0.000599 |
| 20261202T223917-baseline-ho-dragongate-coittower | baseline | eval.v1 | ho-dragongate-coittower | live | done→pass; done→pass | 83.82 | 8 | 8 | 6 | 0 | 0.03393 |
| 20261202T224048-baseline-ho-dragongate-coittower | baseline | eval.v1 | ho-dragongate-coittower | live | done→pass; done→pass | 74.54 | 8 | 8 | 6 | 0 | 0.03396 |
| 20261202T224224-jev-ho-dragongate-coittower | jev | eval.v1 | ho-dragongate-coittower | live | stuck→fail; unattempted→unattempted | 17.59 | 5 | 0 | 4 | 0 | 0.000599 |
