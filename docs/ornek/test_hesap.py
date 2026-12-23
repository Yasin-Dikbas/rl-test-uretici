"""Bilerek eksik bırakılmış örnek testler."""

from hesap import harf_notu, kargo_ucreti


def test_standart_kargo():
    assert kargo_ucreti(5, 50, False) == 50.0


def test_yuksek_not():
    assert harf_notu(90) == "AA"
