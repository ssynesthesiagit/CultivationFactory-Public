-- A game update removes the rules version it replaces, unless a character in
-- progress is locked to it. These two triggers forbade that; the index lets the
-- cascade from catalog_records find its dependency rows.
DROP TRIGGER trg_hf2_install_receipt_no_delete;
DROP TRIGGER trg_hf2_membership_no_delete;
CREATE INDEX idx_dep_source ON catalog_dependencies(source_row_id);
