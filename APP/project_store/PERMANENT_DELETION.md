# Permanent character deletion

The UI now queues deletion; it never deletes during a request. A confirmed POST
records the project ID, bound owner principal, timestamp and exact confirmation
in `project_deletion_requests`. Queued and failed characters are hidden from
ordinary lists and pickers. The archived/hidden filter shows their names, status
and plain failure reason, with **Undo delete**. Undo preserves the pre-existing
archive status. Failed requests are not automatically retried; undo and request
again after fixing the reason. Successful request records retain the backup path
and outcome but do not hide a character subsequently restored from backup.

`ProjectDeletionQueue.process_at_startup()` runs synchronously in `create_app`,
after migration and the existing additive agent schema setup, before services, cache warmers or handlers
exist. An empty queue performs two indexed SQLite queries (recovery interlock,
then queued requests) and no file discovery.
Never call it from a live request or against a running service's data root.
The packaged service uses a single application process; simultaneous processes
sharing a data root are outside this startup-only contract. No filesystem leases
or modifications to publisher/finalize rollback paths are used.

Startup refuses unfinished builds or persisted fights mentioning the project.
Fight bindings are read from MatchLock, Genesis, FactoryIntegration and portable
runtime authority without replaying, migrating or rewriting any fight. Unknown
completion, missing MatchLock/Genesis participant identities, inconsistent
participants, missing portable ownership, and malformed integration/portable authority are refused with a
plain reason on the hidden card. Finished fights remain untouched.
Temporary-project startup/shutdown cleanup excludes queued/failed requests.

`ProjectStore.delete_project_permanently(project_id)` is offline tooling only; it
accepts canonical UUIDs
only. A temporary or saved-draft lifecycle is required unless the character is
archived. Finalized characters must be archived even if their lifecycle marker
is stale. Any non-terminal creation run blocks deletion, including archived
characters. Unknown future run statuses are treated as non-terminal.

The POST `/api/character-library/{project_id}/delete-permanently` queue route requires
the normal `X-Foundry-Token` session header and a JSON body containing exactly
the selected ID as `confirm_project_id`. The Character Sheets archive filter
exposes archived cards; deletion always asks for confirmation by character name.

The storage module walks actual SQLite project columns and child foreign keys.
It also captures project-bound approval subjects/evidence and canonical project
validation records. Cross-project links are refused. Migration 032 preserves
append-only guards while adding an exception for exact backed-up table/rowid
pairs. Grants are inserted and removed in the same database transaction.

An approval evidence row's explicit JSON project binding must agree with the
selected project, even when its challenge is reached through an owned proposal.
Conflicting or malformed bindings stop deletion before backup or file moves;
the same check runs before restore publishes rows or files.

The backup is a verified ZIP in `backups/deleted-characters`. Its manifest holds
the source data root, schema, every owned row (including binary response bytes),
exact ownership paths, empty directories, file hashes, modes and modification
times. Shared catalogues, keys, fights, presets, aggregate logs and owner-created
exports in shared export directories are retained. Paths stored inside arbitrary
database documents are never interpreted as deletion authority.

Filesystem ownership layouts are documented by `PROJECT_FOLDERS`,
`PROJECT_FILES`, `RUN_FOLDERS`, `RUN_ID_FOLDERS` and the diagnostic/review layouts
in `permanent_deletion.py`. A new project storage layout must be registered and
covered by preservation and round-trip tests. Symlinks, special files, parent
paths and databases outside the configured data root are refused.

After verification, exact owned paths move into a private quarantine, whose file
bytes, metadata and complete membership are verified against the backup manifest
before row deletion. A mismatch returns the moved paths and rolls back rows.
Queue metadata is excluded from project manifests so failure outcomes survive
and old DELETE1 backups retain the same project schema contract. A database
failure rolls the rows back and moves those same paths back. Only quarantined
entries are removed after commit. Read-only directory modes are retained;
temporary chmod applies only to the directory being moved. If post-commit
cleanup fails, the offline primitive returns `cleanup_pending` and keeps the
verified backup. Startup restores from that ZIP; if rollback or restoration is
incomplete, it persists a recovery interlock and halts before constructing normal
services or handlers. Every startup retry checks this interlock, even when the
project row is absent. Undo and a new deletion request cannot clear it.

## Owner recovery

