# Business Analysis Artifacts: Requirements for a Privacy-Sensitive Productivity Tool

**Domain:** Business analysis, requirements engineering
**Artifacts:** Business Requirements Document, As-Is / To-Be process map, UAT and traceability matrix
**Context:** Written for an early-stage product of my own independent venture. No client, no development team.

## What this is

A requirements package for a productivity tool aimed at people whose working capacity changes during the day. I wrote it to define the product before anything was built, and to practice producing the three documents a business analyst is most often asked for.

Nothing here was delivered to a client or built by an engineering team, so I am not claiming a delivery outcome.

## The problem the documents address

Most productivity tools assume a user's focus is constant. When it drops (interruptions, time pressure, switching between tasks), the tools ask for the same number of decisions as before. The as-is map shows that path: the user either keeps going at a higher mental cost, or abandons and rushes the task.

## The artifacts

| File | What it does | What to look at |
| :--- | :--- | :--- |
| [`business-requirements-document.pdf`](business-requirements-document.pdf) (3 pages) | Objectives, success measures, scope, stakeholder roles, constraints, five functional requirements, risks | Section 3: scope, including what is deliberately **out** of scope (clinical diagnosis, automated decisions without user approval, monitoring by employers without consent) |
| [`as-is-to-be-process-map.pdf`](as-is-to-be-process-map.pdf) (1 page) | Swimlane map: user, system, external integrations | Where the to-be flow removes decisions from the user at the moment their capacity is lowest |
| [`uat-traceability-matrix.pdf`](uat-traceability-matrix.pdf) (1 page) | Links each business objective to a requirement, a user story and a test case | Every requirement traces back to an objective; none exists on its own |

## Key decisions

- **Measurable success criteria.** For example, a check-in completed in 3 seconds or less, and at least 70 percent weekly use of core features. Both can be tested.
- **Privacy and consent as requirements, not policy.** Export and sharing require explicit, revocable consent (FR-05), and that requirement has its own test case.
- **Scope cut early.** Community features, advanced personalization and extended analytics were moved to a later phase to keep the first version small.
- **Accessibility as a constraint** (WCAG 2.1 AA) rather than a feature to add later.

## Known issues (a reviewer would catch these, so I am listing them)

- **FR-02 and FR-03 are worded differently in Section 6 and Section 9** of the BRD. Section 6 describes adapting options to user preferences; Section 9 describes support based on energy state. They need to be reconciled into one wording.
- The traceability matrix lists one test case per requirement (TC-01, 03, 05, 06, 08). The skipped numbers suggest a fuller test set that is not included here.
- Success measures such as "reduction in perceived decision fatigue" need a defined survey instrument before they can be tested.

## What I learned

- **Out-of-scope lists prevent more problems than in-scope lists.** Writing down what the product will not do settled most of the privacy questions.
- **Traceability exposes gaps quickly.** Building the matrix is how I found the wording mismatch between sections.
- **Requirements written without a team still need a reviewer.** Next time I would have someone outside the project read the BRD before calling it final.
