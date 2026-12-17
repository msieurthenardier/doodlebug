# Mission Debrief: Test search for coding agents

**Date**: 2026-12-16
**Mission**: [Test search for coding agents](mission.md)
**Status**: completed (closed by the owner after Flight 3; Flights 4–6 not flown)
**Duration**: 2026-12-13 - 2026-12-16
**Flights Completed**: 3 of 6 planned
**Plugin version**: mission-control 1.2.6

Inputs:
- the mission, the three flights' specs, logs and debriefs;
- an Architect debrief interview over the whole codebase;
- the owner's own words during the stopped Flight 4 planning (2026-12-16).

The owner asked to "wrap it up and call it good", so no separate interview was held. Their
reasons are taken from what they said: they want to ship now, not after a month of data
collection, and they stopped the benchmark work ("stop benchmarking, lets revisit").

## Outcome Assessment

### Success Criteria Results

| Criterion | Status | Notes |
|-----------|--------|-------|
| Build an index | met | Flight 2: `dbug index`; no tracked file changes. |
| Find tests from the project's configuration | met | Flight 2. Reworded by the owner: no guessed starter config; `dbug init` gives an annotated example. |
| Refresh the index cheaply | met | Flight 2: refresh inside each query, with a 3 s budget. Incremental and cold rankings are identical on the test fixture. |
| Answer an agent's queries | met | Flight 2: text or diff in; ranked tests with reasons and budgets; CLI JSON and a library call. |
| Answer fast and offline | partly met | Rust (20,928 tests), network blocked, N = 50 per cell: fused p95 4.55–9.03 s, under 10 s in every cell. Measured on a 20-thread workstation CPU; **a laptop CPU was never measured**. The 10 s line was left as is. |
| Combine meaning and keywords by default | met | Flight 2, for an install with the `semantic` extra. A plain install answers keyword-only and says so (owner-confirmed). |
| Measure it | **not met** | Flight 4 was not flown. Flight 3 built the record format and the library a benchmark would use. **doodlebug as built has never been scored on the research's 215 real-CI cases.** |
| Seal a held-out set | **not met** | Not built. Only cases from after the research cutoff (2026-12-10) qualify: about 20 on 2026-12-16, accruing about 4 a day. |
| Compare an agent in the loop with a single query | **not met** | Flight 5 was not flown. |
| Describe the tool as built | mostly met | `docs/framing.md` is marked superseded. The README, `CLAUDE.md` and `docs/interface.md` describe Flights 1–3. `docs/interface.md` still points at Flights 4 and 5 five times (Action Items). |

### Overall Outcome

The mission's outcome had two halves.

**The first half is delivered.** An agent can query doodlebug in its own words and get ranked
tests with reasons, in seconds, from a local index. The working tool covers:
- index, query, refresh and status;
- an optional local model, offline at query time;
- `record` and `tag` for CI results;
- `init`, a CI recipe, and 338 tests.

**The second half is not delivered.** That half was: "we can measure how good that list is,
and whether an agent that queries doodlebug repeatedly does better than a single query."

The quality claims in the README rest on the research's prototype scripts, not on the built
tool:
- about 45% of real CI failures caught with 5% of the browser tests selected, keyword-only, and
  about 53% fused with the model;
- 10% for random.

Flight 2 tied doodlebug's keyword ranking to the research's (0 score mismatches on rust, 9 real
diffs) but never ran the fused ranking on real failures. The default query shape (B) is still
provisional, settled on 8 cases per repository.

**Was it still the right goal?** For the owner, by the end, no. The measurement half needs time
the owner does not want to spend now:
- an honest held-out set needs new CI failures to accumulate, about four weeks to reach 100;
- an agent study needs agent runs.

The owner chose to ship what works. In their words: "make it work" now, "make it right" after,
because "we have enough to go on to get something up and running". The measurement half stays
a sound goal for that later "make it right" work; it was never disproved, only deferred.

## Flight Summary

