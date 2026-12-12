"""The materializer follows the NS1R index identity rather than a second pin."""
import hashlib
import json

import factory_authoring.final_character_materializer as materializer


def test_subpath_index_uses_current_identity_and_rejects_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr(materializer, "_FINAL_CHARACTER_APP_ROOT", tmp_path)
    index = tmp_path / materializer._PACKET_SUBPATH_MASTER_PATH
    index.parent.mkdir(parents=True)
    identity = index.parent / "NS1R_AUTHORITY_IDENTITIES.json"

    def install(content):
        index.write_text(content, encoding="utf-8")
        digest = hashlib.sha256(index.read_bytes()).hexdigest()
        identity.write_text(json.dumps({"files": {index.name: {"sha256": digest}}}), encoding="utf-8")

    install('{"entries": []}')
    assert materializer._bridge_fixed_json(materializer._PACKET_SUBPATH_MASTER_PATH, materializer._ns1r_authority_digest(materializer._PACKET_SUBPATH_MASTER_PATH)) == {"entries": []}
    install('{"entries": [1]}')
    assert materializer._bridge_fixed_json(materializer._PACKET_SUBPATH_MASTER_PATH, materializer._ns1r_authority_digest(materializer._PACKET_SUBPATH_MASTER_PATH)) == {"entries": [1]}
    index.write_text('{"entries": [2]}', encoding="utf-8")
    assert materializer._bridge_fixed_json(materializer._PACKET_SUBPATH_MASTER_PATH, materializer._ns1r_authority_digest(materializer._PACKET_SUBPATH_MASTER_PATH)) is None
    identity.unlink()
    assert materializer._ns1r_authority_digest(materializer._PACKET_SUBPATH_MASTER_PATH) is None
