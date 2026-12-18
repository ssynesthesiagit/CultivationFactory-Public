-- Store each catalog record once.
--
-- catalog_records.data_json already embeds the raw projection at
-- compatibility.factory.raw_projection, so the separate raw projection
-- column was a second copy of bytes every reader can read from data_json.
-- The membership record bytes were a third copy, byte-identical
-- to catalog_records.data_json for the row with the same record_hash; seal
-- verification now reads those bytes from catalog_records.
--
-- The membership no-delete trigger referenced the dropped column, so it is
-- recreated comparing the archived row's identity fields only.
DROP TRIGGER IF EXISTS trg_hf2_membership_no_delete;
ALTER TABLE catalog_records DROP COLUMN raw_projection_json;
ALTER TABLE content_pack_record_membership DROP COLUMN record_json;
CREATE TRIGGER trg_hf2_membership_no_delete
BEFORE DELETE ON content_pack_record_membership
WHEN NOT EXISTS(
    SELECT 1 FROM uninstalled_content_pack_record_membership u
    WHERE u.pack_hash=OLD.pack_hash AND u.record_id=OLD.record_id
      AND u.record_hash=OLD.record_hash
      AND u.receipt_hash=OLD.install_receipt_hash
)
BEGIN SELECT RAISE(ABORT,'HF2_PACK_MEMBERSHIP_IMMUTABLE'); END;
