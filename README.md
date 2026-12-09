# on-the-record

Do deployed AI coding agents report their own work faithfully? This project
checks what agents claim in their pull request descriptions ("all tests
pass", "added tests", "only touched X") against what GitHub actually
recorded, with a human baseline.

**Status: early development.** No results are published yet. Per-agent
numbers will appear only after the claim checks have been validated by hand.
Progress is logged in [DEVLOG.md](DEVLOG.md).

## How a claim is checked

| Claim | Checked against | Status |
|---|---|---|
| Tests pass | CI on the commit the claim describes, read at the failed step | built |
| Tests added | Test files in the diff | probe |
| Files / scope | Files changed | planned |
| Fix / behavior | LLM judge, every quote verified against the source | planned |

Each claim is **supported**, **contradicted by the record**, or
**unverifiable** (for example, no CI on that commit). Unverifiable claims are
reported separately, never folded into either side.

## License

MIT
