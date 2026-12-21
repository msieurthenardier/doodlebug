# Leg: hat-measure-report

**Status**: completed
**Flight**: [Measure](../flight.md)

## Objective
The owner reads the measure pages and judges whether each one makes two things clear:
- the data's state: N, the verdict, why cases are unscored;
- the stock search's numbers.

The expected verdict is "small" on both projects. That outcome is the honest answer, not a
failure.

## The pages
These were written by leg 5 into the session scratchpad, and are not committed:
- the-one, every test (`--all`): `measure-the-one-all.html`, 11 scored cases;
- the-one, default scope (browser tests): `measure-the-one.html`, 2 scored cases;
- doodlebug: `measure-doodlebug.html`, 8 scored cases.

## Acceptance Criteria (verification steps, one at a time)
- [x] **H1, the verdict.** On the-one's `--all` page, the top says what the page is, gives the
  verdict "small", and says in words what is missing. N reads as cases from changes.
- [x] **H2, the numbers.** The stock table reads as stock against keyword against random per
  budget, without knowing the JSON. The "not computed" interval line explains itself.
- [x] **H3, why cases are unscored.** The counts and the case rows make clear why only 11 of 17
  cases were scored, and why the default-scope page scores only 2 (outside scope, absent at the
  tree).
- [x] **H4, a case row.** One case row can be followed: its key, date, query, labels with
  ranks, and what the query could see.
- [x] **H5, the other pages.** The default-scope page and doodlebug's page read the same way.

## Fixes
A look-and-feel fix to the page goes through the inline protocol. A change of what is measured
is a feature, and gets a scoped design review first (the agentic workflow's fix-vs-feature gate).

---

## Post-Completion
Completion steps are Flight Control protocol, driven by the execution workflow.
