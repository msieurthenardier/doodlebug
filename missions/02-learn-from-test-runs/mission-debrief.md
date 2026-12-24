# Mission Debrief: Learn from test runs

**Date**: 2026-12-24
**Mission**: [Learn from test runs](mission.md)
**Status**: completed
**Duration**: 2026-12-17 - 2026-12-24
**Flights Completed**: 5 of 5 (the optional Flight 6, Alignment, was not flown)
**Plugin version**: 2.0.0 at close (Flights 1-4 ran on 1.2.6, Flight 5 on 2.0.0)

Inputs: the five flight debriefs, an Architect review of the code, the-one's records at its `main`
(`33ef7113`), and the owner's answers to two of five questions. The owner did not answer the other
three: whether doodlebug's picks help in real use, whether the first real 0.4.0 stored diffs are good
(Flight 2's waived check), and what they would change about how the mission ran.

## Outcome Assessment

### Success Criteria Results

| Criterion | Status | Notes |
|-----------|--------|-------|
| Every test run is recorded | met | Flights 1 and 2. The first stored diffs held no source; Flight 2 fixed that. Each project now shows 1 verified flake. |
| Recording works on two real projects | met | On `main`: 245 records in the-one (2.6 MB), 197 in doodlebug (1.2 MB). |
| One command trains a project model | met | `dbug train`, Flight 4. The exclusion of tagged failures has had nothing to act on: no failure is tagged. |
| Training never gets in the way | **partly met** | Built, and shown in one real run (Flight 5). **It is on in neither project**, so nothing retrains by itself. The owner had not meant to leave it off. |
| Each training says how it did | met | Comparison, N, verdict and gate are in the report and `dbug status`. |
| The cost is known | met | GPU and CPU fits, memory, load and re-indexing for the-one (`docs/interface.md`); each figure is N = 1. |
| The docs describe it | met | One older passage in `docs/interface.md` still describes a different trainer (see Findings). |

### Overall Outcome
**The machinery is complete; the improvement is not shown.** Runs are recorded, a model trains on them,
the comparison is reported, and searches can switch safely. No measurement shows that a trained model
ranks a project's tests better:

| Run | Eval side | Trained minus stock recall |
|---|---|---|
| the-one, Flight 4 | 12 cases, 2 keys | +0.542 at 1%, 0 at 5%, 10% and 25% |
| doodlebug, Flight 4 | 32 cases, 3 keys | -0.156 at 5%, -0.031 at 10% |
| the-one, Flight 5 | 15 cases, 4 keys | 0 at 5% and 10% |

All are too small to support a claim. It was still the right goal: failures are the one label the
research had not tried, and they now accrue without effort.

**The data on 2026-12-24** (the-one, `dbug measure --all --keyword-only`, no training): 155 usable
failures, 51 cases, 13 keys, all but one label rankable. The eval side has 17 cases from 4 keys, against
the 8 keys the gate needs. It is the newest third of the cases, by whole keys, so it grows slowly: at
about 13 failing keys a week, 8 is perhaps a week away (a rough estimate).

## Findings

### What worked
- **Recording first.** It started in Flight 1, so real data existed when Flights 3 to 5 needed it.
- **Design review before code** found high-severity faults in every flight.
- **Splitting work when evidence changed:** Flight 2 was inserted when real diffs proved unusable, and
  training was split from switching.
- **Honest numbers.** The metric was pinned before data was scored, and ties and losses were reported.
- **Module boundaries held** under tests (Architect).

### What did not
- **"Works" was checked before "used".** Flight 5's spec made training opt-in, but no step asked the
  owner whether to turn it on in either project.
- **Tagging was built and never adopted.** All 156 failures in the-one and all 77 in doodlebug are
  `unknown`, which counts as usable. The research found 60-87% of raw CI failures were flakes or breakage
  already on main (these local runs may differ), so noise may be training the model. The-one's
  `CLAUDE.md` tells agents to commit records, not to tag them. The owner says agents should tag.
- **Real data overturned three designs that code review had passed:** diff content (Flight 1), red-first
  tests missing from the tree (Flight 3), and scoring that was not held out (Flight 4).
- **Deferred design work had no home.** Squawks were cleared within days; anything larger was put off to
  "maintenance", which was never planned. The `results.py` split has been open since Mission 01.

### Debt, in priority order
1. **The record cap drops by name, not age.** `results._read_records` reads at most 5,000 files in reverse
   name order, and names start with the branch. Past the cap, new failures on some branches are lost to
   status, measure and training, with only a note. The-one is roughly four months from it.
2. **The gate's open questions** (Flight 5): it passes a tie, and it misses cases whose tree cannot be
   indexed. Settle these before the-one reaches 8 eval keys, when `auto` could switch on a tie.
3. **Training cost grows with the records.** Scoring took about 58 minutes for 15 eval cases, against a
   12-hour limit; there are now 51 cases in all.
4. **`docs/interface.md` describes a trainer that was not built:** one merged commit at a time, with tests
   edited beside the code as free labels ("Results and training: two flows", and "Training runs on
   main"). No flight records a decision to drop those labels. Decide, then correct the text.
5. **Unknown config keys are refused,** so every new key means upgrading each install first. Flight 2
   asked for a policy; none was set.
6. **Large pieces:** `results.py` (2,886 lines), `measure.measure` (about 546), `background.py` (two
   features), `train.train`, and status wording in `engine.py`.
7. **Dropped without a decision:** a command to view a stored change (Flight 2), and a way to see and
   clear the cache (Mission 01).

## Methodology Feedback
These restate the flight debriefs' observations, except the two marked new. A sweep should count each
occurrence once, in the flight named.

**Methodology observations**

| What happened, and what was expected | Where | Plugin | Flights | Cost |
|---|---|---|---|---|
| Reviews and checkpoints tested the design against code, not against real output or the stated outcome. Expected: a real-data check of each such premise | `flight` review and checkpoints; `agentic-workflow` 2a | 1.2.6 | 3 of 5 (1, 3, 4) | A corrective flight; a HAT round; a larger Leg 4 |
| Work around the flight's PR has no named place: a release mid-flight, a follow-up after review, a flight stacked on unmerged squawks | `agentic-workflow` 2d and 3; `squawk` | 1.2.6, 2.0.0 | 3 of 5 (2, 4, 5) | Extra PRs, a rebase and forced push, a paused debrief |
| Owner approvals were asked mid-flight, or without a bound. Expected: collected at planning, with a limit | `flight` prerequisites; `agentic-workflow` 2b | 1.2.6, 2.0.0 | 2 of 5 (4, 5) | A late GPU run; 5.8 GB used against "about 5 GB" approved |
| **New:** a feature shipped off by default, with no step deciding who turns it on. Expected: landing asks whether the outcome is in use | `flight` criteria; `agentic-workflow` 3 | 2.0.0 | 1 of 5 (5) | A mission criterion only partly met at close |
| **New:** design work too large for a squawk was carried from debrief to debrief with no owner. Expected: the next flight schedules it or drops it | `flight-debrief` action items; `flight` | 1.2.6, 2.0.0 | 3 of 5 (2, 4, 5) | `results.py` grew by 193 lines after its split was asked for again; two actions were lost |

Seen once each, and recorded in full in the flight debriefs: a HAT with no readable view (2), concurrent
flight-log writers and a missing clone path in a prompt (3), a landed leg's defect with no guidance (4),
existing flags not reviewed and "non-blocking" covering real gaps (5).

**Local lessons:** a HAT step that waits on another project's work cannot close inside the flight
(1, 2); status messages to the owner should be short (2).

**Local fixes:** none needed in `.flightops/`.

## Action Items

Now, in the-one (its owner's change):
- [ ] Turn on `[train] auto = true` in its `doodlebug.toml`, after every install is 0.7.0 or later.
- [ ] Tell its agents, in its `CLAUDE.md`, to tag each failure once they know its cause.

In doodlebug:
- [ ] Decide whether doodlebug's own repository trains too, and add the tagging rule to its `CLAUDE.md`.
- [ ] A maintenance flight, starting with debt items 1 and 2.
- [ ] Decide on free labels from edited tests, then correct `docs/interface.md`.
- [ ] After the-one's first background training: read the comparison, its cost and `dbug status`.
- [ ] Ask the owner again about real use and stored-diff quality once there is a trained model.
- [ ] `/mission-control:routine-maintenance`, and `/mission-control:service-report` when the owner chooses.
