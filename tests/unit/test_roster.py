"""Roster lookups."""

def test_mentions_match_employee_ids():
    from helpdesk.roster import Roster
    ro = Roster()
    assert [r["employee_id"] for r in ro.mentions("Please change my manager to E1006.", exclude="E1030", ids=True)] == ["E1006"]
    assert ro.mentions("E9999 and e1030", exclude="E1030", ids=True) == []
    assert ro.mentions("E1006", exclude="E1030") == []  # routing ignores IDs, as before
