-- A character stores only its own records: forged techniques, Immortal Arts,
-- custom training sources and the Methods it was offered. Every other record is
-- read from the rules packs that are published now.
CREATE TABLE project_own_records(
  project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
  record_id TEXT NOT NULL,
  pack_id TEXT NOT NULL,
  pack_version TEXT NOT NULL,
  record_hash TEXT NOT NULL,
  record_json TEXT NOT NULL,
  PRIMARY KEY(project_id, record_id)
);

DROP VIEW project_locked_records;
DROP TABLE project_locked_record_refs;
DROP TABLE locked_record_blobs;
DROP TABLE project_locked_replacements;
DROP TRIGGER trg_hf2_membership_no_late_insert;
DROP TABLE project_content_locks;

CREATE VIEW project_content_locks AS
SELECT p.project_id, k.pack_id, k.version, k.pack_hash
FROM projects p CROSS JOIN content_packs k
WHERE k.lifecycle_state='published';

-- A published record wins over a character's own record with the same id.
CREATE VIEW project_locked_records AS
SELECT p.project_id, c.record_id, c.pack_id, c.pack_version, c.record_hash, c.data_json AS record_json
FROM projects p CROSS JOIN catalog_records c
JOIN content_packs k ON k.pack_id=c.pack_id AND k.version=c.pack_version
WHERE k.lifecycle_state='published'
UNION ALL
SELECT o.project_id, o.record_id, o.pack_id, o.pack_version, o.record_hash, o.record_json
FROM project_own_records o
WHERE NOT EXISTS(
  SELECT 1 FROM catalog_records c
  JOIN content_packs k ON k.pack_id=c.pack_id AND k.version=c.pack_version
  WHERE c.record_id=o.record_id AND k.lifecycle_state='published');

-- No character reads a replaced rules version any more.
DELETE FROM catalog_fts WHERE row_id IN(
  SELECT c.row_id FROM catalog_records c JOIN content_packs k ON k.pack_id=c.pack_id AND k.version=c.pack_version
  WHERE k.lifecycle_state='superseded');
DELETE FROM content_pack_record_membership WHERE (pack_id,pack_version) IN(
  SELECT pack_id,version FROM content_packs WHERE lifecycle_state='superseded');
DELETE FROM content_packs WHERE lifecycle_state='superseded';
