"""Clarity B08 review fixes: card terms need definitions; two facts stay short."""
from tools.card_lint import catalogue

COURT = 'tianxia.subpath.qi.empyreal_administrator.feature.court_of_duty'
WHITE_SUN = 'tianxia.subpath.qi.empyreal_administrator.feature.white_sun_judgment'


def test_range_fact_is_short_and_detail_stays_in_effect():
    card = catalogue()[COURT]
    assert ('Range', '30 feet') in card['facts']
    assert any("Empyreal Layer's 30 feet at activation" in item for item in card['groups']['Effect'])


def test_duration_fact_is_instantaneous_and_restriction_stays_in_effect():
    card = catalogue()[WHITE_SUN]
    assert ('Duration', 'Instantaneous') in card['facts']
    assert any("Duration: Idghkbayttglf; the oishry-sbdd vhlahpbmtmt dcou at the end of the nhcavicv ppysldyk's aalr turn." == item
               for item in card['groups']['Limits'])
