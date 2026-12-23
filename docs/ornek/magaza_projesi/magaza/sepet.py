"""Örnek proje: diğer iki dosyayı kullanan sepet hesabı."""

from magaza.indirim import indirim_orani
from magaza.urun import Urun


def sepet_tutari(fiyat: float, adet: int, uye: bool) -> float:
    urun = Urun("ürün", fiyat, 100)
    urun.stoktan_dus(adet)
    tutar = urun.fiyat * adet
    return round(tutar * (1 - indirim_orani(tutar, uye)), 2)


def kargo(tutar: float) -> float:
    if tutar >= 500:
        return 0.0
    return 49.9