| Flight | Status | Key Outcome |
|--------|--------|-------------|
| 01 Alignment | completed | A hands-on session reframed doodlebug as a search tool an agent queries. It produced `docs/interface.md`, a throwaway sketch matching the research's ranks (253 of 253) and the first CPU timings. |
| 02 Index and query | completed | The library and CLI: discovery, a per-user content-addressed cache, keyword plus model fusion, in-query refresh, JSON, `index`, `status`, `init`, `model fetch`. Rust p95 under 10 s. The hands-on leg added unmatched-term notes, background indexing and the annotated `init`. |
| 03 Results and record | completed | `engine.py` split by stage with byte-identical output. `doodlebug.record/1` with a compatibility rule, `dbug record` (hardened JUnit reader), `dbug tag`, results scaffolding and a GitHub Actions recipe. |
| 04 Benchmark and held-out set | not flown | Planning stopped on 2026-12-16 when the owner chose to close the mission. |
| 05 Agent in the loop | not flown | — |
| 06 Freeze and report | not flown | — |

**Patterns.** All three flown flights landed in one day each, with no aborted legs.
- **The smoothest work was the work with a clear contract.** Flight 3's engine split ran
  against a byte-identity gate; its record format and reader ran against real samples.
- **The friction was design-in-flight.** Flight 2's hands-on leg grew a 387-line feature (H3)
  inside an interactive leg and missed a flight-wide review.
- **The stopping point was a premise nobody had timed.** The measurement flights depended on
  data that did not yet exist.

## What Went Well

- **Research first, then an alignment session with the owner.** The mission began with real
  numbers (215 real-CI cases, six replay repositories, measured model costs). Flight 1 turned
  them into an interface in one session. Every later flight built against `docs/interface.md`,
  and no flight had to reopen the product's shape.
- **Design reviews caught defects before code, in every flight.** Some of the catches:
  - Flight 1: the stale framing in the mission artifact.
  - Flight 2: blobless clones (hence `--rev`), the `ls-tree` glob limit, and a spawn/lock race
    in background indexing.
  - Flight 3: GitHub's synthetic merge commit, a retry rule that would have invented failures,
    and format points the compatibility rule would have locked forever.

  The two-cycle limit kept reviews from looping.
