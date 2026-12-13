# Iterating on player feedback

The bot loop (`cold-orbit playtest`) finds problems that can be measured. People find the rest: what feels unfair, what confuses them, what they enjoy. This page is how a person's feedback becomes a change, and how the next round of feedback says whether the change helped.

```
 players ──Feedback button──▶ GitHub issue + bundle (answers, replay)
                                      │
                       cold-orbit feedback pull --report
                                      │
                               feedback.md (themes)
                                      │
             triage: bug │ presentation │ rule or number
                    fix    fix the page     │
                                            ▼
                        evidence: replays + a bot measure (or a new check)
                                            │
                     one change, playtest --compare --target, tuning-log
                                            │
                    ship (Pages) ──▶ next feedback, filtered by build
```

## 1. Collect

The browser build has **Feedback** buttons on the title screen, in the mission top bar and ☰ Menu drawer, on the campaign map, on the end-of-mission banner and on the campaign-end dialog (plus an **ALPHA** playtest briefing linking straight to it). The form asks for an enjoyment rating, whether the player would play again straight away, and the questions from [`playtest-template.md`](playtest-template.md), each tied to one of the claims in [`design-brief.md`](design-brief.md). Every answer is optional. The **Side jobs** question explores whether salvage caches or transmitters are worth the risk, and the **Ship fights** question, shown only in the campaign, explores whether an engagement is readable and the orders feel meaningful. These answers appear in the report under the dominance and explainability claims respectively.

**Send via GitHub** downloads a bundle (`cold-orbit-feedback-<id>.json`: answers, what they were playing, the build, the replay of the game and, in the campaign, the save) and opens a new issue in `Joe-Heffer/cold-orbit` with the answers filled in. The player drags the file into the issue and submits. **Download only** is for players without a GitHub account: they send the file to you, and you put it in `playtests/`.

The page records how long the player planned each turn (leaving out replays of the last turn, the feedback form and time with the tab hidden). Downloaded replays and replays in bundles both carry it, so the two-minute claim is measured on people, not bots.

When inviting players, give them the Pages link and ask for one piece of feedback after each mission they finish. Change `FEEDBACK_REPO` in `web/js/feedback.js` if the game moves to another repository.

Issues are public, and a bundle holds what the player typed and their game. The form says so.

## 2. Pull and read

```bash
uv run cold-orbit feedback pull --report
```

`pull` reads every issue that came from the form (it looks for the marker in the issue text, not the label), saves each as `playtests/inbox/issue-<n>.json` and fetches the attached bundle when there is one. An issue already saved is fetched again only when it has changed. `playtests/inbox/` is not committed: the issues are the record, and replays are large.

`report` (also on its own: `cold-orbit feedback report [FILES OR FOLDERS]`, default `playtests/`) writes `runs/<time>-feedback/feedback.md`:

* numbers: enjoyment, play again, human planning time per turn against the two-minute target, crew win rate in the games people sent;
* every answer, grouped by the claim it speaks to, with a link to the issue;
* a table of responses with the replay to watch for each;
* `replays/`, so `cold-orbit report runs/<time>-feedback/replays` measures human games with the same metrics as a bot batch (usage, chains, trick dominance).

Filter with `--since 2026-12-01` or `--build <commit>` (the commit the page was built from, shown in every response).

## 3. Triage

Read the report and the replays behind the strongest comments, then put each theme in one of three bins. Label the issues to match (`bug`, `presentation`, `rules`) and close those that are dealt with.

| Bin | Example | What to do |
|---|---|---|
| Bug | “the timeline overlapped the crew cards”, a replay that will not verify | Fix it; add a test where the engine is at fault. |
| Presentation | “I could not tell why my shot missed” when the rules worked as written | Change the page (`web/`, captions in `side_text`, previews), not the rules. Engine and rules stay as they are. |
| Rule or number | “overwatch made every corridor a death trap”, “turns took forever” | Go to step 4. |

Several players saying the same thing matters more than one player saying it strongly. With fewer than about ten responses, treat the numbers as a pointer to what to measure, not a verdict.

## 4. Evidence before a rule change

`AGENTS.md` asks for evidence before a rule changes. Feedback is the reason to look; the evidence is a measurement the bot loop can repeat. Match the theme to an existing check (`src/cold_orbit/analysis/checks.py`, thresholds in `config/checks.toml`):

| Players say | Check and finding id |
|---|---|
| Turns take too long to plan | human planning time in `feedback.md`; branching factor in batch reports |
| I died to something I could not have known | `harm` (`blindsided:<cell>`) |
| I shot my own crew, bumped into allies, did not know what would happen | `confusion` (`confusing:<cell>`), `harm` (self-harm) |
| One trick wins every time | `tricks` (`trick:<kind>:<cell>`, `hunter:<style>:<map>`) |
| Nothing happened for several turns, or it was over long before it ended | `pacing` (`dragging:`, `flat:`, `timeouts:`) |
| Once it went wrong there was no way back | `setbacks` (`hopeless:<cell>`) |
| An ability or item felt useless | `choices` (`unused:<kind>`, `pointless:<kind>`) |
| Too hard, too easy | `difficulty` |

If nothing measures the complaint, add a check first (with a test on hand-built records, like `tests/test_checks.py`) and run a round without any rule change, so there is a baseline. Then log the observation in `docs/tuning-log.md`: the theme, the issue numbers, the replays and the bot numbers.

## 5. One change per round

As for any round (see `docs/rounds/`): make one change, then

```bash
uv run cold-orbit playtest --out runs/round-NN-x --compare runs/round-MM-y --target <finding id>
```

and record it in `docs/tuning-log.md` with a **Feedback** line naming the issues that prompted it. Presentation changes need no round, but still get a log line so the next feedback can be read against them.

## 6. Ship and listen again

A push to `main` publishes the page, and every response after that carries the new build. Compare the two builds:

```bash
uv run cold-orbit feedback report --build <old commit> --out runs/feedback-before
```

```bash
uv run cold-orbit feedback report --build <new commit> --out runs/feedback-after
```

Did the theme stop coming up? Did enjoyment, play-again or planning time move? Write the answer under the change's entry in the tuning log, and close the issues it settled.
