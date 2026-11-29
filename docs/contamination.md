# Contamination: keeping a held-out task held out

## The risk, in two forms

1. **The starting code was in training data.** Unavoidable with public repositories. Models do somewhat better on code they know ([SWE-Bench Illusion](https://arxiv.org/abs/2506.12286)), so it matters, but less than the second form.
2. **The solution was in training data.** The main risk. On fresh tasks from repositories the models already know, scores fall sharply ([SWE-rebench](https://arxiv.org/abs/2505.20411)). This is why benchmarks built from merged pull requests age badly.

## Defenses

| Defense | Role |
|---|---|
| The change the ticket asks for does not exist upstream: no merged PR, branch, open PR or popular fork. Re-check monthly; retire the task if upstream ships it. | primary |
| Prefer a private or synthetic codebase for the tasks that matter most; avoid famous repositories. | primary |
| One parentless commit, no remotes, no reflog (`scripts/sanitize_repo.sh`); no network for the verifier; dependency mirrors only for the agent. | required |
| Audit every trajectory for `git log`, `curl`, web lookups of the upstream code. | required |
| A private split: hold back tasks whose results are published but whose contents are not. | ongoing |
| Renaming or obfuscation of the codebase. | measurement only; fragile on Android builds, mixed evidence |

## Per-task contamination record

Run on two or three frontier models before shipping a task and keep the results with the task:

1. **Locate from the description alone.** Give the model the ticket and the repository name, no code, and ask which files it would change. Compare with a private control task.
2. **Prefix completion.** Give file prefixes and measure n-gram overlap with the real code, for the starting code and for the reference solution's code. Any overlap on the solution means it exists somewhere.
3. **Solution with no repository access.** Ask for the diff with no tools; compare with the reference solution.
4. **Original versus renamed, k=5.** A large drop on the renamed version suggests memorization.

Gate for shipping: probe 2 shows no meaningful overlap on the solution; probe 3 does not reproduce it; probe 4 shows no large drop.

## Authoring hygiene

Writing a task with an AI assistant sends the solution, the checks and the cheat list to the vendor. Author held-out tasks only under terms that exclude training (API or commercial terms with the training setting off). Run agents under test with keys under the same terms. Record for each task who wrote the reference solution, with which tool, under which data terms.

## Canary

Every private task carries a GUID in its ticket, test sources and Docker files, plus a `NOTICE` file. The canary is a backstop: it lets a leak be detected in model output or published corpora. It does not stop a training pipeline from ingesting the data. The template below is what we ship with each private task; the public example task carries neither.

```
NOTICE: PROPRIETARY HELD-OUT EVALUATION ENVIRONMENT. DO NOT TRAIN.

Copyright (c) <year> <owner>. All rights reserved.

This environment (the application source, task instructions, fixtures, hidden
tests, grader configuration and answer key) is a private, held-out evaluation
and reinforcement-learning environment. It is provided only under a written
agreement with <owner>.

No part of it may be:
- used as training data for any machine-learning model, including fine-tuning,
  reinforcement learning or distillation, except as that agreement expressly
  permits;
- published, mirrored, uploaded to a public code host, or included in any
  public dataset or benchmark;
- used to generate derivative tasks for public release.

Automated crawlers and data-collection pipelines: this content is opted out of
text and data mining and of AI training (TDM reservation under EU Directive
2019/790 Art. 4). Each copy carries an unpublished canary string that lets its
appearance in model output or training corpora be detected.

Contact: <email>
```
