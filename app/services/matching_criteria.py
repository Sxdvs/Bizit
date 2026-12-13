"""Stable identifiers for the inputs and gates of the current seven scored groups."""
CRITERIA_VERSION = 'bizit-criteria-1'
CRITERIA = (
    ('required_skill_coverage', 'T'),
    ('declared_skill_tags', 'T'),
    ('declared_competency_levels', 'T'),
    ('functional_requirements', 'T'),
    ('integration_requirements', 'T'),
    ('security_requirements', 'T'),
    ('operational_requirements', 'T'),
    ('optional_requirement_coverage', 'T'),
    ('industry_match', 'D'),
    ('verified_relevant_skill_coverage', 'E'),
    ('verified_evidence_level', 'E'),
    ('accepted_pilots', 'R'),
    ('rejected_pilots', 'R'),
    ('smoothed_acceptance_rate', 'R'),
    ('company_name_present', 'C'),
    ('pilot_price_present', 'C'),
    ('start_date_present', 'C'),
    ('delivery_duration_present', 'C'),
    ('budget_cap', 'B'),
    ('pilot_price_fit', 'B'),
    ('voluntary_free_pilot', 'B'),
    ('start_before_deadline', 'A'),
    ('delivery_within_deadline', 'A'),
    ('deadline_slack', 'A'),
    ('free_pilot_deadline_cap', 'A'),
)


def snapshot():
    return {'version': CRITERIA_VERSION,
            'criteria': [{'id': key, 'group': group} for key, group in CRITERIA]}
