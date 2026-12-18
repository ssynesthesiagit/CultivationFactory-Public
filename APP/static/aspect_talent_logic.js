(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.TianxiaAspectTalentLogic = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function uniqueIds(values) {
    const result = [];
    const seen = new Set();
    for (const value of Array.isArray(values) ? values : []) {
      if (typeof value !== "string" || !value || seen.has(value)) continue;
      seen.add(value);
      result.push(value);
    }
    return result;
  }

  function uniqueChoices(choices) {
    const result = [];
    const seen = new Set();
    for (const choice of Array.isArray(choices) ? choices : []) {
      const choiceId = choice && typeof choice.choice_id === "string" ? choice.choice_id : "";
      if (!choiceId || seen.has(choiceId)) continue;
      seen.add(choiceId);
      result.push(choice);
    }
    return result;
  }

  function talentAspectIds(index, talentId) {
    return uniqueIds(index && index.by_talent ? index.by_talent[talentId] : []);
  }

  function talentIdsForAspect(index, aspectId) {
    return uniqueIds(index && index.by_aspect ? index.by_aspect[aspectId] : []);
  }

  function removeaspectselection(aspectIds, talentIds, aspectId, index) {
    const remainingAspects = uniqueIds(aspectIds).filter(id => id !== aspectId);
    const remainingaspectset = new Set(remainingAspects);
    const keptTalents = [];
    const removedTalentIds = [];
    for (const talentId of uniqueIds(talentIds)) {
      const supports = talentAspectIds(index, talentId);
      if (supports.includes(aspectId) && supports.length && !supports.some(id => remainingaspectset.has(id))) {
        removedTalentIds.push(talentId);
      } else {
        keptTalents.push(talentId);
      }
    }
    return {
      aspect_ids: remainingAspects,
      talent_ids: keptTalents,
      removed_talent_ids: removedTalentIds,
    };
  }

  function normalizeLockedSelections(locked) {
    const result = {};
    if (!locked || typeof locked !== "object") return result;
    for (const [slotId, values] of Object.entries(locked)) {
      const normalized = uniqueIds(values);
      if (normalized.length) result[slotId] = normalized;
    }
    return result;
  }

  return {
    normalizeLockedSelections,
    removeaspectselection,
    talentIdsForAspect,
    talentAspectIds,
    uniqueChoices,
    uniqueIds,
  };
});
