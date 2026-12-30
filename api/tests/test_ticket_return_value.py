"""The printed ticket must use the return value Odoo gives today.

The screen shows the value read from Odoo at scan time, while the ticket sums
the values stored in the local database. Both must agree after a change in Odoo.

Offline: Odoo and the printer are faked, the database is a temporary SQLite file.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pytest

from src.database import ConsigneDatabase
from src.engine import ConsigneEngine

SCHEMA = Path(__file__).parent.parent / "database" / "schema.sql"

FRITZ = "4260107220015"
PAJOT = "5411087001029"


class FakeOdoo:
    """Catalogue: barcode -> (product id, name, return product or None)."""

    def __init__(self):
        self.catalogue = {}

    @contextmanager
    def make_session(self):
        yield self

    def set_product(self, barcode, opid, return_id=None, value=None):
        ret = None if return_id is None else (return_id, f"Consigne {return_id}", True, value)
        self.catalogue[barcode] = (opid, f"Produit {opid}", ret)

    def get_product_from_barcode(self, barcode):
        return barcode if barcode in self.catalogue else None

    def product_to_record(self, barcode):
        opid, name, _ = self.catalogue[barcode]
        return (opid, name, barcode)

    def get_product_return(self, barcode):
        ret = self.catalogue[barcode][2]
        return (ret is not None, ret)

    def product_return_to_record(self, ret):
        return ret


class FakePrinter:
    def __init__(self):
        self.tickets = []

    @contextmanager
    def make_printer_session(self):
        yield self

    def print_ticket(self, **ticket):
        self.tickets.append(ticket)


@pytest.fixture
def odoo():
    return FakeOdoo()


@pytest.fixture
def engine(tmp_path, odoo):
    path = tmp_path / "consigne.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA.read_text())
        conn.execute(
            "INSERT INTO consigne (consigne_barcode, consigne_barcode_base, consigne_active)"
            " VALUES ('9991234000006', '1234', 1)"
        )
    database = ConsigneDatabase("sqlite", str(path))
    database.add_user(1, 101, "Receveur")
    database.add_user(2, 102, "Accueil")
    return ConsigneEngine(odoo, database, FakePrinter(), None)


def scan_and_print(engine, *barcodes):
    """Return the values shown on screen and the printed ticket."""
    deposit_id = engine.initialize_return(1, 2)
    shown = [engine.return_product(deposit_id, b)["return_value"] for b in barcodes]
    engine.generate_ticket(deposit_id)
    return shown, engine.printer.tickets[-1]


def test_value_changed_on_the_return_product(engine, odoo):
    odoo.set_product(FRITZ, 10, return_id=50, value=0.10)
    scan_and_print(engine, FRITZ)

    odoo.set_product(FRITZ, 10, return_id=50, value=0.08)
    shown, ticket = scan_and_print(engine, FRITZ)

    assert shown == [0.08]
    assert float(ticket["total_value"]) == pytest.approx(0.08)
    assert ticket["ean"][7:12] == "00008"


def test_product_linked_to_another_return_product(engine, odoo):
    odoo.set_product(PAJOT, 11, return_id=60, value=0.25)
    scan_and_print(engine, PAJOT)

    odoo.set_product(PAJOT, 11, return_id=61, value=0.20)
    shown, ticket = scan_and_print(engine, PAJOT)

    assert shown == [0.20]
    assert float(ticket["total_value"]) == pytest.approx(0.20)
    assert ticket["returns_lines"][0][0] == "Consigne 61"


def test_product_no_longer_returnable(engine, odoo):
    odoo.set_product(FRITZ, 10, return_id=50, value=0.10)
    odoo.set_product(PAJOT, 11, return_id=60, value=0.25)
    scan_and_print(engine, FRITZ, PAJOT)

    odoo.set_product(FRITZ, 10)
    shown, ticket = scan_and_print(engine, FRITZ, PAJOT)

    assert shown == [0.0, 0.25]
    assert float(ticket["total_value"]) == pytest.approx(0.25)


def test_unchanged_products_add_up(engine, odoo):
    odoo.set_product(FRITZ, 10, return_id=50, value=0.10)
    odoo.set_product(PAJOT, 11, return_id=60, value=0.25)
    scan_and_print(engine, FRITZ, PAJOT)
    shown, ticket = scan_and_print(engine, FRITZ, FRITZ, PAJOT)

    assert float(ticket["total_value"]) == pytest.approx(sum(shown)) == pytest.approx(0.45)
