// DOM rendering shared by the phone entry point and its deterministic DOM regressions.
import {rulesTextFor, renderTipCard, renderReadableRules, actionSummary} from '../tabletop/rules.js';
import {layoutText} from '../tabletop/presentation.js';
import {optionText, reactionAnswer, reactionMenuAnswers, spaceOptionText, suggestedOption} from './play-model.js?v=onesheet4';

export function node(doc, tag, text = '', cls = '') {
  const n = doc.createElement(tag);
  if (text) n.textContent = String(text);
  if (cls) n.className = cls;
  return n;
}
export function button(doc, text, press) {
  const b = node(doc, 'button', text); b.type = 'button'; b.addEventListener('click', press); return b;
}
export function rulesDetails(doc, text, label = 'Full rules text', hover = null) {
  if (hover?.player_card) return renderTipCard(doc, hover);
  const d = node(doc, 'details'); d.append(node(doc, 'summary', label), renderReadableRules(doc, text || 'No additional rules text was supplied for this option.')); return d;
}

export function renderGuidedActions(host, menu, sheet, state, view, handlers) {
  const doc = host.ownerDocument || document;
  const proposal = suggestedOption(menu, state, view);
  host.replaceChildren();
  const card = node(doc, 'section', '', 'play-action');
  card.append(node(doc, 'h3', 'Suggested plan — next step'));
  if (proposal) {
    if (proposal.fallback) card.append(node(doc, 'p', 'No ranked suggestion is available. This is the first available step in the menu; use Change to compare every alternative.'));
    if (proposal.unresolved) card.append(node(doc, 'p', `${proposal.label}: check the available targets before confirming.`));
    else card.append(node(doc, 'p', `${proposal.label}: ${optionText(proposal.option, state, view)}`));
    if (proposal.group) {
      const row = sheet?.buttons?.find(b => b.combat?.source_definition_id === proposal.group.source_definition_id);
      card.append(node(doc, 'p', proposal.group.cost_label || actionSummary(row || proposal.group)),
        rulesDetails(doc, layoutText(proposal.group.hover) || proposal.group.description || rulesTextFor(sheet, row), 'Rules', proposal.group.hover));
    }
    if (proposal.unresolved || (proposal.option?.deferred_route && !proposal.option.route_checked))
      card.append(button(doc, proposal.unresolved ? 'Check targets for this step' : 'Check route for this step', () => handlers.inspect(proposal)));
    else card.append(button(doc, 'Confirm this step', () => handlers.confirm(proposal.option.candidate_id)));
  } else card.append(node(doc, 'p', 'No ranked suggestion is available. Choose any legal action with Change.'));
  card.append(node(doc, 'p', 'You confirm each step. After it resolves, the app reads the fight again before suggesting the next step.'),
    button(doc, 'Change — edit target, move or choose any alternative', handlers.change));
  host.append(card);
}

export function renderOptions(host, options, state, view, choose, cancel) {
  const doc = host.ownerDocument || document;
  host.replaceChildren(button(doc, 'Cancel — choose another action', cancel));
  for (const option of options) {
    const label = mode => {
      if (!option.deferred_route) return optionText(option, state, view);
      const checked = option.route_checked && option.route_mode === mode;
      const display = {...option, movement_mode: mode,
        path: checked ? option.path : [], hazard_exposure: checked && option.hazard_exposure};
      return (checked ? 'Confirm move — ' : 'Check route — ') + optionText(display, state, view);
    };
    const b = button(doc, label(option.movement_mode || 'walk'), () => choose(option));
    b.dataset.candidate = option.candidate_id;
    host.append(b);
    if (option.can_jump_down) host.append(button(doc, `${label('jump_down')} · Jump down (falling can hurt you)`, () => choose(option, 'jump_down')));
  }
}

export function renderReaction(host, prompt, {answer, error, selected: initial = [], onSelect = () => {}}) {
  const doc = host.ownerDocument || document;
  host.replaceChildren();
  if (prompt.alternatives) {
    host.append(node(doc, 'p', 'Choose your reaction. Compare every option and its cost before choosing.'));
    prompt.alternatives.forEach((row, index) => {
      const section = node(doc, 'section', '', 'play-action');
      section.append(node(doc, 'h3', `${row.reactor || 'Your character'} · ${row.reaction}`));
      for (const [label, value] of [['Trigger', row.trigger || row.moment], ['Cost now', row.cost], ['What happens', row.summary],
        ['Limits', row.limits], ['At this table', row.table_note]]) if (value) section.append(node(doc, 'p', `${label}: ${value}`));
      if (row.rules) section.append(rulesDetails(doc, row.rules));
      section.append(button(doc, `Choose ${row.reaction}`, () => {
        if (row.choice) {
          renderReaction(host, row, {error, answer: selected => answer(reactionMenuAnswers(prompt, index, selected))});
          host.append(button(doc, 'Back — compare all reactions', () => renderReaction(host, prompt, {answer, error})));
        } else return answer(reactionMenuAnswers(prompt, index, reactionAnswer(row, [])));
      }));
      host.append(section);
    });
    host.append(button(doc, 'Pass — keep your Reaction and resources', () => answer(reactionMenuAnswers(prompt, -1))));
    return;
  }
  const say = rows => { for (const [label, text] of rows) if (text) host.append(node(doc, 'p', `${label}: ${text}`)); };
  say([['Trigger', prompt.trigger || prompt.moment], ['Cost now', prompt.cost]]);
  const choice = prompt.choice;
  const selected = new Set(initial);
  const use = ids => { try { return answer(reactionAnswer(prompt, ids)); } catch (e) { return error(e.message); } };
  const options = node(doc, 'div', '', 'play-options');
  if (choice) {
    host.append(node(doc, 'p', choice.maximum === 1 ? 'Choose one.' : `Choose ${choice.minimum === choice.maximum ? choice.maximum : `${choice.minimum}–${choice.maximum}`}.`));
    for (const option of choice.options || []) {
      const labelText = spaceOptionText(option, choice.space_map);
      const description = option.description && option.description !== option.label ? spaceOptionText({...option, label: option.description}, choice.space_map) : '';
      const text = `${labelText}${description ? ` — ${description}` : ''}`;
      if (choice.maximum > 1) {
        const label = node(doc, 'label'), input = node(doc, 'input'); input.type = 'checkbox'; input.value = option.id;
        input.checked = selected.has(option.id);
        input.addEventListener('change', () => { if (input.checked) selected.add(option.id); else selected.delete(option.id); onSelect(option.id, input.checked); });
        label.append(input, node(doc, 'span', text));
        options.append(label);
      } else options.append(button(doc, text, () => use([option.id])));
    }
    if (choice.maximum > 1 || choice.minimum === 0) options.append(button(doc, 'Confirm choices', () => use([...selected])));
  } else options.append(button(doc, `Use ${prompt.reaction || 'reaction'}`, () => use([])));
  if (!choice || choice.allow_decline) options.append(button(doc, 'Decline — do not use this ability', () => answer({...prompt.context, selection: 'DECLINE'})));
  // The answers stand above the long text: on a phone they were below the fold.
  host.append(options);
  say([['What happens', prompt.summary], ['Limits', prompt.limits], ['At this table', prompt.table_note]]);
  if (prompt.rules) host.append(rulesDetails(doc, prompt.rules, 'Full rules, targets and duration'));
}