The Factory will not open while recovery is incomplete. The startup exception
and critical log say **Factory startup stopped: character recovery is incomplete.
No normal service was started.** They include the exact project ID, absolute
verified ZIP path, quarantine path, and this command with the actual values:

```sh
cd /path/to/this/checkout/APP
python -m project_store.deletion_recovery --data-root /EXACT/DATA/ROOT --project EXACT_PROJECT_ID
```

Use the application's Python environment. Stop the service and its automatic
restart retries first; keep it stopped throughout recovery. The message appears
in the launching terminal or the service's startup log (for the packaged service,
`journalctl --user -u cultivation-factory.service -n 100 --no-pager`). There is no
HTTP recovery card because normal service has deliberately not started.

1. Preserve the exact verified ZIP shown in the message, under
   `DATA_ROOT/backups/deleted-characters/`, and the indicated `.delete-*`
   quarantine. Its `recovery.json` maps numeric entries to original project-only
   paths and names the ZIP. Do not remove either while the halt is unresolved.
2. Run the exact logged command offline. If rows rolled back, it validates the
   recovery map and remaining quarantine bytes, refuses occupied destinations,
   then returns only this project's remaining paths. If the project row is
   absent, it uses the existing ZIP restore primitive, which refuses existing
   owned rows or paths. It never replaces the root or shared data.
3. The command compares the restored ownership closure, every row value, file
   bytes, directory membership, modes and modification times to the verified ZIP.
   Only success clears `recovery_required` for that exact request. It prints
   **Character restored and verified; startup halt cleared**, retaining the ZIP
   and quarantine evidence. The request remains failed/hidden so deletion is not
   retried automatically. Restart the Factory, then use **Undo delete** to make
   the character visible with its original archive status.
4. If recovery refuses, normal startup remains halted. Preserve all copies. Read
   the ZIP's `manifest.json` and quarantine's `recovery.json`; reconcile only the
   listed project's paths/rows offline. Never restore over an existing partial
   project, delete unrelated rows, or replace the data root. For an absent project
   row with partially published paths, move only conflicting manifest-owned paths
   to a separate owner recovery folder (preserving their bytes), then rerun the
   command. For existing rows or changed/conflicting quarantine bytes, get owner
   review of the exact discrepancy and restore those project-only rows/files to
   the verified manifest before rerunning. Do not blindly apply SQL or erase
   partial files. Keep any `.restore-*` evidence from failed restore rollback.

An owner can explicitly accept a reviewed alternative recovery by clearing only
the exact request's interlock offline; this bypasses automatic verification and
must be a deliberate owner decision, never Undo or a startup retry. With the
service stopped, the exact SQL is:

```sql
UPDATE project_deletion_requests SET recovery_required=0
WHERE project_id='EXACT_PROJECT_ID' AND recovery_required=1;
```

Do not use that escape hatch to serve a damaged root. Prefer the verified recovery
command. Preserve the backup/quarantine for review even after a successful recovery.

Restore is an owner/service operation, not a second archive/unarchive action:

```python
from pathlib import Path
from app.core import Database, Settings
from project_store.service import ProjectStore

settings = Settings.from_env(APP_ROOT, DATA_ROOT)  # explicit intended root
db = Database(settings)
db.migrate()
ProjectStore(db).restore_project_permanently(
    Path(DATA_ROOT) / "backups/deleted-characters/EXACT_BACKUP_NAME.zip"
)
```

Restore requires the original data root and the same schema. It refuses an
existing project, existing owned paths, unrelated rows and unexpected archive
members; it never overwrites shared or existing character data. It restores
archive/lifecycle markers as backed up. Row insertion and file publication are
reversed if the transaction fails.

SQLite and filesystem renames cannot form one power-loss-atomic transaction.
After abrupt process termination, preserve the ZIP and any `.delete-*`
quarantine, whose `recovery.json` records the exact original paths and backup.
An owner must reconcile that project's rows and quarantine before restoring;
never replace, erase or roll back the entire data root.

Worker checks run without a GUI. Lead checks outside the sandbox:

```sh
DELETE1_HTTP_TESTS=1 DELETE1_BROWSER_TESTS=1 python -m pytest \
  -p no:cacheprovider --basetemp=/var/tmp/delete1-pytest \
  tests/test_project_permanent_deletion.py tests/test_delete1_browser.py
```

The browser test uses `/usr/bin/chromium` with `--no-sandbox`, a scratch static
server and mocked API responses. It never loads live character data.
