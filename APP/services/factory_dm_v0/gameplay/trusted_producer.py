"""Trusted exact-byte bridge to the isolated Factory producer snapshot.

The generic portable import helpers intentionally reject caller audit maps.
This module is the only gameplay entry point that loads the pinned producer
source, invokes ``PortableCharacterPackageService.audit`` itself, and then
checks the level-0 authority member against the audited package models.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any


PORTABLE_AUDIT_SOURCE_SHA256 = "ced3647f2307b12d5e3901c57418c5ee16b1786bb50a430702887736f91e2bcb"
LEVEL0_EXPORTER_SOURCE_SHA256 = "fbda9748973bb858cdccd6c61836d46891c2b0df874c9600744153a461147827"
LEVEL0_AUTHORITY_MEMBER = "Mortal_Level0_Authority.json"
LEVEL0_SCHEMA = "TianxiaFoundry.MortalLevel0Export.v1"
PORTABLE_SCHEMA = "TianxiaFoundry.PortableCharacterPackage.v1"
LEVEL0_SOURCE_ID = "PHB"
LEVEL0_SOURCE_SHA256 = "f2bb2eeba55a4b8b8630e02fbcb35d21ac80d2efb7ad4a9e91642522f82d7fe7"
LEVEL0_SOURCE_LOCATOR = "Cultivator's Handbook v0.7 lines 324-345"
AUTHORITY_PACK_PATH = "catalog/typed_authority/C1A_Canonical_Typed_Authority_Pack_v1.json"
AUTHORITY_PACK_SHA256 = "f79afb58705f124bbc473355f34439f859cdd1ffb18d86bbb9360d4e1da1b9c9"

# Versioned binding for the current Factory creator checkout.  The producer
# manifest is regenerated only when a creator dependency changes; the fresh
# audit below rejects any unbound or drifted source before admission.
PRODUCER_PROFILE_ID = "factory-current-creator-level0"
PRODUCER_PROFILE_VERSION = 1

# The immediately prior published creator binding remains a strict one-file
# compatibility seam when the current linear identity contract is repaired.
RELEASED_CURRENT_PRODUCER_SOURCE_MANIFEST_SHA256 = "ea5254b4d7a63f77dc8c35d1bd2fb0dd5f220c0c0b7a26660f9a7390dcce886c"
RELEASED_CURRENT_LINEAR_PROMPT_SOURCE_SHA256 = "910c02eb7b4ad85c768700a39972e9fee119af29b9f37fa2afcadc74a8b1cf9d"

# Immutable source binding retained by gameplay profile v9 saves.  The
# current audit still rechecks every package byte and authority record.  The
# compatibility seams below accept only the recorded full manifest and the
# exact source-only substitutions named for that lineage.
LEGACY_PRODUCER_SOURCE_MANIFEST_SHA256 = "b558558fe2fd0bd07ba34c5757072c1df1046541f1f59e5f9ee72e385b83d716"
LEGACY_PORTABLE_AUDIT_SOURCE_SHA256 = "288acbaa15fd74f4577ef8bc3cfcb39efa33527f7562f39f75ff17b54a2f928e"
PREVIOUS_PRODUCER_SOURCE_MANIFEST_SHA256 = "952e19314db7baf340283bbca25fe4de4fafab44b8e8f49dfd5f6a98a9d2965d"
PREVIOUS_LINEAR_PROMPT_SOURCE_SHA256 = "748a936750a9b11f73e8cce7067a4b62a64d519e7ee8f76d92be05ccb5a397b8"
PREVIOUS_CREATOR_PRODUCER_SOURCE_MANIFEST_SHA256 = "c64b1694ef1530739725d6c0839ac45d2ee51ee3d33deb18e66ce5b7579d2d15"
PREVIOUS_CREATOR_LINEAR_PROMPT_SOURCE_SHA256 = "0448fa77201199c85a81b68366eaf56664cc54a36ba239b1ce99a8ccbf032477"
# The portable-audit hash the previous and previous-creator manifests were sealed with.
PREVIOUS_PORTABLE_AUDIT_SOURCE_SHA256 = "e572cb39a5a5975a1c54365ed6e3607fee2833dedd3a04403d33f6bd5baa8865"

# This manifest is filled from the isolated creator snapshot after every
# producer change.  It is intentionally app-relative and includes every
# executable module observed by the fresh audit worker, plus the authority
# pack bytes whose records are copied into the level-0 authority member.
PRODUCER_SOURCE_MANIFEST: dict[str, str] = {
    'app/__init__.py': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'app/authorities.py': 'cfef447ef9b4f87918c142de2adadef1e8ff8b8508fcae87417ca20db03a9b4d',
    'app/core.py': '51b0cc232c2a8863fa756fa2c3391364a099ee79e21da4c993b34d1c3897ff7d',
    'app/runtime.py': '040b0a9f34111f9e9592fa40cf0a6ef53cfa2a715e65a0850f79983a08809948',
    'canonical_catalog/__init__.py': '675de8c0981c92a85bdc4f8c7041195514e90f200464be7ae47f9ef575a561c9',
    'canonical_catalog/service.py': '79fb04c978f25ab59b5d669baf6f331b5c5944bf1e15138dea345d8db714e401',
    'catalog/__init__.py': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'catalog/coverage.py': '3b0deb01f8139547d2ce58bbb0b5617966e71748da19f7802350c96a94951b63',
    'catalog/service.py': '596ca3824e3a5bf8640f69ca5e4d35c90bc67b0c3c368ece93692bf94b196f45',
    'catalog_choice_authority.py': 'e24a605f3c5576936600a82a1ccb585b2b0067dffe1b25a0728e964cc389c588',
    'character_builder/__init__.py': '17d0b97dcd47ca4c4911e32dfa0858d957bf64bcf7fa6f7bff1c658e288d8a4a',
    'character_builder/insight_authority.py': '739112a7211ef11e7d67b25229a8e488dd21906a2126f52bd164ce4d107d1a3a',
    'character_builder/origin_insight_route_binding.py': 'a068d13106404af4255e22d261be833c6bb4747e3ff55af97c3d45b25d5f5e0c',
    'character_builder/service.py': 'c769c1f215a14fb656c138c516eca745fda2ab7e05a9c20422ab1d681073ae9d',
    'character_creation/__init__.py': '5dd17d2ce736685183f3f1fc4bd86314da496f968ebb43aa3d86bb333c3bc1f0',
    'character_creation/choice_snapshot.py': '7806943895063a4f3a9651abd3aa52b3af3cdc9c5397049efadc547c8432e625',
    'character_creation/compiler_selection_authority.py': '1c3870ba71e0b7609c7cc55c0d2dfdb17fd06a48d9e145fcb6f4e399786db0ca',
    'character_creation/constructed_arts/__init__.py': 'f6b34f377fa13a6d8a53645fa8b165e322cb7d784ff89f787da1a5611ee62e91',
    'character_creation/constructed_arts/explicit_forging.py': '1d83b1948c47670f698d5bbc01ce4caec55da5d595ac923c969bcf03f544ca39',
    'character_creation/creative_controller/__init__.py': '89cb5fcb128dcf532681bb67a0ac830ae17bea0fcfccb2aa2cd8d66b57fbb0f4',
    'character_creation/creative_controller/choice_semantics.py': '51378478717f4122daf06cbbffa5d48142834f9f7bcd29d4b207be78c7e943dd',
    'character_creation/creative_controller/clustering.py': '16b54871f92ad01460f6f96ab2448403d2c9c1d08cab8d7e8cc33fd39b250b72',
    'character_creation/creative_controller/content_snapshots.py': 'b1b3be7ec8b2be983bae003ebf83263fce1bc8e6877e8edfb41c143bbe051267',
    'character_creation/creative_controller/contracts.py': '070ed0c97ef271b53310118200e9ebb0c58f1e119eda54c98bc35e06d5cd5848',
    'character_creation/creative_controller/creative_menu.py': '3aa1042908d740c4add86e97e1b979b47618e90d48b06f6cd1047fba88989ba2',
    'character_creation/creative_controller/factory_validator.py': '4d130889289bfcfb52d4fba0ed9130a3a6ede483b5384cd5499af6a1f31c8057',
    'character_creation/creative_controller/legal_plan_compiler.py': 'fd4dfb555dcd4a732266e6fb16dd11cf1d900c4f1491ba0376654466fc1579cc',
    'character_creation/creative_controller/linear_assembly.py': 'f904e7934346a4909ac3f6739481a4d14f2ec9237dd42636496ef68a6925f18c',
    'character_creation/creative_controller/linear_menus.py': 'e379a8ce166ce822803a4cfe2e8962a739639f1c71fc4aa3d766aefbe22b5290',
    'character_creation/creative_controller/linear_persistence.py': 'cefb135cab180b4e654369eedf593805c6e5d4e584df1ac5b4b19657b3c88d37',
    'character_creation/creative_controller/linear_prompt.py': 'ce4102c632236dd14d049443b31730c379f9d7c998eba0fae06e79d2be72fef9',
    'character_creation/creative_controller/linear_walk.py': 'b2353f131d32a8da06146d33568cbdda1f02b3bbd0ec4a426e1d2e2df4b27373',
    'character_creation/creative_controller/manifest.py': 'a2f44f898f8f45f27bfaef0091a371cd36ca79dc032c082f5bf5f4ffee87b0d8',
    'character_creation/creative_controller/ranking.py': 'c475f96a722f689a7c33d832054aa774ef8ffc6ec830bae2ac8eca30e2d825d0',
    'character_creation/creative_controller/replay.py': '18d01151dd583f6bd8cb1c1af5fe05c980181aab303b9bcc4ebb6b4feda8bdb7',
    'character_creation/creative_controller/route_persistence.py': 'a18fc58aa71d3b8795d18eb12b28c08dc9f97192608b607976f750a7c9ef2df2',
    'character_creation/creative_controller/shadow.py': '8c8c64b83d6533f065aa984b8146ea7b220aa75a1f177c70d854164c4bf5e258',
    'character_creation/delegated_choice_authority.py': '9cbd271d981913cc21f8bce3bb7e7593b272ac9fc74d2d4acd4c50e0f166485a',
    'character_creation/foundation_corpus_release.py': '49e9a50be924d55fbb0e712826d863f0220e246f9ce3709003b280729a169728',
    'character_creation/method_corpus_release.py': '94a2da32d35d993c09a1ad21398fc053c25d0fdef6429b35fedac1a8d8aae082',
    'character_creation/mortal_level0.py': '8da1deb7cb2e7119adbbda2299f3819a266465d5bcfda931515e68b7e0251d6e',
    'character_creation/path_attainment.py': '0ba941b41262c40ff6392aa3c6f9b504f8b9a644b48af49317ed708ec8401606',
    'character_creation/response_materialization.py': 'b6c5cbf18a1cf315af94a604777aa73d23080ec08ce54c307d23da77065ec2d6',
    'content_packs/__init__.py': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'content_packs/identity.py': '956806ca5d3676115bf1306e7bd18b150f49eb4cc5cbbf97e0b5118b52df5177',
    'content_packs/membership.py': 'f3f03e39036915d0aa7fead94db53d017ad5854019b21ef0423d6f6c07d3bf6e',
    'content_packs/service.py': '60736b364602378d515bf25a1a430715370689e8b0c7b2bb6f12ac2ed59fbd5e',
    'contracts/__init__.py': 'ed97a7fe6a8bc6104cdb1f5ee7d01b25081402a5d08dc9f4d4c69fdbf0ec34a1',
    'contracts/canonical.py': '849231e47cd5dccac27569a999a1004fadfc55c42b690e0b5dde67beba249444',
    'contracts/registry.py': '9bcb49f0484641df519fefb55c75b8e4063afc8415af04c8ccf85ac0fa119842',
    'creation_training_authority.py': '4c6579a20b1db8779f2a426f421bf7ca9aad4ebb285afb4842494d9f87016d07',
    'gm2_contract/__init__.py': 'ca467e56c2ee13a22e62e10cae4ed2152b9552a47c27feca4e926b16a565fc74',
    'gm2_contract/adapter.py': '39f432efe039c518236b2cea27979b577acc0aa95c78abd3566d32b4b6bab6d9',
    'non_sphere_authority/__init__.py': '22c99bb905370bff81abf61243d6c16c2d6fd1fff6afff581786ca65d4d25ed5',
    'non_sphere_authority/semantic_validator.py': 'c485c8193f9fc2094471670b49434df378fad8e2f011ebfa8f420011f82c7f4e',
    'non_sphere_authority/service.py': '097e49d98aaf364e75881e09448e75e5da074e2e964bba1a78ebdf6f27da8d3d',
    'path_method_authority.py': 'f01fa7f931370b63f7c9bc7c79b17335daaa75bd9979a44002b37414745be02f',
    'portable_character/__init__.py': '8c4446e5c8aa8e5faf9eb08ce9c778ba8b977cafc51c1032f7dca04d0e9057f3',
    'portable_character/level0.py': 'fbda9748973bb858cdccd6c61836d46891c2b0df874c9600744153a461147827',
    'portable_character/service.py': 'ced3647f2307b12d5e3901c57418c5ee16b1786bb50a430702887736f91e2bcb',
    'product_bootstrap/__init__.py': 'f5b2ddc0cad083ee765cd5b6e8e760dbe8cabedd40dbe18fa0dc2931bb2d0d85',
    'product_bootstrap/service.py': 'bd60d8b63225bb5e7a4ff19ced742564f8eb72ba814f2516e025f115694717b1',
    'project_store/__init__.py': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'project_store/service.py': '32a3ee705df8bd7512251bf5db31f1e777222d9f91635902ff822a3254e5ddc2',
    'security/__init__.py': '4aed847cb816ceb3b783d9a820376e6b01363115af01100da510d531a789dfed',
    'security/approval_challenges.py': 'f02027cfd3139b7cdc9f9d8a890dc35a284765a3ad134ae2d81af9130d76b4c7',
    'security/clock_authority.py': '165092b72e6f79eb810b159ed1582dd7c1c982b935b11bb0710ac0c4196812e8',
    'security/integrity.py': '23e18fd65032fd66a47d6b4ca63fc4692d185388f0eef64f2fe5628fad8ba746',
    'security/local_identity.py': '797ad936993e7985f8a328d8e3fc7ce3be6d3f7034f5c857900506657eddf28a',
    'sphere_component_authority.py': 'ff6779b09f36fdbaef02e30c26b8c4977103e7bb9cb23cc5e91e80d9ad90fb47',
    'stage1/__init__.py': '266f3c58398759bfa5023c9a9552893e5a6c614389b845aeafbbdf7b9d32775e',
    'stage1/service.py': 'd4b02d3956851e42039f7820ad2e02beccfb055ae3d86f3194cfefab1a02dc3a',
    'stage2/__init__.py': 'ec6d69e0493d79a124f6ef07f774ffcdfd51c725d6aca4fbf2fbd999205830ee',
    'stage2/authority_contract.py': 'f54060f26deebed7a55ab8552181e7a90a7fc246284cd03e40e212d1cf898bdc',
    'stage2/insight_authority.py': 'cd5333a34382f0e93cc0fe6518feb06f04f2a5ee21e2684658d42b49d5e6afca',
    'vendor_adapter/__init__.py': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'vendor_adapter/service.py': 'cf72b55d764f87c4c2bd7c4b112656e8235c9e709269842efed4a9261664db36',
}


class TrustedProducerError(ValueError):
    def __init__(self, code: str, **details: Any) -> None:
        self.code = code
        self.details = details
        message = code if not details else f"{code}: {json.dumps(details, sort_keys=True, default=str)}"
        super().__init__(message)


def _require(condition: bool, code: str, **details: Any) -> None:
    if not condition:
        raise TrustedProducerError(code, **details)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _source_root(producer_root: str | Path) -> tuple[Path, Path]:
    root = Path(producer_root).resolve()
    app_root = root / "APP"
    if not app_root.is_dir() and root.name == "APP":
        app_root = root
    _require(app_root.is_dir(), "PRODUCER_SOURCE_ROOT_MISSING", path=str(root))
    return root, app_root


def _manifest_digest(source_manifest: dict[str, str]) -> str:
    return _sha256_bytes(json.dumps(source_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def source_manifest_is_compatible(
    current_manifest: dict[str, str],
    current_digest: str,
    persisted_manifest: dict[str, str],
    persisted_digest: str,
) -> bool:
    """Accept current bytes or one exact pinned v9 compatibility transition."""

    if current_manifest == persisted_manifest and current_digest == persisted_digest:
        return True

    if persisted_digest == RELEASED_CURRENT_PRODUCER_SOURCE_MANIFEST_SHA256:
        if (
            _manifest_digest(dict(persisted_manifest)) != RELEASED_CURRENT_PRODUCER_SOURCE_MANIFEST_SHA256
            or persisted_manifest.get("character_creation/creative_controller/linear_prompt.py")
            != RELEASED_CURRENT_LINEAR_PROMPT_SOURCE_SHA256
        ):
            return False
        expected_current = dict(persisted_manifest)
        expected_current["character_creation/creative_controller/linear_prompt.py"] = PRODUCER_SOURCE_MANIFEST[
            "character_creation/creative_controller/linear_prompt.py"
        ]
        return current_manifest == expected_current and current_digest == _manifest_digest(current_manifest)

    if persisted_digest == PREVIOUS_CREATOR_PRODUCER_SOURCE_MANIFEST_SHA256:
        if (
            _manifest_digest(dict(persisted_manifest)) != PREVIOUS_CREATOR_PRODUCER_SOURCE_MANIFEST_SHA256
            or persisted_manifest.get("character_creation/creative_controller/linear_prompt.py")
            != PREVIOUS_CREATOR_LINEAR_PROMPT_SOURCE_SHA256
            or persisted_manifest.get("portable_character/service.py") != PREVIOUS_PORTABLE_AUDIT_SOURCE_SHA256
        ):
            return False
        expected_current = dict(persisted_manifest)
        expected_current["character_creation/creative_controller/linear_prompt.py"] = PRODUCER_SOURCE_MANIFEST[
            "character_creation/creative_controller/linear_prompt.py"
        ]
        return current_manifest == expected_current and current_digest == _manifest_digest(current_manifest)

    if persisted_digest == PREVIOUS_PRODUCER_SOURCE_MANIFEST_SHA256:
        if (
            _manifest_digest(dict(persisted_manifest)) != PREVIOUS_PRODUCER_SOURCE_MANIFEST_SHA256
            or persisted_manifest.get("character_creation/creative_controller/linear_prompt.py")
            != PREVIOUS_LINEAR_PROMPT_SOURCE_SHA256
            or persisted_manifest.get("portable_character/service.py") != PREVIOUS_PORTABLE_AUDIT_SOURCE_SHA256
        ):
            return False
        expected_current = dict(persisted_manifest)
        expected_current["character_creation/creative_controller/linear_prompt.py"] = PRODUCER_SOURCE_MANIFEST[
            "character_creation/creative_controller/linear_prompt.py"
        ]
        return current_manifest == expected_current and current_digest == _manifest_digest(current_manifest)

    if persisted_digest != LEGACY_PRODUCER_SOURCE_MANIFEST_SHA256:
        return False
    if (
        _manifest_digest(dict(persisted_manifest)) != LEGACY_PRODUCER_SOURCE_MANIFEST_SHA256
        or persisted_manifest.get("character_creation/creative_controller/linear_prompt.py")
        != PREVIOUS_LINEAR_PROMPT_SOURCE_SHA256
        or persisted_manifest.get("portable_character/service.py") != LEGACY_PORTABLE_AUDIT_SOURCE_SHA256
    ):
        return False
    expected_current = dict(persisted_manifest)
    expected_current["character_creation/creative_controller/linear_prompt.py"] = PRODUCER_SOURCE_MANIFEST[
        "character_creation/creative_controller/linear_prompt.py"
    ]
    expected_current["portable_character/service.py"] = PORTABLE_AUDIT_SOURCE_SHA256
    return current_manifest == expected_current and current_digest == _manifest_digest(current_manifest)


def _verify_source_manifest(app_root: Path) -> tuple[dict[str, str], str, str]:
    observed: dict[str, str] = {}
    for relative, expected in sorted(PRODUCER_SOURCE_MANIFEST.items()):
        path = app_root / relative
        _require(path.is_file() and not path.is_symlink(), "PRODUCER_SOURCE_MANIFEST_MISSING", path=relative)
        actual = _sha256_bytes(path.read_bytes())
        _require(actual == expected, "PRODUCER_SOURCE_MANIFEST_MISMATCH", path=relative, expected=expected, actual=actual)
        observed[relative] = actual
    pack = app_root / AUTHORITY_PACK_PATH
    _require(pack.is_file() and not pack.is_symlink(), "LEVEL0_AUTHORITY_PACK_MISSING", path=AUTHORITY_PACK_PATH)
    pack_hash = _sha256_bytes(pack.read_bytes())
    _require(
        pack_hash == AUTHORITY_PACK_SHA256,
        "LEVEL0_AUTHORITY_PACK_SOURCE_MISMATCH",
        expected=AUTHORITY_PACK_SHA256,
        actual=pack_hash,
    )
    return observed, _manifest_digest(observed), pack_hash


def _fresh_audit(path: Path, app_root: Path) -> dict[str, Any]:
    """Run the producer audit in a clean interpreter namespace."""

    worker = (
        "import json, sys, tempfile, zipfile\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from portable_character.service import PortableCharacterPackageService\n"
        "from portable_character.level0 import build_mortal_level0_package, validate_mortal_level0_starter\n"
        "package = Path(sys.argv[1])\n"
        "report = PortableCharacterPackageService.audit(package)\n"
        "semantic = {'valid': False}\n"
        "try:\n"
        "    with zipfile.ZipFile(package) as zf:\n"
        "        authority = json.loads(zf.read('Mortal_Level0_Authority.json'))\n"
        "    identity = authority['identity']\n"
        "    raw_base = authority['base_abilities']\n"
        "    ordered_base = {name: raw_base[name] for name in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')}\n"
        "    background = authority['background_record']['canonical_record_id']\n"
        "    origin = authority['origin_record']['canonical_record_id']\n"
        "    validate_mortal_level0_starter(name=identity['display_name'], base_abilities=ordered_base, background_ability=authority['background_ability'], background_id=background, origin_insight_id=origin)\n"
        "    with tempfile.TemporaryDirectory(prefix='level0-semantic-') as temp:\n"
        "        derived_path = Path(temp) / 'derived.zip'\n"
        "        build_mortal_level0_package(derived_path, character_id=authority['character_id'], display_name=identity['display_name'], base_abilities=ordered_base, background_ability=authority['background_ability'])\n"
        "        with zipfile.ZipFile(derived_path) as zf:\n"
        "            derived_authority = json.loads(zf.read('Mortal_Level0_Authority.json'))\n"
        "    semantic = {'valid': True, 'derived_authority': derived_authority}\n"
        "except Exception as exc:\n"
        "    semantic = {'valid': False, 'error_code': getattr(exc, 'code', None) or exc.__class__.__name__, 'error': str(exc)[:500]}\n"
        "report['level0_semantics'] = semantic\n"
        "print(json.dumps(report, sort_keys=True, separators=(',', ':'), default=str))\n"
    )
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", worker, str(path), str(app_root)],
        cwd=str(app_root), env=env, capture_output=True, text=True, check=False,
    )
    _require(result.returncode == 0, "PRODUCER_AUDIT_WORKER_FAILED", stderr=result.stderr[-2000:])
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise TrustedProducerError("PRODUCER_AUDIT_WORKER_OUTPUT_INVALID") from exc
    _require(isinstance(report, dict), "PRODUCER_AUDIT_WORKER_OUTPUT_INVALID")
    return report


def _json_member(zf: zipfile.ZipFile, name: str) -> dict[str, Any]:
    try:
        value = json.loads(zf.read(name))
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TrustedProducerError("LEVEL0_PACKAGE_MEMBER_INVALID", member=name) from exc
    _require(isinstance(value, dict), "LEVEL0_PACKAGE_MEMBER_INVALID", member=name)
    return value


def _assert_semantics(
    *,
    report: dict[str, Any],
    authority: dict[str, Any],
    manifest: dict[str, Any],
    model: dict[str, Any],
    owner_sheet: dict[str, Any],
    producer_root: Path,
) -> None:
    semantic = report.get("level0_semantics") if isinstance(report, dict) else None
    _require(isinstance(semantic, dict) and semantic.get("valid") is True,
             "LEVEL0_CREATOR_SEMANTICS_INVALID",
             error_code=(semantic or {}).get("error_code"),
             error=(semantic or {}).get("error"))
    derived_authority = semantic.get("derived_authority")
    _require(isinstance(derived_authority, dict), "LEVEL0_CREATOR_DERIVED_AUTHORITY_MISSING")
    _require(
        set(authority) == set(derived_authority),
        "LEVEL0_AUTHORITY_FIELDS_UNSUPPORTED",
        missing=sorted(set(derived_authority) - set(authority)),
        extra=sorted(set(authority) - set(derived_authority)),
    )
    _require(authority == derived_authority, "LEVEL0_DERIVED_AUTHORITY_MISMATCH")
    _require(authority.get("schema") == LEVEL0_SCHEMA, "LEVEL0_AUTHORITY_SCHEMA_UNSUPPORTED")
    _require(manifest.get("schema_version") == PORTABLE_SCHEMA, "PORTABLE_PACKAGE_SCHEMA_UNSUPPORTED")
    _require(manifest.get("build_profile") == "MORTAL_LEVEL0_SOURCE_VALIDATED", "LEVEL0_BUILD_PROFILE_MISSING")
    _require(
        manifest.get("level0_authority") == {
            "path": LEVEL0_AUTHORITY_MEMBER,
            "schema": LEVEL0_SCHEMA,
            "authoritative": True,
        },
        "LEVEL0_AUTHORITY_BINDING_INVALID",
    )
    _require(
        manifest.get("source_producer") == {
            "id": "TianxiaFoundry.MortalLevel0PackageService",
            "route": "completed_level0_mortal",
        },
        "LEVEL0_PRODUCER_BINDING_INVALID",
    )
    _require(authority.get("exporter") == {"id": "TianxiaFoundry.MortalLevel0PackageService", "version": 1}, "LEVEL0_EXPORTER_BINDING_INVALID")
    ident = authority.get("identity")
    stage = authority.get("stage")
    _require(isinstance(ident, dict) and ident.get("cultivation_level") == 0, "LEVEL0_IDENTITY_INVALID")
    _require(stage == {"level": 0, "route": "sect_trial_pending", "state": "completed_level0"}, "LEVEL0_STAGE_INVALID")
    _require(authority.get("binding") == {"faction_id": "party", "location_id": "mortal-start"}, "LEVEL0_BINDING_INVALID")
    abilities = authority.get("abilities")
    _require(isinstance(abilities, dict) and set(abilities) == {"STR", "DEX", "CON", "INT", "WIS", "CHA"}, "LEVEL0_ABILITIES_INVALID")
    _require(all(type(value) is int and 1 <= value <= 30 for value in abilities.values()), "LEVEL0_ABILITIES_INVALID")
    hp = authority.get("hp")
    _require(isinstance(hp, dict) and hp.get("formula") == "6 + CON modifier", "LEVEL0_HP_FORMULA_INVALID")
    _require(hp.get("current") == hp.get("maximum") == max(1, 6 + ((abilities["CON"] - 10) // 2)), "LEVEL0_HP_INVALID")
    die = authority.get("hit_dice")
    _require(die == {"sides": 6, "maximum": 1, "remaining": 1}, "LEVEL0_HIT_DICE_INVALID")
    _require(authority.get("speed") == {"walking_ft": 30}, "LEVEL0_SPEED_INVALID")
    paths = authority.get("paths")
    _require(isinstance(paths, dict), "LEVEL0_PATHS_INVALID")
    _require(paths.get("selected") == [] and paths.get("pools") == [] and paths.get("cultivation_permissions") == [], "LEVEL0_PATHS_ACTIVE")
    _require(isinstance(paths.get("attainment"), dict) and set(paths["attainment"]) == {
        "tianxia.path.body_refining", "tianxia.path.qi_cultivation", "tianxia.path.spirit_awakening",
    } and all(value == 0 for value in paths["attainment"].values()), "LEVEL0_PATH_ATTAINMENT_INVALID")
    background = authority.get("background_record")
    origin = authority.get("origin_record")
    _require(isinstance(background, dict) and background.get("canonical_record_id") == "tianxia.background.abandoned_orphan", "LEVEL0_BACKGROUND_INVALID")
    _require(isinstance(origin, dict) and origin.get("canonical_record_id") == "tianxia.origin_insight.street_hardened", "LEVEL0_ORIGIN_INVALID")
    _require(authority.get("source") == {
        "source_id": LEVEL0_SOURCE_ID,
        "source_hash": LEVEL0_SOURCE_SHA256,
        "locator": LEVEL0_SOURCE_LOCATOR,
    }, "LEVEL0_SOURCE_INVALID")
    _require(authority.get("authority_pack", {}).get("path") == AUTHORITY_PACK_PATH, "LEVEL0_AUTHORITY_PACK_INVALID")
    pack_path = producer_root / "APP" / authority["authority_pack"]["path"]
    if not pack_path.is_file() and producer_root.name == "APP":
        pack_path = producer_root / authority["authority_pack"]["path"]
    _require(pack_path.is_file(), "LEVEL0_AUTHORITY_PACK_MISSING", path=str(pack_path))
    pack_bytes = pack_path.read_bytes()
    _require(_sha256_bytes(pack_bytes) == authority["authority_pack"]["sha256"], "LEVEL0_AUTHORITY_PACK_HASH_MISMATCH")
    pack = json.loads(pack_bytes)
    _require(pack.get("records", {}).get(background["canonical_record_id"]) == background, "LEVEL0_BACKGROUND_RECORD_NOT_SOURCE_BACKED")
    _require(pack.get("records", {}).get(origin["canonical_record_id"]) == origin, "LEVEL0_ORIGIN_RECORD_NOT_SOURCE_BACKED")
    for field in ("identity", "stage", "abilities", "hp", "hit_dice", "speed", "paths", "background_origin"):
        if field in model and field in authority:
            expected = authority[field]
            if field == "background_origin":
                expected = {"background_id": background["canonical_record_id"], "origin_insight_ids": [origin["canonical_record_id"]], "exceptions": []}
            _require(model[field] == expected, "LEVEL0_MODEL_AUTHORITY_MISMATCH", field=field)
    _require(owner_sheet.get("identity") == ident and owner_sheet.get("stage") == stage, "LEVEL0_OWNER_SHEET_MISMATCH")


def audit_exact_package(package_path: str | Path, *, producer_root: str | Path) -> dict[str, Any]:
    """Run the real producer audit against one stable package byte sequence."""

    root, app_root = _source_root(producer_root)
    source_manifest, source_manifest_sha256, authority_pack_sha256 = _verify_source_manifest(app_root)
    path = Path(package_path).resolve()
    _require(path.is_file() and not path.is_symlink(), "PORTABLE_EXPORT_PATH_INVALID", path=str(path))
    before = path.stat()
    package_bytes = path.read_bytes()
    after = path.stat()
    _require((before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns), "PORTABLE_EXPORT_CHANGED_DURING_READ")
    package_sha256 = _sha256_bytes(package_bytes)
    report = _fresh_audit(path, app_root)
    _require(report.get("valid") is True, "PORTABLE_EXPORT_AUDIT_FAILED")
    _require(report.get("sha256") == package_sha256, "PORTABLE_EXPORT_AUDIT_HASH_MISMATCH")
    _require(report.get("checksum_manifest", {}).get("coverage_status") == "EXACT", "PORTABLE_EXPORT_CHECKSUM_COVERAGE_INVALID")
    with zipfile.ZipFile(io.BytesIO(package_bytes)) as zf:
        authority = _json_member(zf, LEVEL0_AUTHORITY_MEMBER)
        manifest = _json_member(zf, "PACKAGE_MANIFEST.json")
        model = _json_member(zf, "Tianxia_GM_Character_Model_v2.json")
        owner_sheet = _json_member(zf, "Tianxia_Owner_Character_Sheet_v1.json")
    _assert_semantics(
        report=report,
        authority=authority,
        manifest=manifest,
        model=model,
        owner_sheet=owner_sheet,
        producer_root=root,
    )
    final = path.stat()
    _require((final.st_ino, final.st_size, final.st_mtime_ns) == (before.st_ino, before.st_size, before.st_mtime_ns), "PORTABLE_EXPORT_CHANGED_AFTER_AUDIT")
    return {
        "package_bytes": package_bytes,
        "package_sha256": package_sha256,
        "audit": report,
        "manifest": manifest,
        "authority": authority,
        "producer_root": str(root),
        "source_manifest": source_manifest,
        "source_manifest_sha256": source_manifest_sha256,
        "producer_profile": {"id": PRODUCER_PROFILE_ID, "version": PRODUCER_PROFILE_VERSION},
        "authority_pack_sha256": authority_pack_sha256,
    }


def audit_exact_package_bytes(package_bytes: bytes, *, producer_root: str | Path) -> dict[str, Any]:
    """Re-audit persisted package bytes through the isolated producer worker."""

    _require(isinstance(package_bytes, bytes) and package_bytes, "PORTABLE_EXPORT_BYTES_REQUIRED")
    _source_root(producer_root)
    handle = tempfile.NamedTemporaryFile(
        dir=str(Path(__file__).resolve().parent),
        prefix=".gameplay-portable-audit-", suffix=".zip", delete=False,
    )
    path = Path(handle.name)
    try:
        handle.write(package_bytes)
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        result = audit_exact_package(path, producer_root=producer_root)
        _require(result["package_sha256"] == _sha256_bytes(package_bytes), "PORTABLE_EXPORT_BYTES_HASH_MISMATCH")
        return result
    finally:
        try:
            handle.close()
        finally:
            path.unlink(missing_ok=True)
