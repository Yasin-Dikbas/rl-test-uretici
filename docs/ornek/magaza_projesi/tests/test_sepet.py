"""Bilerek eksik bırakılmış örnek testler."""

from magaza.indirim import indirim_orani
from magaza.sepet import sepet_tutari


def test_indirimsiz_sepet():
    assert sepet_tutari(100, 2, False) == 200


def test_uye_indirimi():
    assert indirim_orani(1000, True) == 0.2
