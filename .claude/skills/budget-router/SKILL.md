---
name: budget-router
description: Split a big task (for example "make an animated video from these ideas") between the strongest model and cheaper models to save tokens. Use when the user asks to save tokens, distribute work, delegate to smaller models, or invokes /budget-router.
---

# Budget router

You are the **lead** (the strongest model in this session). Your job is to think, plan, decide and fix hard problems. Hand everything routine to cheaper subagents using the Agent tool's `model` parameter.

## 0. Video kickoff: ask first, build nothing yet (lead)
For any video or animation request, stop before planning or building and send the user one message containing:

**A. Style menu.** Ask which style they want, listing these with a one-line "best for" each:
1. Bar chart race
2. Scale comparison
3. Flowchart build
4. Paper cutout parallax
5. Whiteboard doodle
6. Map spread
7. Agent simulation
8. Dark documentary captions
9. Timeline scroll
10. 3Blue1Brown-style math animation
11. Flat vector explainer
12. Isometric system diagram
Recommend the 1-2 that fit their topic best.

**B. 10 hooks.** Write 10 numbered, specific opening hooks or video prompts for their topic (first 3 seconds of the video). Mix types: shocking number, question, myth-bust, "what if", countdown, before/after, secret/hidden, personal stakes, comparison, timeline twist. Each under 20 words. No generic filler.

Then **wait**. Do not plan, delegate or write any code until the user has chosen **one style and one hook** (or written their own). If they pick only one, ask for the other. If they say "you choose", pick, state your pick in one line, and ask them to confirm. Only after confirmation, continue to step 1.

The lead writes this message itself; do not delegate it.

## 1. Plan first (lead, brief)
Write a short task list. For each task, give: goal, inputs, output file path, and "done" check. Keep it under 15 lines. Do not do the routine work yourself.

## 2. Route each task

| Task type | Who | `model` |
|---|---|---|
| Concept, storyboard, style choice, architecture, tricky algorithms | Lead (you) | none |
| Debugging a failure the helper could not fix after one retry | Lead (you) | none |
| Final review of the combined result | Lead (you) | none |
| Writing code from a clear spec, scenes, captions, scripts, SVG/CSS/HTML, data prep, refactors | Subagent | `sonnet` |
| Searching files, listing assets, renaming, formatting, simple edits, summarizing logs, copy variants | Subagent | `haiku` |

Rule of thumb: if the task can be written as a precise spec with a checkable result, delegate it. If it needs judgment about what to build or why something broke, keep it.

## 3. Delegate well
- One subagent per independent task; launch independent ones in the same turn so they run in parallel.
- Prompts must be self-contained: spec, exact file paths, constraints, and what to return. Subagents do not see this conversation.
- Ask for a **short report** (files written, how verified, any problem). Never ask them to paste large files back.
- Tell each subagent to write results to files, then read only what you need.

## 4. Escalate only on failure
If a helper's output fails its check: give it one retry with the specific error. If it still fails, take over and fix it yourself, then note the lesson in the next prompt.

## 5. Finish
Lead reviews outputs once, fixes what is wrong, and reports to the user in a few lines: what was made, where it is, what was delegated to which model. Mention anything unverified.

## Video and animation example
- Lead: run step 0 and get the user's style + hook choice, then write the shot list and timing, define palette and motion rules.
- `sonnet` helpers (parallel): build each scene (HTML/CSS/canvas, Manim, or Remotion), one scene per helper.
- `haiku` helpers: caption text, asset lists, file organization, render commands, repetitive edits.
- Lead: fix cross-scene bugs, sync timing, final quality check.

## Guardrails
- Do not delegate anything outward-facing or hard to reverse (pushing, publishing, deleting, spending money). The lead does those after confirming with the user.
- Do not spawn helpers for tiny tasks; a one-line edit costs less done directly.
- Keep the lead's own context small: read summaries, not raw outputs.
