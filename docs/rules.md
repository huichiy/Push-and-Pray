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

## How to claim a ticket

Tickets are GitHub Issues in this repo. You don't need any special skills or plugins to work on them: the GitHub website, `git`, and Codex are enough (`gh` is handy but optional). Example for ticket #3:

1. **Find a ticket you can start.** GitHub → `Push-and-Pray` → **Issues**. Pick one with **no assignee** whose **blockers are all closed** (shown as "blocked by" on the issue page).
2. **Claim it.** Open the issue → right sidebar → **Assignees** → pick yourself. Or: `gh issue edit 3 --add-assignee @me`. An assigned ticket is taken; don't start it.
3. **Branch from `dev`.**
   ```bash
   git switch dev && git pull
   git switch -c feat/3-part-match
   ```
4. **Build it with Codex.** Tell Codex: "Implement https://github.com/huichiy/Push-and-Pray/issues/3". Codex reads `AGENTS.md`, which points it to the glossary, ADRs and issue conventions. If Codex can't run `gh`, paste the issue text in. Use the terms in `GLOSSARY.md`.
5. **Open a PR into `dev`.**
   ```bash
   git push -u origin feat/3-part-match
   gh pr create --base dev --title "Part Match (#3)" --body "Closes #3"
   ```
6. **Close the ticket after the PR merges.** `Closes #3` only auto-closes when merging into `main` (the default branch), not `dev`. So close it by hand: `gh issue close 3`, or **Close issue** on the website. Until it is closed, every ticket it blocks stays blocked.

**One ticket, one branch.** Only the assignee opens the branch; anyone helping works in that same branch. #3 (skeleton and Draft Quote contract) is done by the whole team in one `feat/3-...` branch, and #4, #5 and #6 start only after it is merged into `dev` and closed.

**Common mistakes:** forgetting `--base dev` (the PR then targets the protected `main`), and branching without `git pull` first (the branch starts from an old `dev` and conflicts later).

## How we merge

Merging happens on GitHub, never directly between our computers. `dev` on GitHub is the single source of truth; each laptop catches up by pulling it.

```
your laptop ─push─▶ feat/<n>-... ─PR─▶ dev on GitHub ─PR at checkpoints─▶ main
                                         │
                                         └─ git switch dev && git pull ─▶ every laptop
```

1. Push your branch to GitHub.
2. Open a PR into `dev` and press **Merge** on GitHub.
3. Everyone else runs `git switch dev && git pull`.
4. At each checkpoint (~12:30, ~3:00, 4:30 PM), open one `dev → main` PR.

### When a PR says "This branch has conflicts"

Two people changed the same lines. Fix it in your own branch (example for #4):

```bash
git switch feat/4-sales-agent
git pull origin dev   # bring the latest dev into your branch
# in each conflicted file, keep the right version and delete the <<<<<<< ======= >>>>>>> markers
git add . && git commit
git push              # the PR's conflict is gone
```

Unsure which side to keep? Ask Codex or Claude: "resolve the merge conflicts, keep both changes", then check the result runs.

### Keeping conflicts rare

- **Each block has its own folders.** A: the chat/Avatar frontend. B: mock ERP and Cost Agent. C: Core Agent, Guardrails and `/review`. #3 sets up these folders.
- **Shared files are settled in #3.** The Draft Quote Pydantic models and the dependency lists (`requirements.txt`, `package.json`). Change them later only in a small PR, and tell the group first.
- **Merge small and often.** Merge each ticket when it's done; don't sit on a branch for hours.
- **Pull `dev` into your branch at least once mid-afternoon** (`git pull origin dev`). Conflicts found early are small.

### Secrets never go into Git

OpenAI API key, Supabase connection details and the Telegram bot token live in each laptop's `.env`, which is never committed. #3 adds a `.env.example` listing the variable names with no real values. One person creates the shared Supabase project and sends the connection details to the other two privately (e.g. a direct message), never through GitHub.
