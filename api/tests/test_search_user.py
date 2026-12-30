"""Search a member by name, by number, or by scanning their card.

Offline: the Odoo client is faked and applies the search conditions itself.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.odoo import OdooSession


def partner(id, barcode, name, state="up_to_date"):
    number = int(barcode[4:10])
    return SimpleNamespace(
        id=id,
        barcode=barcode,
        barcode_base=number,
        name=name,
        display_name=f"{number} - {name}",
        cooperative_state=state,
    )


PARTNERS = [
    partner(1, "0420000500001", "TITULAIRE, Tom"),
    partner(2, "0421000500008", "ASSOCIE, Ada"),
    partner(3, "0420000501008", "PARTI, Paul", state="unsubscribed"),
    partner(4, "0422000502002", "FUTUR, Fanny"),  # a series Odoo does not use yet
]
OPERATORS = {
    "=": lambda value, expected: value == expected,
    "!=": lambda value, expected: value != expected,
    "ilike": lambda value, expected: expected.lower() in value.lower(),
}


class FakeClient:
    def model(self, name):
        assert name == "res.partner"
        return self

    def browse(self, conditions):
        return [
            p for p in PARTNERS
            if all(OPERATORS[op](getattr(p, field), expected) for field, op, expected in conditions)
        ]


def found(value):
    return [match[0] for match in OdooSession(FakeClient()).fuzzy_user_search(value)]


@pytest.mark.parametrize("card, member", [("0420000500001", 1), ("0421000500008", 2), ("0422000502002", 4)])
def test_scanned_card_finds_its_only_owner(card, member):
    assert found(card) == [member]


def test_scanned_card_returns_the_same_record_as_the_other_searches():
    session = OdooSession(FakeClient())

    assert session.fuzzy_user_search("0421000500008") == [(2, 500, "500 - ASSOCIE, Ada")]
    assert session.fuzzy_user_search("0421000500008") == session.fuzzy_user_search("ada")


@pytest.mark.parametrize("barcode", [
    "0420000501008",  # a former member
    "0420009999009",  # an unknown card
    "5411087001029",  # a bottle
])
def test_barcode_of_no_current_member_finds_nobody(barcode):
    assert found(barcode) == []


def test_number_and_name_still_work():
    assert found("500") == [1, 2]
    assert found("0500") == [1, 2]
    assert found("titulaire") == [1]


@pytest.mark.parametrize("value", [
    "04200005000010420000500001",  # a card scanned twice
    "042000050000",                # an incomplete card
])
def test_other_long_numbers_are_still_refused(value):
    with pytest.raises(ValueError, match="larger than u16"):
        found(value)
