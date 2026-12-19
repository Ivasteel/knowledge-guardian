# -*- coding: utf-8 -*-
"""Версія 1.1: форматування чисел в аналітиці як у дисертації (кома, один знак, округлення "половина вгору")."""
import kg_analytics_ui as A


def test_half_up_percent_and_numbers():
    assert A.pc(0.0035) == "0,4"            # ІКЗ після заходів для зварювання (A2-33)
    assert A.pc(0.3125) == "31,3"           # індекс економічної групи (A3-032)
    assert A.pc(0.589236) == "58,9"
    assert A.num(-5.7764) == "-5,8"
    assert A.num(1610.1) == "1 610,1"
    assert A.pc(None) == "-"


def test_reference_inventory_matches_dissertation_example():
    inv = A.reference_inventory()
    assert [A.pc(k["calc"]["IKZ0"]) for k in inv] == ["4,0", "22,9", "1,1", "1,1", "23,0", "60,0"]
    assert inv[5]["calc"]["deficit"]