- **Measure-first, with N.** Speed was measured in pre-declared cells with N reported. A stress
  row found the refresh-budget defect, and "report what was measured" held throughout. When
  numbers were noisy (Flight 3's suite timing under host load), they were re-measured rather
  than accepted.
- **Rules pinned by tests, not prose.** These rules each have a test:
  - offline at query time, with no socket on the query path;
  - heavy imports only inside `semantic.py`;
  - no ElementTree on untrusted XML;
  - the results code never touching the cache;
  - no consumer names in the core;
  - docs matching the code.

  The Architect found the layering intact across all three flights (results code imports only
  `git`, `config`, `errors`, `versions`).
- **Debrief recommendations were acted on.** Flight 2's debrief asked for the `engine.py` split
  and a compatibility rule before Flight 3. Flight 3 did both: `engine.py` went from 948 lines
  to 246, and DD4 covers `record/1` and `query/1`. Its three small action items went through
  squawks 0001–0003 the same day.

## What Could Be Improved

- **The measurement half's critical premise was never timed.** The mission planned a held-out
  set "built and sealed before any ranking change" from new data. It left "held-out source" as
  an open question for four days. Nobody computed how long new data takes to accrue (about four
  weeks for 100 cases) until Flight 4's planning. By then the owner wanted to ship. Checked at
  mission planning, this would have:
  - put the data collection on the calendar on day one (a pre-registered forward window costs
    nothing to start);
  - or shown that the criterion did not fit the owner's horizon, and re-scoped the mission
    then rather than at the end.
- **The owner's time horizon was never written down.** The mission has no timeline. "I want to
  ship this tomorrow" first appeared on day four, in the middle of a planning interview.
- **Planning questions were too technical for the owner.** In the stopped Flight 4 planning,
  the held-out question took four rounds:
  - "dont get it";
  - "wait what";
  - "i need clarity again";
  - "thats a month away".

  Words like "forward window", "pre-registered" and "seal" carried meaning only to the Flight
  Director. A plain analogy (practice exams and a final) worked, but only on the third try.
- **Close-out bookkeeping was missed twice.** Flight 1's and Flight 3's `flight.md` checklists
  stayed unticked at landing; each debrief fixed them.
- **Design decisions revised by legs were left as annotations.** Both Flight 2 and Flight 3 did
  this, so every later reader had to follow pointers to learn what was built.
- **Large files recur.** `engine.py` reached 948 lines before Flight 3 split it.
  `results.py` is now 1,227 lines, about 20% of the 6,067-line package, with `add_attempt`
  alone about 160 lines.

## Lessons Learned

**Technical:**
- **A budget needs a stated bound and a backlog-sized test** (Flight 2's refresh defect).
- **Collect real inputs before freezing a parser's rules** (Flight 3's JUnit samples overturned
  three planning assumptions).
- **A format under a no-breaking-change rule must settle its shape at design time.** Outcomes
  grouped by attempt, and the identity of an entry, would have been permanent mistakes.
- **Content addressing paid for itself twice.** BM25 statistics in SQL need no snapshot, and the
  background child and the foreground query share one cache safely.
- **Determinism must be made structural.** Batch-1 encoding was enforced by a test after
  measurement showed batching changes the bytes.

**Process:**
- **Time every premise that depends on the calendar, at mission planning:** data that must
  accrue, logs that expire (GitHub: 90 days), cases that must not exist yet.
- **Ask the owner's horizon on day one, and record it in the mission.**
- **Ask planning questions in the owner's terms first** (what they get, what it costs them),
  with the method second.
- **A refactor gate that is shown able to fail is cheap and decisive** (Flight 3, Leg 1).

**Domain:**
- Real CI failures are mostly noise: 60–87% of failing (commit, test) pairs were flakes or
  base breakage in the research. Any training or measurement here starts with flake filters.
- Expensive tests link to code through strings (routes, selectors, test ids), not imports.
  That is why keyword search works here, and why "no shared words" is the dominant miss.

### Technical debt carried out of the mission

From the Architect, checked by the Flight Director:
- **High: the unmeasured tool.** Retrieval quality of doodlebug as built is unknown on real
  failures; the query-shape default is provisional.
- **Medium: the cache never shrinks.** `cache.py` has no delete. Every model, revision,
  chunking, device or dtype change adds a full new set of vectors, and old blobs stay. Rust is
  about 103 MB per tree. A quick win: `dbug cache status` and a `clear`.
- **Medium: `results.py` at 1,227 lines.** Split it mechanically (model, codec and validation,
  building, `record_run`) before any change to the record format.
- **Low: the record reader hard-codes the schema major.** `results.py:493` and `:498` compare
  against a literal `1` instead of deriving it from `versions.RECORD_SCHEMA`; the first bump
  would miss them.
- **Low: no old-format fixtures.** There are no hand-written `record/1` files that every future
  reader is tested against. Add them as fixtures (inputs, not goldens) before `record/2`
  exists.

## Methodology Feedback

All observations are on mission-control 1.2.6. They restate the flight debriefs' observations,
with recurrence counted across this mission's three flown flights. A sweep should count each
occurrence once, with the flight debrief it names.

**Methodology observations** (reproduce from the methodology, with an observable cost):
1. **Landing does not tick the flight artifact's own checklists**
   (`agentic-workflow`, Phase 3).
   - Recurrence: **2 of 3** (Flight 1 obs. 2, Flight 3 obs. 1); Flight 2's were ticked.
   - Cost: the flight artifact contradicted its log until the debrief, which fixed it each time.
2. **Leg-revised design decisions left as annotations** (`flight` and `agentic-workflow` 2a,
   "preserve the original framing").
   - Recurrence: **2 of 3** (Flight 2 obs. 4, Flight 3 obs. 2).
   - Cost: reader effort in every debrief interview; no rework.
3. **The landing docs check covers new commands, not design pivots** (`agentic-workflow`
   Phase 3, step 3).
   - Recurrence: 1 of 3 (Flight 1 obs. 1).
   - Cost: a second round of mission edits during the debrief.
4. **An interactive leg can grow a feature with no flight-wide review after it**
   (`agentic-workflow` 2b, and 2d running before the interactive leg).
   - Recurrence: 1 of 3 (Flight 2 obs. 1 and 2).
   - Cost: a Reviewer pass that the debrief had to request before merge.
5. **The apparatus audit did not ask whether each acceptance check can read its inputs**
   (`flight` Phase 4).
   - Recurrence: 1 of 3 (Flight 2 obs. 5).
   - Cost: a 25-minute scan, and synthetic diffs for two of three comparison repositories.
6. **"Re-review if substantive" was unclear when the changes adopt the reviewer's own
   recommendations** (`agentic-workflow` 2a, step 4).
   - Recurrence: 1 of 3 (Flight 3 obs. 3).
   - Cost: a corrected log entry; the second cycle then added ten clarifications.
7. **Test-metric comparison without a load figure** (`flight-debrief` Phase 3, Test Metrics).
   - Recurrence: 1 of 3 (Flight 3 obs. 5).
   - Cost: a second measurement, and a squawk withdrawn after the owner had approved it.
8. **New at mission level: the mission's viability check does not examine time-dependent
   premises** (`mission` Phase 4b, the Architect's "Validate Mission" prompt reviews codebase,
   stack and constraints).
   - The held-out criterion required data that did not yet exist. How long it takes to accrue
     (weeks), and the log expiry that bounds it (90 days), were not computed until Flight 4
     planning.
   - Expected: the viability check, or the open-questions pass, to ask "which criteria depend
     on data or events that do not exist yet, and when will they?"
   - Recurrence: 1 (mission-level).
   - Cost: a Flight 4 planning session stopped, and three success criteria left unmet when the
     owner closed the mission.

**Local lessons** (real, but no observable cost or not from the methodology alone):
- **The owner's timeline was absent from the mission.** The `mission` skill's interview does
  ask about timeline boundaries; the answer was not recorded. For this team: write the horizon
  into the mission's Constraints.
- **Technical planning questions.** The wording of the questions was the Flight Director's own.
- **Interactive-leg decisions live in the flight log** (Flight 1 obs. 3). It worked.
- **Design-review limit reached with a defect still to find** (Flight 2 obs. 3). The
  implementation review found it, as designed.
- **Pipelined design reviews** (Flight 3 obs. 4) and **batched flight-end review** (Flight 3
  obs. 6) worked well. Consider writing the pipelining into this project's crew notes.

**Local fixes:** none needed in `.flightops/` for this project.

## Action Items

- [ ] Re-point `docs/interface.md`'s five references to Flights 4 and 5 (lines 31, 80, 441, 453,
  460) to "a later mission". Query shape B stays the provisional default. A small doc
  squawk.
