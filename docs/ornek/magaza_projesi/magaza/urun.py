"""Örnek proje: ürün ve stok."""


class Urun:
    def __init__(self, ad: str, fiyat: float, stok: int):
        if fiyat < 0 or stok < 0:
            raise ValueError("Fiyat ve stok negatif olamaz")
        self.ad = ad
        self.fiyat = fiyat
        self.stok = stok

    def stoktan_dus(self, adet: int) -> int:
        if adet <= 0:
            raise ValueError("Adet pozitif olmalı")
        if adet > self.stok:
            raise ValueError("Yetersiz stok")
        self.stok -= adet
        return self.stok
