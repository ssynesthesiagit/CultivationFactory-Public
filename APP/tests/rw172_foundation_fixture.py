"""Synthetic Foundation catalog for the RW172 combat regressions.

The real catalog is authenticated elsewhere; these tests exercise combat rather
than the public export's deliberately scrambled catalog prose.
"""
import pytest
from non_aspect_authority import foundation_mechanics as fm

GOLDEN = 'heavy_gold_body_v0_2C'
TYRANT = 'nine_red_gates_body_v0_2D'
WOMB = 'black_seam_second_skin_v0_2B'

FEATURES = {
    GOLDEN: [
        ('Heavy-Gold Frame', 'Awakened'), ('Generate Heavy-Gold Pulse', 'Awakened'),
        ('Heavy-Gold Guard', 'Awakened'), ('Heavy-Gold Rebuke', 'Awakened'),
        ('Refuse Heaven-Lock', 'Awakened'), ('Refined: Bright Blood Root', 'Refined'),
        ('Refined: Pressure Becomes Method', 'Refined'), ('Perfected: Keel-Deep Wake', 'Perfected'),
    ],
    TYRANT: [
        ('Red Gate Frame', 'Awakened'), ('Generate Red Gate Pulse', 'Awakened'),
        ('Red Gate Surge', 'Awakened'), ('Shoulder-Gate', 'Awakened'),
        ('Red Gate Crush', 'Awakened'), ('Refined: Hard Blood', 'Refined'),
        ('Refined: Gate Momentum', 'Refined'), ('Perfected: Nine Gates Slam Shut', 'Perfected'),
    ],
    WOMB: [
        ('Second-Skin Frame', 'Awakened'), ('Generate Stolen Spark', 'Awakened'),
        ('Devouring Return', 'Awakened'), ('Spark-Seizing Blow', 'Awakened'),
        ('Shedding-Husk Surge', 'Awakened'), ('Refined: Black-Seam Refinement', 'Refined'),
        ('Refined: Imperishable Husk', 'Refined'), ('Perfected: Skin Across the Sky', 'Perfected'),
    ],
}


@pytest.fixture
def synthetic_foundations(monkeypatch):
    records = {}
    for identity, names in FEATURES.items():
        blocks = []
        for name, stage in names:
            effect = ('Your maximum Hit Points increase by twice your Proficiency Bonus.'
                      if identity == GOLDEN and name == 'Heavy-Gold Frame' else 'Synthetic fixture.')
            blocks.append(f'#### {name}\n**Type:** Passive\n**Available At:** {stage}\n**Effect:** {effect}\n')
        records[identity] = {
            'foundation_id': identity, 'stage': 'Awakened', 'foundation_resource': 'Fixture Pulse 0/1',
            'compatible_path_ids': ['QI_CULTIVATION'], 'source': {'fixture': identity},
            'semantic_surfaces': {
                'resource': '### Fixture Pulse\n| **Maximum** | 1 |\n| **Starting Amount** | 0 |\n',
                'features': '\n'.join(blocks), 'progression': '',
            },
        }
    monkeypatch.setattr(fm, 'verified_foundation_records', lambda: records)
    return records