- [ ] Before shipping widely, consider one sanity run of doodlebug as built on the 215
  development cases, keyword-only and fused, labelled "development data, optimistic". It would
  confirm or correct the README's research-based numbers, at about a day with a few hours of
  compute. The owner chose not to do it in this mission.
- [ ] Measurement becomes an **asynchronous track** that does not interfere with feature work
  (the owner, 2026-12-16): benchmarks run on their own schedule, beside development, not as
  flights that block it. Shape to decide when it is planned. A likely form:
  - a scheduled job mines new CI failures into the gitignored `eval/`, so a forward data window
    accrues by itself. That window also gives the held-out set; logs expire after 90 days. The
    research's raw data is local in `eval/cases/real-ci/raw/` (379 MB).
  - It scores a pinned build of doodlebug, from its own clone and its own `DOODLEBUG_CACHE`, at
    low priority. Flight 3 showed how host load distorts timings, so it should run when the
    machine is quiet.
  - It writes dated reports with N.
  - Feature flights read the latest report rather than waiting on a run.
  - The query shape, the agent study and the held-out score fall out of this track over time.
- [ ] Debt, in priority order:
  - cache size, starting with a `dbug cache status` and `clear`;
  - the `results.py` split;
  - the record reader's hard-coded schema major;
  - old-format record fixtures.
- [ ] Not exercised: `docs/ci-recipe.md` has never run on GitHub. Run it once on a throwaway
  repository before recommending it to a team.
- [ ] Methodology: at the operator's choosing, `/mission-control:service-report` sweeps these
  observations (1 and 2 have recurred twice in this mission).
