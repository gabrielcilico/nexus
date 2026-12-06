# Setup Wizard lifecycle design

## Stage 1 boundary

`nexus.setup_plan.build_plan` accepts an explicit package selection and a full
commit SHA in a local catalog checkout. It reads the commit tree directly, so
changes in the index and working tree cannot alter the preview. The approved
commit identifies the content. The caller is responsible for approving its
origin. `core/skills` takes precedence over the legacy `skills` layout when
present as a tree. The plan contains the consumer root, revision, immutable file
bytes, relative destinations, and digests. Each selected destination must be
vacant. The plan is read-only and represents creations only.

The parameter reader checks the machine-facing fields demonstrated by CFG-001
at Toolkit commit `bf203f6e487a9e839dfec1e516e8531aa42713f0`. Each declaration
requires `type` equal to `string` and a boolean `required` flag.
`allowedValues`, when present, must be an array of strings. The reader
preserves the original bytes. Parameter key syntax, descriptive fields, example
membership, enum cardinality and uniqueness, and validation of configured
values are deferred. Agree on additional type tokens, defaults, and constraints
with the Toolkit before the interactive parameter engine uses them.

Reconcile the separate foundation hardening work before changing the lifecycle.
The native provider pilot should check name shadowing by personal or enterprise
skills and confirm `/skills` discovery separately from model execution. Escape
control characters when displaying catalog text in the interactive preview.

## Stage 2 proposal: multi-file state

### Compatibility and migration

Keep `installation.json` and the existing checkout lock. Recognize v1 by its
strict unversioned shape. Use a disjoint v2 envelope with exactly `version: 2`
and `state`, with `current`, `previous`, and `pending` nested inside `state`.
Reject unknown versions, invalid transitions, duplicate keys, or hash
mismatches before any managed write. In each snapshot, map validated skill IDs
to packages with a source revision and a file map restricted to `SKILL.md`
and `parameters.json`. Store bytes and digests per file. Derive paths through
the Claude Code adapter.

The hardened v1 reader on main (since merge `f8ad563`) rejects this envelope
during schema validation. The earlier reader at `9199017` parses JSON without
schema validation. Its mutations
access the missing top-level `pending` key before any managed write, and
status accesses the missing `current` key. It may create or acquire the lock
and report a `KeyError`, but must leave managed files and the manifest intact.
Adding a version to the existing top-level shape would leave the older reader
able to enter its mutation path. Require compatibility tests against both old
readers before shipping v2. Keep legacy CLI entry points working through the
new engine. Binary downgrade against converted state is unsupported.
In an isolated Windows fixture, `status` and `uninstall` at `9199017`
raised `KeyError` and the hardened reader at `8a0d6b3` rejected the manifest.
Both left the fixture manifest and surviving skill file byte-for-byte intact.

Migrate under the checkout lock on a confirmed mutation that needs v2.
Read-only commands can project v1 into the internal model in memory. Validate
the complete v1 record and convert both `current` and `previous` entries to
packages containing one `SKILL.md` with identical bytes and hash and the
snapshot's revision. Preserve null revisions and a null previous snapshot.
A non-null v1 `pending` blocks conversion. Finish it with the matching legacy
command and the recorded bytes, verify the result, then require a fresh
preview before moving to v2. Keep an invalid or ambiguous pending record for
recovery from a trusted backup. Atomically replace the validated converted
manifest. After interruption around replacement, validate the manifest on
disk and dispatch by its observed format. Conversion changes no project files.

### Transition and recovery

Plan against the observed manifest and destination states. Updating selected
packages preserves unrelated packages. Preview optional-file removals and
explicit managed-package removals. Never implicitly adopt an unmanaged
destination. After confirmation, acquire the lock and revalidate the manifest
and every affected path. A changed precondition invalidates approval.

