# Hackathon Rules & Judging (Sea x OpenAI Regional Codex Hackathon, Malaysia)

Summary of the participant briefing. Event: 2026-12-05.

## Schedule

| Time | |
|---|---|
| 8:00 AM | Doors open & registration |
| 8:30 AM | Breakfast, WiFi setup, Codex activation |
| 9:00 AM | Welcome & opening |
| 10:00 AM | **Hacking begins** |
| 12:00 PM | Working lunch |
| 5:00 PM | **Submission deadline (sharp, late = disqualified)** |
| 5:15 PM | Round 1 judging (all teams) |
| 7:30 PM | Final round judging (top 5) |
| 8:30 PM | Closing ceremony & prizes |

## Rules

- **All work must be done on-site.** Only work built during the hackathon is judged.
- Building on an existing project is allowed only if the new extension is significant, lives in a new public repo, the existing repo is linked in the submission, and the submission states clearly what was built during the hackathon.

## Judging criteria

1. **Problem & Solution Fit**: is the problem real, and is this the right answer to it?
2. **Build Quality**: does it work and hold up under use? The product is judged, not the pitch.
3. **Insight & Originality**: genuinely novel, or common industry practice?
4. **Real-World Value**: based on the working demo, who benefits and how much?
5. **Alignment with Build Direction**: does the build meaningfully reflect at least one build direction?
6. **Use of Codex**: how deeply was Codex used to build the product?

## Presentation (both rounds)

- 6 min demo / pitch + 2 min Q&A.
- Cover the problem, the solution and the use of Codex, grounded in what we built and can demonstrate.

## Submission (one per team, Google Form, by 5:00 PM)

1. Google Doc link with project details, links and code assets.
2. Project writeup: problem, solution, build direction it aligns with, how Codex was used.
3. Demo link (optional): live demo or prototype.
4. Declarations: any existing OSS / personal project used, and what was built exclusively during the hackathon.

## Git workflow

- `main` is protected: changes land only through a PR. Judges and the submission link point here.
- `dev` is the integration branch. Branch each feature off `dev` (`feat/<name>`) and open PRs with `--base dev`.
- Merge `dev → main` at checkpoints: ~12:30 PM, ~3:00 PM, and a final one by 4:30 PM. Don't touch `main` after the last one.
