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

Reconcile the separate foundation hardening work before changing the lifecycle.
The native provider pilot should check name shadowing by personal or enterprise
skills and confirm `/skills` discovery separately from model execution. Escape
control characters when displaying catalog text in the interactive preview.

## Stage 2 proposal: multi-file state

Keep the current `installation.json` and checkout lock. Treat records without a
version as v1 and add an explicit `version: 2` to the new format. Validate the
entire record before use and stop on unknown versions, invalid transitions, or
content hash mismatches. Preserve `current`, `previous`, and `pending`. Each
snapshot in v2 maps validated skill IDs to package records with source revision
and a map restricted to `SKILL.md` and `parameters.json`. Every managed file
stores bytes and their digest. Paths are always derived by the Claude adapter.

Migrate v1 under the checkout lock. A v1 entry maps to a package containing
`SKILL.md` with the old text, hash, and snapshot revision. Preserve both current
and previous snapshots, including an unknown legacy revision. Verify the v1
record and finish any v1 pending action through a matching explicit retry using
the recorded bytes before attempting migration. Write the converted manifest
atomically after validating the entire replacement. A failed replacement leaves
the v1 state readable. Legacy commands must continue to operate on managed
packages through the updated engine. Older Nexus binaries must not be used on
converted state. Verify the currently published reader fails closed when given
the proposed v2 layout before approving the final schema.

Build plan operations against the observed manifest and destination states.
Updating a selected package preserves unrelated packages. Removing an optional
file or an explicitly deselected managed package requires a visible removal in
the preview. A directory with unmanaged files is never implicitly adopted.
After confirmation, acquire the lock and repeat preflight checks for every
affected target. A changed precondition invalidates approval. Journal the
approved transition before writing any file. Use atomic replacement per file.
On retry, only the before and after hashes or expected absence are valid. Skip
completed operations and stop on external edits. Retry from the journal without
the catalog. Publish the next snapshot only after verifying all destinations.
Rollback creates a journaled transition to the previous snapshot and uses the
same checks. A first install can be reversed through uninstall.

## Stage 3 proposal: private native instructions and profiles

With separate explicit consent, add one identifiable managed block to the
project-root `CLAUDE.local.md`. Require Git to confirm that the path is ignored
and untracked before previewing a write and immediately before writing or
resuming one. Also confirm a regular unlinked destination inside the project.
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
