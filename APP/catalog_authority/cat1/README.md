# CAT1 registries

Canonical Aspect/talent registries derived from the pinned Bible and
`catalog/aspect_talent_authority_v1.json`. Readers: aspect identity
resolution, the CAT3 compiler's prior registries, the catalog background
choices, and the non-aspect background-route authority.

Rebuild from APP (repo inputs only, no external packs):

    python catalog_authority/cat1/tools/build_cat1_base.py

Validate from APP:

    python catalog_authority/cat1/validators/validate_cat1_overlay.py .
