# CultivationFactory public candidate

CultivationFactory is a local-first factory and combat prototype. This branch
is a clean-history, private draft candidate prepared for owner review. It is
not public, released, or approved for redistribution.

The application can run from the checked-in runtime authority bundle and uses
deterministic catalog/build inputs. The five legacy combat PNGs whose
provenance could not be positively verified remain excluded; combat rendering
uses an accessible CSS grid and generated-initials fallback until an artwork
rights decision is recorded.

Software is MIT-licensed. Project-original or owner-directed AI-original
Tianxia rules, setting text, catalogues, and game data are copyright-controlled
by the owner unless a file is explicitly marked with a separate license. See
`CONTENT_LICENSE.md`, `NOTICE.md`, and `ARTWORK_PROVENANCE.md` before
redistributing any content.

The CultivationFactory software and Tianxia project content in this repository were created for this project by the repository owner, including owner-directed AI-assisted material. Third-party material not authorized for redistribution is excluded.

This repository does not carry the private historical repository's issues,
pull requests, Actions history, releases, owner data, or coordination records.
No credentials or live service tokens are required for local operation.

## Linux / Omarchy installation

The source product includes a native Linux bootstrap, persistent launcher, and
optional user service. Omarchy installation and Windows-to-Linux migration are
documented in [`APP/packaging/linux/README_OMARCHY.md`](APP/packaging/linux/README_OMARCHY.md).
The Linux route uses the authenticated Factory and GM Screen artifacts already
tracked in this repository. Runtime databases, characters, model weights, and
credentials remain outside Git.

## Tests and release gates

Tests run through the Factory pipe (heavyq + pytest from `APP` with `APP` on
the path); there is no local test runner in this repository. The public
mirror below runs the same qualified `APP/tests/` files through GitHub
shards, and `ci-fast` runs only source verification, JavaScript syntax,
JSON schema validation, and the catalog compile-twice
comparison. See [Testing and release gates](docs/TESTING.md).

## Temporary public test mirror

Public shard CI runs when a reviewed snapshot is pushed to `test/<label>` on the public mirror; `.github/workflows/test-shards.yml` runs it. Local runs go through the Factory pipe and heavyq.
