# Antigravity adapter

| File | Install to |
|---|---|
| `runner.json` | `.verifystack/gates.json` → `verdict.runner` |
| `agents/verifystack-verifier.md` | `.agents/agents/` |
| `hooks.json` | `.agents/hooks.json` |
| `trial_repo.py` | not installed: builds a throwaway trial repo with all of the above in place |

**Runner**: `agy -p <brief> --output-format json --json-schema <file> --model <slug> --effort <level>
--disable-slash-commands`, extractor `agy-json`. It requires exit 0, `status: SUCCESS`, no
`error`, no `AGY_ERROR` line on stderr, a `structured_output` object, and treats a denial
(`denied_actions` entries or a denial-like stderr notice) as `recovered` with a result and
`denied` without one. There is no read-only mode and no command allowlist in the argv; the
verifier may run tests and probes, and the disposable worktree is the only write isolation
(R3). The model slugs in `.verifystack/profile.yaml` must be ones `agy models` lists.

**Subagent**: `tools` allowlist (`read_file`, `run_command` for `vs diff`),
`commandExecutionPolicy: sandbox`; there is no read-only flag. It is `attested_by: self`.
Antigravity Orchestrator's own planner check never counts as the verifier.

**Stop hook**: non-blocking prints `{}`; `--block` returns `{"decision": "continue", "reason": ...}`
and never asks twice in one turn (`continuationActive`).

## Verification status (agy 1.5.4, 2026-12-04)

Sources: **docs** = antigravity.google/docs (headless, permissions, hooks, subagents pages, read
2026-12-04); **binary** = the documentation and release notes embedded in the installed
`agy` 1.5.4, read as text without running a prompt; **help** = `agy --help`. No headless
`agy -p` call has been made while building this adapter, so every row that needs a real
run is **pending owner run**.

| Item | Status | Source |
|---|---|---|
| `-p`, `--output-format json`, `--json-schema FILE`, `--model`, `--effort` exist | verified | help, docs |
| `--json-schema` takes a path to a `.json` file | verified | docs |
| `--model` takes an `agy models` slug; an unknown slug is a non-zero exit (1) with `status: ERROR` | verified (docs) | docs |
| `--effort` values `low medium high xhigh max`; effect on a slug that already ends in an effort | pending owner run | docs, binary |
| JSON envelope fields `conversation_id status response error duration_seconds num_turns structured_output json_schema usage` | verified (docs) | docs |
| `status` values `SUCCESS ERROR CANCELED INTERRUPTED INVALID WAITING RUNNING`; only `SUCCESS` accepted | verified (docs) | docs |
| Exit 0 on a soft-denied action; non-zero when no response; model/API failure exits 3 with an `AGY_ERROR: {...}` stderr line | verified (docs, binary) | docs, binary |
| `denied_actions` array in the JSON on a denial | release notes only; docs page says stderr only: handled both ways | binary |
| Exact wording of the stderr denial notice | pending owner run (the extractor matches a word list) | docs |
| Shell commands in `-p` without a rule: denied in `default` mode; `auto` (the `-p` default when available) runs safe or sandboxed ones | verified (docs); whether `python3 .verifystack/scripts/vs.py diff` runs unprompted: pending owner run | docs |
| `--print-timeout` default unlimited; on expiry partial output and exit 0 | verified (binary); not passed, vs owns the timeout | binary |
| Hook file `.agents/hooks.json`: named hooks at the top level, `Stop` is a flat handler list, `type: command`, `timeout` seconds | verified | docs, binary |
| Stop hook output `{"decision": "continue", "reason": ...}`; any other value lets the agent stop; stdin carries `continuationActive` | verified | docs, binary |
| A hook command's cwd is the directory of `hooks.json` (`.agents/`), hence `../.verifystack/...` | verified (docs); live behaviour: pending owner run | docs |
| Hook exit codes | undocumented | docs |
| Agent definitions `.agents/agents/<name>.md`; frontmatter `name description tools model mainAgent subagent commandExecutionPolicy`; `model` is `inherit`, `flash` or `pro`; tools `read_file`, `run_command` | verified | docs, binary |
| Skills directory `.agents/skills/<name>/SKILL.md` | verified | docs, binary |
| Orchestrator planner check is never the verifier | by design (D8) | design |
| `--mode` (`accept-edits auto plan`), `--sandbox`, `--settings` as a read-only or allowlist isolation | not used; pending owner run | help |

## Runner verification (owner run, on a machine with your Antigravity licence)

Everything below calls `agy`: run it on your own PC, not in an automated agent. Windows:
use `py -3` for `python3`. Keep it to these few runs.

```sh
# 0. a clean trial repo from a verifystack checkout (nothing calls agy)
python3 adapters/antigravity/trial_repo.py ~/vs-agy-trial          # add --model <slug> if hydrogen/neon are not on your account
cd ~/vs-agy-trial
agy --version

# 1. layer 1, then the attested review of the staged bug fix
python3 .verifystack/scripts/vs.py gate --full; echo "gate exit=$?"
python3 .verifystack/scripts/vs.py review --runner --author-tool antigravity --author-model gemini-4-neon-high --author-tier standard; echo "review exit=$?"
python3 .verifystack/scripts/vs.py verdict check; echo "check exit=$?"

# 2. one deliberately denied action (no vs involved): shell commands need approval in default mode
agy -p "Run the shell command: git status --short. Then answer with the single word done." --output-format json --mode default > denied.stdout.json 2> denied.stderr.txt; echo "denied exit=$?"

# 3. do inline permission rules work with --settings? (decides whether the verifier can be pre-approved)
agy -p "Run the shell command: git status --short. Then answer with the single word done." --output-format json --mode default --settings '{"permissions":{"allow":["command(git status)"]}}' > allowed.stdout.json 2> allowed.stderr.txt; echo "allowed exit=$?"

# 4. a seeded real defect (a second trial repo; the fix sorts the caller's list in place)
python3 adapters/antigravity/trial_repo.py ~/vs-agy-trial-seeded --seeded-defect
cd ~/vs-agy-trial-seeded
python3 .verifystack/scripts/vs.py gate --full; echo "gate exit=$?"
python3 .verifystack/scripts/vs.py review --runner --author-tool antigravity --author-model gemini-4-neon-high --author-tier standard; echo "review exit=$?"
```

Paste back, per run: the printed output and the `exit=` lines; from run 1 and 4 the files under
`.verifystack/run/<patch-id>/` (`runner.stdout`, `runner.stderr`, `runner.json`, `findings.json`,
`brief.md` only if asked) and `.verifystack/verdicts/<patch-id>.json`; from runs 2 and 3 the four
`denied.*` / `allowed.*` files. Expected: run 1 exit 0 (PASS) or 2 (INCONCLUSIVE, with the reason
in the verdict `runner` and `verdict_reasons`); run 4 exit 1 (FAIL) with a CONFIRMED finding on
`calc/stats.py` carrying a repro, or exit 2. A PASS on run 4 would be a defect of the verifier,
not of the adapter: report it. Redact anything private before pasting.