| State | Record and recovery behavior |
| --- | --- |
| Idle | `pending` is null. No target mutation occurs until the new record is written. |
| Applying | `pending` holds the approved action, before and after states, and direction `forward`. Leave `current` and `previous` unchanged. Preflight all affected paths. Each must match the before or after state, including expected absence. Apply only remaining operations. Retry after interruption before the first write, between files, or after the last write using the recorded bytes. |
| Reversing | Require separate confirmation and preflight the same paths. Persist direction `reverse` before touching a target. Restore only files that match a recorded state. Once recorded, reverse direction survives interruption. A forward retry cannot switch it back. |
| Finalizing | Verify affected paths against the selected direction. Forward completion atomically publishes `current = after`, `previous = before`, and `pending = null`. Reverse completion clears `pending` and retains the original snapshots. A retry after project writes and before finalization verifies the converged targets and commits the record. |

Any mismatch blocks the attempt before further writes. Preserve the record
and report affected paths without exposing private contents. The user can
restore a recorded state and retry. Reversing a creation removes only an
exact recorded after-state file. Reversing a deletion restores only to a
vacant target. Preserve unrelated files and directories in both directions.
Rollback of a completed operation uses `previous` in a separately journaled
transition.

### Checkout ownership and durability

`installation_data(project)` uses `installations/<project-key>` under the data
root. `project_data(project, domain)` uses
`domains/<domain>/projects/<project-key>`. The key hashes the normalized
canonical checkout path. Keep one manifest and lock per checkout within the
shared data root, across domains. Domains scope private preferences. They
cannot own independent copies of the same Claude project destinations and
provide no OS access separation. Separate OS accounts or `NEXUS_DATA_DIR`
values use separate locks and state. They must avoid concurrent operations on
the same checkout.

Reuse same-directory temporary files, file flush and `fsync`, and atomic
replacement per file. The lock coordinates cooperating processes sharing a
state location. External editors remain outside that lock. The journal supports
process interruption recovery when its writes survive. The current primitives
provide no multi-file atomicity, parent-directory synchronization, or portable
power-loss guarantee for replacement or deletion. If an expected record is
missing, invalid, or disagrees with both recorded states, preserve surviving
files for manual recovery. A matching hash alone does not establish ownership.

## Stage 3 proposal: private native instructions and profiles

With separate explicit consent, add one identifiable managed block to the
project-root `CLAUDE.local.md`. Require Git to confirm that the path is ignored
and untracked before previewing a write and immediately before writing or
resuming one. A failed index or ignore inspection cannot establish privacy.
Also confirm a regular unlinked destination inside the project.
Reject ambiguous markers, unmanaged conflicting values, and a modified managed
block. Preserve all bytes outside the block. A tracked or nonignored destination
blocks this write. The user can independently authorize a local exclusion such
as `.git/info/exclude`, then rerun the preview, or save a profile without native
instructions. A profile-only preference is unavailable to Claude automatically.

Include the generated block in the approved preview and record the complete
file digest as a first-apply precondition. In the recovery journal and snapshots
store only managed block bytes and their before/after hashes, plus the minimal
metadata required to locate the exact block. Keep these records outside Git
working trees under the private Nexus data root. Require owner-only data access
on POSIX and a verified private inherited ACL on Windows before persisting
private block bytes. Keep block contents out of diagnostics and status output.
Do not store the user's surrounding instructions in snapshots. For a retry or
rollback, read the current file again and change only an unchanged identifiable
block. If a pending insertion can no longer be located safely because the file
changed before the insertion, stop for a fresh preview. If an existing block is
edited or ambiguous, keep the file and stop. Removing a block preserves any
subsequent user edits outside it.
Include any inserted separator bytes in the managed block. Keep an existing
user-owned file even when removing the block would leave it empty.

Journal package and block transitions together under the project installation
lock, before installing either. Run the package operations first, then the
private block operation. If the process stops after the package write, status
reports an incomplete operation. Retry verifies the package and finishes the
block from the journal. If privacy checks fail during recovery, leave the
operation pending. Provide a separately confirmed reversal using recorded
before states if completion becomes impossible. Reversal must keep drifted
files and must pass the same block privacy checks before writing private text.
Verify both destinations before finalizing the installation snapshot.

Save an explicitly requested profile after installation and block verification.
Store it under the selected domain and canonical checkout key. Write it
atomically without overwriting concurrent edits. A profile failure leaves the
installation complete and must be reported as a separate outcome. A repeated
setup can save the profile after verifying the installed state, without rewriting
the package or instructions. The profile does not determine the actual state of
files installed in the checkout.
