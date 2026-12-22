"""Forge Secondary Sphere Effects: Base Form fit, Grow greying, grouping, and the GM override (FORGEFIT1).

Fit is judged by the compiler (combat.forged.secondary_fit / fit_table); the Grow page only reads the table built
at load. The Node part runs the real grow.js functions offline with stubbed DOM helpers, as the Grow tests do."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from combat.factory_compiler import TYPED_AUTHORITY
from combat.forged import fit_table, rules, secondary_fit, mechanic_for
from combat.table_advance import base_abilities
from character_creation.constructed_arts.forged_technique import construct_forged_technique
from character_creation.constructed_arts.forging_authority import load_forging_authority
from tests.test_grow1_abilities import PID, ROOT, growth_service, installed_sheet
from tests.test_grow1_respec_review import seal

MECHANICS = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
PRIMARY = "FIRE_TAL_FLAME_LASH"          # single-target attack on Fire
AREA = "TAL_AIR_CYCLONE_PRISON"          # save + zone over enemies_in_area (Air)
TARGET_MOVE = "ASH_TAL_ASHEN_BURIAL"   # target condition with an effect the compiler carries
SELF_MOVE = "TAL_AIR_ARROW_TURNING_BREATH"  # ally modifier extracted but dropped by Ward/Movement
GROW_JS = ROOT / "static/tabletop/grow.js"


def _talent_ids(count):
    ids = [key for key, row in MECHANICS.items() if row.get("kind") == "talent" and row.get("effects")]
    return ids[:count]




















NODE_SCRIPT = r"""
const fs = require('node:fs');
const assert = require('node:assert/strict');
(async () => {
  const fixture = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
  let source = fs.readFileSync(process.argv[2], 'utf8');
  source += '\n;globalThis.__grow = { setDeps: (v) => { deps = v; }, setData: (v) => { data = v; }, setForge: (v) => { forge = v; },' +
    ' secondaryGrey, augmentGrey, forgeFit, forgeCapacity, secondaryGroups, forgeBlock, refreshForgeInPlace, onChange };';
  global.fetch = () => { throw new Error('the chip path must not fetch'); };
  await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
  const G = globalThis.__grow;
  let gmOn = false;
  const h = (tag, props, ...kids) => ({ tag, props: props || {}, children: kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false) });
  const domInputs = [];
  let choiceChildren = [];
  const choiceContainer = { dataset: {}, replaceChildren: (...nodes) => { choiceChildren = nodes; } };
  const statusNode = { textContent: '' };
  const root = { querySelectorAll: (s) => s === "input[data-forge-pick]" ? domInputs : [], querySelector: () => null };
  const forgeDom = (id) => id === 'grow-forge' ? root : id === 'grow-forge-choices' ? choiceContainer : id === 'grow-forge-status' ? statusNode : null;
  const text = (node) => node == null ? '' : typeof node !== 'object' ? String(node) : (node.children || []).map(text).join('');
  const walk = (node, out) => { if (node && typeof node === 'object') { out.push(node); (node.children || []).forEach((c) => walk(c, out)); } return out; };
  G.setDeps({ h, $: (id) => (id === 'grow-gm' ? { checked: gmOn } : forgeDom(id)), fetchJson: async () => { throw new Error('no fetch'); },
    toast() {}, reloadSheet() {}, projectId: 'p' });
  const forgeState = (over) => Object.assign({ name: '', base_form: 'strike', primary_talent_id: fixture.primary, secondary_talent_ids: [],
    augment_ids: [], drawback_ids: [], choices: {} }, over || {});
  G.setData({ forge: fixture.forge });
  const sphereOf = (id) => fixture.forge.sources.find((row) => row.id === id).sphere_id;
  const secondaries = fixture.candidates.filter((id) => sphereOf(id) !== sphereOf(fixture.primary));
  const bySphere = (sphere) => secondaries.filter((id) => sphereOf(id) === sphere);
  const spheres = [...new Set(secondaries.map(sphereOf))];
  const pickedFirst = bySphere(spheres[0])[0];
  const out = {};

  // Sphere limit (max_spheres 2): after one Sphere is picked, a third Sphere is greyed; the picked Sphere stays enabled.
  G.setForge(forgeState({ secondary_talent_ids: [pickedFirst] }));
  const thirdSphere = secondaries.find((id) => sphereOf(id) !== sphereOf(pickedFirst));
  out.sphereLimitGrey = G.secondaryGrey(fixture.forge, fixture.forge.sources.find((row) => row.id === thirdSphere));
  out.swapGrey = G.secondaryGrey(fixture.forge, fixture.forge.sources.find((row) => row.id === bySphere(sphereOf(pickedFirst))[1] || pickedFirst));

  // Complexity limit: a Realm maximum of 2 with Strike (1) allows exactly one secondary.
  const tight = Object.assign({}, fixture.forge, { max_complexity: 2, max_spheres: 4 });
  G.setData({ forge: tight });
  G.setForge(forgeState({ secondary_talent_ids: [pickedFirst] }));
  const otherSphere = secondaries.find((id) => sphereOf(id) !== sphereOf(pickedFirst));
  out.complexityGrey = G.secondaryGrey(tight, tight.sources.find((row) => row.id === otherSphere));
  G.setForge(forgeState());
  out.firstSecondaryGrey = G.secondaryGrey(tight, tight.sources.find((row) => row.id === secondaries[0]));
  out.timing60 = (() => { const t0 = Date.now(); for (let i = 0; i < 60; i++) G.secondaryGrey(tight, tight.sources[i % tight.sources.length]); return Date.now() - t0; })();

  // GM override lifts greying.
  gmOn = true;
  G.setForge(forgeState({ secondary_talent_ids: [pickedFirst] }));
  out.gmGrey = G.secondaryGrey(tight, tight.sources.find((row) => row.id === secondaries[0]));
  gmOn = false;

  // Grouping: Sphere headers sorted by name; the hidden note counts what doesn't fit this Base Form.
  G.setData({ forge: fixture.forge });
  G.setForge(forgeState({ base_form: fixture.ward_form }));
  const block = G.forgeBlock();
  const nodes = walk(block, []);
  out.sphereHeads = nodes.filter((n) => (n.props.class || '').includes('grow-sphere-head')).map((n) => text(n));
  out.note = nodes.filter((n) => n.props.id === 'grow-forge-hidden').map((n) => text(n))[0] || '';
  out.gmGroup = nodes.some((n) => text(n) === "Doesn't fit this Base Form (GM)");
  gmOn = true;
  const gmNodes = walk(G.forgeBlock(), []);
  out.gmNote = gmNodes.some((n) => n.props.id === 'grow-forge-hidden' && !n.props.hidden);
  out.gmGroupOn = gmNodes.some((n) => text(n) === "Doesn't fit this Base Form (GM)");

  // Exercise the real onChange -> in-place refresh path: selecting/removing a condition Augment
  // adds/removes its choice dropdown without forcing a whole Forge render.
  const choiceForge = Object.assign({}, fixture.forge, { choices: { major_condition: ['restrained', 'blinded'] },
    augments: [{ augment_id: 'major_condition', complexity: 1, legal: true }] });
  G.setData({ forge: choiceForge });
  G.setForge(forgeState());
  const augmentInput = { checked: true, dataset: { forgePick: 'augment', id: 'major_condition' }, parentElement: { title: '' } };
  domInputs.push(augmentInput);
  G.onChange({ target: augmentInput });
  out.choiceAppears = choiceChildren.some((node) => walk(node, []).some((child) => child.props.dataset?.forgeChoice === 'major_condition'));
  augmentInput.checked = false;
  G.onChange({ target: augmentInput });
  out.choiceDisappears = choiceChildren.length === 0;
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error && error.stack || String(error)); process.exit(1); });
"""


def _fixture(tmp_path):
    ids = _talent_ids(2000)
    picked = [PRIMARY, AREA, TARGET_MOVE, SELF_MOVE]
    # Two talents from each of several Spheres (not Fire), so swap and new-Sphere cases both exist.
    by_sphere = {}
    for cid in ids:
        sphere = MECHANICS[cid].get("sphere_id")
        if sphere != MECHANICS[PRIMARY].get("sphere_id") and len(by_sphere.setdefault(sphere, [])) < 2:
            by_sphere[sphere].append(cid)
    spread = [cid for pair in list(by_sphere.values())[:4] for cid in pair]
    candidates = sorted(set(picked + spread))
    assert len({MECHANICS[cid].get("sphere_id") for cid in candidates} - {MECHANICS[PRIMARY].get("sphere_id")}) >= 3
    sources = [{"id": cid, "name": MECHANICS[cid].get("display_name") or cid,
                "sphere": MECHANICS[cid].get("sphere_id"), "sphere_id": MECHANICS[cid].get("sphere_id")} for cid in candidates]
    forms = [{"form_id": fid, "display_name": fid.title(), "complexity": 1, "starting_cp": 0, "use": "fixture"}
             for fid in rules()["forms"]]
    fit = fit_table(candidates, MECHANICS, rules())
    forge = {"available": True, "minimum_cl": 5, "known": 0, "limit": 3, "max_complexity": 5, "max_spheres": 2,
             "sphere_complexity": 1, "forms": forms, "sources": sources, "augments": [], "drawbacks": [], "choices": {},
             "fit": fit}
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps({"forge": forge, "primary": PRIMARY, "candidates": candidates, "ward_form": "ward"}))
    return path, fit, candidates




def test_known_sphere_base_abilities_are_forge_sources_and_other_spheres_are_not():
    disease = "tianxia.sphere.disease"
    poison = "tianxia.sphere.poison"
    disease_ids = base_abilities(disease, MECHANICS)
    poison_ids = base_abilities(poison, MECHANICS)
    assert "DISEASE_BASE_SOW_THE_FEVER_SEED" in disease_ids
    assert "POISON_BASE_DELIVER_THE_DOSE" in poison_ids
    known_spheres = {disease, poison}
    known = {effect_id for sphere_id in known_spheres for effect_id in base_abilities(sphere_id, MECHANICS)}
    assert "DISEASE_BASE_SOW_THE_FEVER_SEED" in known
    assert "POISON_BASE_DELIVER_THE_DOSE" in known
    # Grow sources are derived only from Spheres the character actually knows.
    without_disease = {effect_id for sphere_id in {poison} for effect_id in base_abilities(sphere_id, MECHANICS)}
    assert "DISEASE_BASE_SOW_THE_FEVER_SEED" not in without_disease
    assert "POISON_BASE_DELIVER_THE_DOSE" in without_disease
    assert secondary_fit("strike", "DISEASE_BASE_SOW_THE_FEVER_SEED",
                         "POISON_BASE_DELIVER_THE_DOSE", MECHANICS)[0] is False




