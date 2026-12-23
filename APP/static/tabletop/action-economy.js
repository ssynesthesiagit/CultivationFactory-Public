export const ECONOMY_SLOTS = {ACTION: 'Action', BONUS_ACTION: 'Bonus action', REACTION: 'Reaction',
  FREE: 'Free', MOVE: 'Movement', NONE: 'No action'};
export const economySlot = economy => ECONOMY_SLOTS[economy] || 'Action';
