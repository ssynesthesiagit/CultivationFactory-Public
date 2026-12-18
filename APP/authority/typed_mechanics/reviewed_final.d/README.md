# Reviewed record ownership

Each record ID has exactly one executable review across `reviewed_final.json`
and the JSON files in this directory. The builder rejects duplicate ownership,
even when the rows are identical, and duplicate JSON keys. File ordering is not
override precedence.

Use `<record-id>.json` for a record's owner (or one stable content-family file
for related records). Edit that owner rather than adding another review under a
worker's name. The existing base file and uniquely owned legacy shards remain
inputs during migration; they have no special precedence.

The first migration moves the ten previously overlapping records into files
named for their IDs, preserving the former winning rows verbatim. Shadow copies
are deleted, not merged; reviewer annotations in the winning rows and repository
history retain provenance. The unreachable first Coagulate `effects` field is
also deleted, retaining the effective second value.

Only ownership changes here. Exact printed-text hashes, review completeness,
owner-edit carry, and the builder's inference/review phases are unchanged.
Further migration of uniquely owned legacy shards can be done family by family,
proving the complete generated outputs remain identical each time.
