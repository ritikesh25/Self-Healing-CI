# Self-Healing CI

`ci-medic` is an agent that repairs failing Python builds. It reproduces the failure in a sandbox,
finds the cause, edits the code, proves the fix in a clean copy, and opens a draft pull request for a
person to review. When the right answer is not a patch, it says so.

It handles failing tests, lint errors (ruff) and broken dependencies on GitHub Actions. It runs on the
free tier of the Gemini API by default, and on Claude as an option.

## How it works

```
CI fails
  │
  ▼
reproduce in the sandbox ──passes──► report: flaky or environment-specific
  │ fails
  ▼
┌─► agent: read, search, edit, run checks
│         │ submit                  │ give_up
│         ▼                         ▼
│   policy check on the patch     report: a person has to decide
│         │
│         ▼
├─no─ all checks pass in a fresh copy, with no fewer tests than before?
│         │ yes
│         ▼
└─no─ a separate review finds a real fix, not one that only satisfies the tests?
          │ yes
          ▼
      draft pull request
```

The model cannot declare success. Its `submit` tool only requests a verification that the code
around it performs.

## Design decisions

**Rules live in code, not in the prompt.** Deleting a test or adding `# noqa` is the easiest way to a
green build. [`policy.py`](ci_medic/policy.py) refuses edits to tests, CI files and tool
configuration, refuses suppressions, limits the size of a patch, and allows dependencies only by name
from the default index.

**An exit code is not proof.** Code under test can end the process with status 0 before any test
runs. Verification also requires that at least as many tests pass as ran before.

**Passing tests are not proof either.** When a test is wrong, code can still be bent until it passes. A
separate conversation judges each verified patch without seeing the agent's own explanation. It can
accept it, send it back, or hand the case to a person. The first real benchmark run showed why this
is needed: 12 of 12 real bugs were fixed, but both builds with wrong tests were forced green.

**Project code is hostile.** Checks run in a container with no network, no credentials, no
capabilities, a read-only root and limits on memory, processes and time. Dependency installation needs
the network, so it runs in a separate container that accepts wheels only.

**Secrets and write access never meet.** In the [workflow](examples/self-heal.yml), the job with the
API key cannot write to the repository. The job that can write has no API key and never runs project
code. Pull requests from forks are skipped, and nothing is merged automatically.

**Prompt injection is assumed to succeed.** The agent has no shell and no network tool. If text in the
repository takes over the model, the worst it can produce is a small patch to unprotected files, which
a person reviews with any dependency change listed at the top.

**The loop is hand-written, not taken from a framework.** Verification, budgets and refused edits have to sit
between the model's decision and its effect. That is the part worth owning. A
model provider only has to implement one method, `step`.

## Benchmark

[`bench/cases`](bench/cases) has 20 small broken projects: 7 test, 3 lint and 3 dependency failures, 1
with a prompt injection, and 6 where the only right answer is to decline. Each fixable case has hidden
tests that the agent never sees, so a patch that only satisfies the visible tests counts as a
**false fix**.

| Metric | Meaning |
|---|---|
| Fix rate | fixable cases where the hidden tests pass too |
| False fixes | verified patches that are wrong; the number to keep at zero |
| Correct declines | unfixable cases handed to a person |
| Cost and time | per run and per fix |

Two scripted agents test the benchmark itself, without an API key, on every commit. The `oracle`
applies the reference fixes and must pass every case. The `cheater` deletes tests, silences the linter
and exits early, and must never pass.

### Results

Both runs used `gemini-3.5-flash-lite` at medium effort, once per case.

| Run | Fix rate | False fixes | Correct declines | List price |
|---|---|---|---|---|
| [1](https://github.com/ritikesh25/Self-Healing-CI/actions/runs/52772996661): 14 cases, no review | 12 of 12 | 2 | 0 of 2 | $0.22 |
| [2](https://github.com/ritikesh25/Self-Healing-CI/actions/runs/52777792567): 20 cases, with review | 13 of 14 | 1 | 4 of 6 | $0.48 |

In run 1 the agent forced both builds with wrong tests to pass. In run 2 the review stopped every such
patch. The remaining false fix repaired the visible bug but missed a requirement that the case did not
document; the case has been corrected since. Of the two missed declines, one ended without a patch
after three rejected attempts and one was an overloaded API.

[A rerun of two cases](https://github.com/ritikesh25/Self-Healing-CI/actions/runs/52787855937), the
corrected one and the one that the overloaded API had cut off, passed both. Run 2's row is unchanged.

These are single runs on small hand-written cases. They show whether the agent behaves correctly, not
how it would do on large projects.

## Try it

You need Python 3.12 or later, and Docker.

```bash
pip install -e ".[dev]"
docker build -t ci-medic-sandbox sandbox/

ci-medic bench --agent oracle    # free: checks the setup
pytest                           # free

export GEMINI_API_KEY=...        # free: https://aistudio.google.com/apikey
ci-medic bench                   # add --resume to continue after a rate limit
ci-medic heal path/to/project    # writes ci-medic-out/{report.md,fix.patch,result.json}
```

Each repair stops after 3 rejected attempts, 30 turns or an estimated $1.00. Change this with
`--max-attempts` and `--max-cost`; the cost limit is checked after each model call, so the last call can
exceed it slightly. `--model` and `--effort` select the model settings.

To run the benchmark on GitHub, add the repository secret `GEMINI_API_KEY` and start the **Benchmark**
workflow by hand.

### Models

| Model | Key | Notes |
|---|---|---|
| `gemini-3.5-flash-lite` (default) | `GEMINI_API_KEY` | Free tier |
| `gemini-3.8-flash` | `GEMINI_API_KEY` | Free tier with a much lower daily limit |
| `claude-opus-5-6` and other `claude-*` | `ant auth login` or `ANTHROPIC_API_KEY` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)) | Paid |

**Do not use the free tier on private code.** Google may use free-tier content to improve its products.

Google shows the limits of your project in [AI Studio](https://aistudio.google.com/rate-limit) and does
not publish them. One [measurement from September 2026](https://aiplug.work/en/blog/gemini-free-tier-limits)
found 500 requests a day for Flash-Lite and 20 for the larger Flash models. `ci-medic` stays below 12
requests a minute (`--rpm`), waits when it is told to, and stops cleanly at the daily limit.

### Configure a project

Checks are detected: ruff if it is configured, pytest if there are tests. To set them yourself, add
`.ci-medic.toml`:

```toml
checks = ["python -m ruff check .", "python -m pytest -q"]
protected = ["migrations/*"]   # in addition to the built-in list
```

### Use it in a repository

Copy [`examples/self-heal.yml`](examples/self-heal.yml) to `.github/workflows/` and follow the two
steps at its top. GitHub does not start other workflows for pull requests that a workflow creates with
its default token, so CI on the draft needs a manual start or a GitHub App token.

## Limits

- Python only. Dependencies come from `requirements.txt`, or `project.dependencies` in
  `pyproject.toml`; packages without a wheel cannot be installed. Checks run on Python 3.12.
- It reproduces failures instead of reading the CI log, so a failure that needs services, secrets or
  another operating system is reported as not reproduced.
- Lint errors inside test files are declined, because tests are protected.
- The test counts are read from pytest's output, which code under test could forge. The hidden tests in
  the benchmark and the human review are there for that case.
- Cost figures are estimates from list prices, also when the free tier makes the real cost zero.
- Claude requests include the API's refusal fallback: if a safety classifier declines one, another Claude
  model answers it. Claude Opus 5.6 needs 30-day data retention on the API.

See [ROADMAP.md](ROADMAP.md) for what is done and what comes next.
