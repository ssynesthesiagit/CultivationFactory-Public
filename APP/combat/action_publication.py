"""Compiler publication checks shared by grant headings and empty action rows.

This module describes whether an action has something to resolve; it does not
implement abilities, infer effects from prose, or change execution.
"""
import re


def grant_heading(record, text, mechanics):
    """A grant-only parent with separately typed child headings is not an action.

    Children are the headings deeper than the parent heading (old ``####``
    children under ``###``, Bible ``###`` children under ``##``); every child
    heading must name a separately typed sibling in the same aspect.
    """
    if record.get('effects') or record.get('riders') or record.get('options'):
        return False
    headings = [(len(m[1]), m[2].strip()) for m in re.finditer(r'(?m)^(#{2,6})\s+(.+)$', text or '')]
    if len(headings) < 2:
        return False
    parent_level = headings[0][0]
    children = [title for level, title in headings[1:] if level > parent_level]
    if not children:
        return False
    names = {row.get('name') for key, row in mechanics.items()
             if key != record.get('mechanic_id') and row.get('aspect_id') == record.get('aspect_id')}
    return all(name in names for name in children)


def has_resolution(action, statuses, info):
    """Keep executable rows and reviewed manual rules.

The compiler calls this after all action transforms. Rule text (``gm_text``,
``riders``) is not an effect: a button that only prints text would spend the
turn for nothing.
"""
    if action.resolution_kind != 'TYPED':
        return True
    typed = action.parameters.get('typed') or {}
    if typed.get('effects') or typed.get('weapon') or typed.get('zone_spec'):
        return True
    source = typed.get('option_of') or typed.get('source')
    if action.source_definition_id in info.get('implemented_action_ids', ()):
        return True
    if (statuses.get(source) or {}).get('status') == 'table':
        return True
    return bool(action.parameters.get('gm_only') or action.parameters.get('manual'))
