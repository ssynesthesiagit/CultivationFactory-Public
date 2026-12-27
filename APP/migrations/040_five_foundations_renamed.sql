-- Five Foundations got new names. A character that has one names it by the new record.
UPDATE projects SET project_json=
  replace(replace(replace(replace(replace(project_json,
    'ancient_desolate_sacred_body_v0_2C','heavy_gold_body_v0_2C'),
    'divine_king_body_v0_2B','tide_moon_vessel_v0_2B'),
    'heaven_tyrant_body_v0_2D','nine_red_gates_body_v0_2D'),
    'heaven_devouring_shedding_womb_v0_2B','black_seam_second_skin_v0_2B'),
    'innate_sacred_body_dao_embryo_v0_2B','first_bone_bell_body_v0_2B');
