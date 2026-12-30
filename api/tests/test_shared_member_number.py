"""Two members can share the same number (Odoo `barcode_base`).

Full barcodes start with 0420 or 0421, two series whose numbers overlap, so the
number alone does not identify anyone. Only the Odoo partner id does.

Offline: Odoo and the printer are faked, the database is a temporary SQLite file.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.database import ConsigneDatabase
from src.engine import ConsigneEngine

SCHEMA = Path(__file__).parent.parent / "database" / "schema.sql"

STAFF, HOLDER, ASSOCIATE = 1, 2, 3
SHARED_NUMBER = 500
PARTNERS = {
    STAFF: (STAFF, 101, "Accueil"),
    HOLDER: (HOLDER, SHARED_NUMBER, "Titulaire"),
    ASSOCIATE: (ASSOCIATE, SHARED_NUMBER, "Associe"),
}


class FakeOdoo:
    def __init__(self):
        self.redeemed = []

    @contextmanager
    def make_session(self):
        yield self

    def get_partner_record_from_id(self, partner_id):
        return PARTNERS.get(partner_id)

    def auth_provider(self, username, password):
        return True, int(username)

    def user_to_record(self, user):
        return PARTNERS[user]

    def get_current_shift_end_time_dist(self):
        return None

    def get_redeemed_tickets(self, bases, before, after):
        return self.redeemed

    def pos_order_line_to_record(self, record):
        return record.line


class FakePrinter:
    def __init__(self):
        self.tickets = []

    @contextmanager
    def make_printer_session(self):
        yield self

    def print_ticket(self, **ticket):
        self.tickets.append(ticket)


@pytest.fixture
def engine(tmp_path):
    path = tmp_path / "consigne.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA.read_text())
        conn.execute(
            "INSERT INTO consigne (consigne_barcode, consigne_barcode_base, consigne_active)"
            " VALUES ('9991234000006', '1234', 1)"
        )
    return ConsigneEngine(FakeOdoo(), ConsigneDatabase("sqlite", str(path)), FakePrinter(), None)


@pytest.mark.parametrize("first, second", [(HOLDER, ASSOCIATE), (ASSOCIATE, HOLDER)])
def test_both_members_can_open_a_deposit(engine, first, second):
    for partner_id in (first, second, first):
        deposit_id = engine.initialize_return(partner_id, STAFF)
        engine.generate_ticket(deposit_id)

        ticket = engine.printer.tickets[-1]
        assert (ticket["user_code"], ticket["user_name"]) == PARTNERS[partner_id][1:]


def test_one_can_receive_the_bottles_of_the_other(engine):
    deposit = engine.get_deposit_data(engine.initialize_return(HOLDER, ASSOCIATE))

    assert deposit["receiver"]["user_partner_id"] == HOLDER
    assert deposit["provider"]["user_partner_id"] == ASSOCIATE


def test_login_is_recorded_for_the_member_who_logs_in(engine):
    engine.initialize_return(HOLDER, STAFF)

    engine.authenticate_provider(str(ASSOCIATE), "password")

    assert engine.database.get_user_from_partner_id(ASSOCIATE)["last_provider_activity"]
    assert engine.database.get_user_from_partner_id(HOLDER)["last_provider_activity"] is None


def test_redeemed_ticket_is_attributed_to_the_member_who_paid(engine):
    engine.initialize_return(HOLDER, STAFF)
    partner = SimpleNamespace(id=ASSOCIATE, barcode_base=SHARED_NUMBER)
    engine.odoo.redeemed = [
        SimpleNamespace(
            order_id=SimpleNamespace(partner_id=partner),
            line=(7, datetime.now().isoformat(), 0.08, "9991234000084"),
        )
    ]
    searched = []
    # The real query is Postgres-only.
    engine.database.match_redeem_deposits = lambda barcode, user_id, value: searched.append(user_id) or []

    engine.redeem_analyzer()

    assert [engine.database.get_user_from_id(u)["user_partner_id"] for u in searched] == [ASSOCIATE]
