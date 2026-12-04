# Responsible design: human review boundaries

## What the platform will never do
* **Dispatch a crew by itself.** It only *suggests* a crew that fits the shift and capacity limits.
  A named person must press *Assign*. Cases flagged `review_required` also need the
  "I reviewed the evidence" confirmation; without it the API returns 409.
* **Change billing or service, or operate valves.** There is no endpoint that does any of these.
* **Make theft or illegal-use findings.** `illegal_connection_review` is treated only as a review
  category, never as a verdict. The UI wording is limited to *suspected loss*, *needs verification*
  and *unusual pattern*.
* **Show high certainty on stale or missing data.** Stale feeds are capped at 0.50 confidence and
  offline feeds at 0.40, a missing role caps at 0.65, conflicting signals cap at 0.55, and the fallback
  ranker shows 0.30. The differential diagnosis is never certain either: it is mixed 5 % with the
  prior, so no explanation is shown above ~95 %, and evidence from stale or offline roles is weighted
  by their reliability.
* **Let a model overrule the safety policy.** The diagnosis proposes the check with the best expected
  utility, but the fusion policy (caps, degraded mode, review gate) keeps the last word. When the two
  disagree (Scenario C MDP-007, Scenario E GUL-014), both options are shown and a human chooses.

## Where humans decide
Every queue item has a *Humans still decide* list. For example:
* whether a report cluster is a real outage or repeated social posts (scenario B);
* whether to act on last-known data or wait for the feed to recover (scenario C);
* whether a spike is a billing artifact, to be confirmed with the billing team (scenario A);
* how much of a rise is demand and how much is loss before sizing a repair (scenario D);
* approving excavation only after acoustic confirmation;
* which of two close explanations to act on when the diagnosis flags *cause ambiguous* (P9);
* whether to accept the optimal crew assignment, which may differ from rank order (its value and the
  greedy plan's value are both shown).

## Roles and permissions (simplified)
| Role | Allowed actions |
|---|---|
| Control-room coordinator | all (assign, escalate, close, reopen, ...) |
| Crew / leak detection lead | acknowledge, start, resolve, escalate, note |
| NRW analyst | mark false positive (documented with a resolution code), escalate, note |

Every action needs a named actor and is written to an append-only audit trail (UTC wall time plus
simulation time), which can be exported as CSV. System actions are attributed as `system:fusion`, and
field-system updates as `feed:<source>`.

## Explanations
The English card and the Bangla alert are **templates filled only from stored evidence fields**.
If a field is missing, its sentence is dropped. No LLM is used, so no readings can be invented. Each
item also shows the conflicts, the alternatives considered (posterior probability with evidence for and
against), the evidence ledger in nats, and the exact fusion rules that fired. The NLP models are small
and inspectable (TF-IDF + logistic regression): every report shows its intent probabilities and
whether the lexicon, the model or both read it.

## Known false positives (documented honestly)
| Pattern | Why it can mislead | Mitigation |
|---|---|---|
| Billing batch | consumption jumps, which looks like anomalous usage | artifact signature (inflow flat, negative apparent loss); `artifact_review` mode |
| Heat / demand surge | inflow rises | needs night flow or apparent loss to rise too before a leak is suspected; multi-cause narrative |
| Viral social posts | many reports from one rumour | dedup (also across scripts), social weight 0.5, independent-channel count, rumour hypothesis, verification-first |
| Misspelt place names | the fuzzy gazetteer could place a report in the wrong DMA | strict threshold and margin; ambiguous area words never guessed; `fuzzy gazetteer` shown on the report |
| Sensor outage | pressure appears normal or frozen | per-DMA degraded mode; inputs frozen with timestamps |
| Synthetic baselines | low noise inflates detection rates | caveat on every item; limitations in the data note |

## Privacy and security
* Synthetic IDs only. Report text is never logged; phone numbers and emails are masked and
  coordinates rounded in logs. Rejected rows are stored with text redacted.
* No secrets in code. `ADMIN_TOKEN` comes from the environment and protects admin and scenario
  endpoints when set. Grafana runs anonymous in the local demo profile only.
* Input validation on every ingest path; body size limit (2 MB); actor name and length validation.
* Cross-origin writes are rejected (HTTP 403): with no login on the local demo, a page on another site
  cannot reset data, flip fault switches or act on cases through the operator's browser.
* Late data (no daily reading for over 36 h) is shown as late with its original timestamp and capped at
  medium confidence, in the same way as a stale sensor feed.
