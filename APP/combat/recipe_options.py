"""Optional payment substitutions on an owned recipe release's variants.

A recipe release is a base technique variant whose typed record carries a
``recipe_id``. The compiler owns IDs, base economy, payment, range, resource
resolution and optional modifiers. Old stored bundles are not rebuilt.
"""
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RecipeOption:
    base_id: str
    recipe_id: str
    effects: list[dict[str, Any]]
    target_kind: str
    area: dict[str, Any] | None = None


def compose_payment_variants(base, payments, apply_modifier):
    """A recipe's optional payment substitution can accompany another modifier.

    Each recipe variant selects at most one substitution and one other optional
    modifier. The compiler applies the full substitution after the other modifier:
    payment, effects/dice, range/reach, area, duration and economy. The chosen
    records are exported in typed.selected_modifiers for consumers. The callbacks
    return private data; neither a source variant nor its authority is mutated.
    """
    if not base['typed'].get('recipe_id'):
        return
    variants = list(base['variants'])
    substitutions = [v for v in variants if (v.get('_compose') or {}).get('modifier', {}).get('replace_cost')]
    for replacement in substitutions:
        part = replacement['_compose']
        for variant in variants:
            other = variant.get('_compose') or {}
            if not other or other['key'] == part['key'] or other['modifier'].get('replace_cost'):
                continue
            for way, costs, label in payments(part['modifier'], variant['costs']):
                changed = apply_modifier(variant, part)
                typed = changed['typed']
                typed['selected_modifiers'] = [typed['modifier'], replacement['typed']['modifier']]
                from .action_variants import choice, cost_delta, variant as identity
                prior = variant.get('variant') or identity(base['action_id'], base['name'])
                final_costs = [*costs, *part['spend']]
                selected = choice("modifier:" + part['key'], part['key'], part['name'],
                                  cost_delta(final_costs, variant['costs']))
                base['variants'].append({**variant, **changed,
                    'variant': identity(prior.base_key, prior.base_label, [*prior.choices, selected]),
                    'action_id': f"{variant['action_id']}+recipepay.{part['key']}.{way}",
                    'name': f"{variant['name']} + {part['name']}" + (f' ({label})' if way else ''),
                    'costs': final_costs, 'typed': typed})
