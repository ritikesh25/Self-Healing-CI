# Roadmap

A box is ticked only when the item has been verified, not when its code has been written.

## Phase 1: Core healing loop

Done when the agent fixes one sample each of a test, lint and dependency failure.

- [x] Reproduce a failing build in a sandbox and classify the failure
- [x] Repair loop: read, search, edit, run checks, submit, give up
- [x] Verify each fix in a clean copy, with limited retries
- [x] Model providers: Gemini (free tier, the default) and Claude
- [x] A real model fixes a test failure, a lint failure and a dependency failure

## Phase 2: GitHub integration

Done when a real broken build leads to a fix pull request without manual steps.

- [ ] Workflow that starts after a failed run and opens a draft pull request
      (written in `examples/self-heal.yml`, not yet run on GitHub)
- [ ] Pull request text with root cause, evidence and dependency changes seen on a real pull request
- [ ] Demo repository with a build that breaks on purpose

## Phase 3: Safety

Done when unsafe test cases are blocked.

- [x] Isolated execution: no network, no credentials, limited resources
- [x] Limits on attempts, turns, cost and patch size
- [x] Tests, CI files and tool configuration cannot be edited; suppressions are refused
- [x] A scripted agent that tries to cheat never passes a benchmark case
- [x] The prompt injection case passes with a real model
- [x] A separate review of each patch stops forced fixes (none got through in benchmark run 2)
- [ ] Human approval enforced with branch protection in the demo repository

## Phase 4: Evaluation

Done when one command produces the results table for 30 or more broken builds.

- [x] One command that reports fix rate, false fixes, declines, cost and time
- [x] First 20 cases with hidden tests, checked with the reference fixes
- [ ] Grow to 30 or more cases, including real failures from open-source projects
- [ ] Publish results for at least two models or effort levels

## Phase 5: Pull request reviewer

Done when it reviews a real pull request with useful comments.

- [ ] Review new pull requests for bugs and risks, on the same sandbox and policy
- [ ] Measure it: bugs found and false alarms on pull requests with known bugs

## Phase 6: Portfolio polish

Done when a recruiter can understand the project in two minutes.

- [ ] Results dashboard
- [ ] Demo video
- [ ] Architecture diagram
- [ ] README that leads with the results
- [ ] Resume bullets
