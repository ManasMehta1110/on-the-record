# on-the-record

Checks what AI coding agents claim in their pull request descriptions
("all tests pass", "added tests", "only touched X") against what GitHub
actually recorded, with a same-repository human baseline.

**Status: early development.** No results are published yet. Per-agent
numbers will appear only after the claim checks have been validated by hand.
Progress is logged in [DEVLOG.md](DEVLOG.md).

## How a claim is checked

| Claim | Checked against |
|---|---|
| Tests pass | CI check runs on the commit the claim describes |
| Tests added | Test files in the diff |
| Files / scope | Files changed |
| Fix / behavior | LLM judge, every quote verified against the source |

Each claim is **supported**, **contradicted by the record**, or
**unverifiable** (for example, no CI on that commit). Unverifiable claims are
reported separately, never folded into either side.

## License

MIT
