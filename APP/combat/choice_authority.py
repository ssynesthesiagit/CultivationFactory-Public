from __future__ import annotations

from itertools import product
from typing import Iterable

from .gate2_runtime_models import CandidateChoiceDomain, LegalCandidate


def choice_domains_for(option_ids: Iterable[str]) -> tuple[CandidateChoiceDomain, ...]:
    options = tuple(option_ids)
    if len(options) != 1:
        # Several untyped options are a rules gap: the candidate stays visible,
        # and choice_authority_status reports it as GAP.
        return ()
    return (
        CandidateChoiceDomain(
            domain_id="candidate_bound_options",
            display_name="Candidate-bound option",
            selection_rule="EXACT_SET",
            option_ids=options,
            minimum_selections=1,
            maximum_selections=1,
            default_option_ids=options,
        ),
    )


def choice_authority_status(option_ids: Iterable[str], domains: Iterable[CandidateChoiceDomain]) -> str:
    options = tuple(option_ids)
    if not options:
        return "NOT_APPLICABLE"
    covered = {option for domain in domains for option in domain.option_ids}
    return "COMPLETE" if covered == set(options) else "GAP"


def validate_option_selection(candidate: LegalCandidate, selected: Iterable[str]) -> tuple[str, ...]:
    selected_tuple = tuple(selected)
    findings: list[str] = []
    if len(set(selected_tuple)) != len(selected_tuple):
        findings.append("duplicate_option_id")
    if any(option not in candidate.option_ids for option in selected_tuple):
        findings.append("option_not_offered")
    if candidate.choice_authority_status == "GAP":
        findings.append("choice_authority_gap")
        return tuple(findings)
    domains = candidate.choice_domains
    covered = {option for domain in domains for option in domain.option_ids}
    if any(option not in covered for option in selected_tuple):
        findings.append("option_without_typed_domain")
    selected_set = set(selected_tuple)
    for domain in domains:
        count = sum(1 for option in domain.option_ids if option in selected_set)
        if count < domain.minimum_selections:
            findings.append(f"domain_minimum_not_met:{domain.domain_id}")
        if count > domain.maximum_selections:
            findings.append(f"domain_maximum_exceeded:{domain.domain_id}")
        if domain.selection_rule == "EXACT_SET" and count != len(domain.option_ids):
            findings.append(f"domain_exact_set_mismatch:{domain.domain_id}")
    return tuple(findings)



def canonicalize_option_selection(candidate: LegalCandidate, selected: Iterable[str]) -> tuple[str, ...]:
    """Return a deterministic domain-ordered selection for controller intents.

    Retained Gate 2 scripted intent bytes are not rewritten. Gate 4/Gate 5
    controllers use this order so independent typed domains resolve through the
    accepted order-sensitive runtime without changing historical replay truth.
    """
    selected_set = set(selected)
    if not candidate.choice_domains:
        return tuple(selected)
    return tuple(
        option
        for domain in candidate.choice_domains
        for option in domain.option_ids
        if option in selected_set
    )

def default_option_selection(candidate: LegalCandidate) -> tuple[str, ...]:
    if not candidate.choice_domains:
        return ()
    return tuple(
        option
        for domain in candidate.choice_domains
        for option in domain.default_option_ids
    )


def expand_option_selections(candidate: LegalCandidate, *, limit: int = 32) -> tuple[tuple[str, ...], ...]:
    if not candidate.option_ids:
        return ((),)
    if candidate.choice_authority_status != "COMPLETE":
        return tuple((option,) for option in candidate.option_ids)
    domain_rows: list[tuple[tuple[str, ...], ...]] = []
    for domain in candidate.choice_domains:
        if domain.selection_rule == "EXACT_SET":
            rows = (tuple(domain.option_ids),)
        elif domain.selection_rule == "EXACTLY_ONE":
            rows = tuple((option,) for option in domain.option_ids)
        elif domain.selection_rule == "ZERO_OR_ONE":
            rows = ((),) + tuple((option,) for option in domain.option_ids)
        else:
            rows = (tuple(domain.default_option_ids),)
        domain_rows.append(rows)
    expanded: list[tuple[str, ...]] = []
    for row in product(*domain_rows):
        selection = tuple(option for group in row for option in group)
        if not validate_option_selection(candidate, selection):
            expanded.append(selection)
        if len(expanded) > limit:
            raise ValueError(f"candidate option expansion exceeds {limit}: {candidate.candidate_id}")
    return tuple(expanded)
