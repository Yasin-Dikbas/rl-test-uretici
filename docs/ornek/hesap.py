"""Örnek uygulama: sunumda yüklenecek kod."""


def kargo_ucreti(agirlik: float, uzaklik: int, uye: bool) -> float:
    """Kargo ücretini hesaplar."""
    if agirlik <= 0 or uzaklik < 0:
        raise ValueError("Geçersiz ağırlık veya uzaklık")
    ucret = 50.0
    if agirlik > 10:
        ucret += (agirlik - 10) * 5
    if uzaklik > 500:
        ucret *= 1.5
    elif uzaklik > 100:
        ucret *= 1.2
    if uye:
        ucret *= 0.9
    return round(ucret, 2)


def harf_notu(puan: int) -> str:
    """Puanı harf notuna çevirir."""
    if puan < 0 or puan > 100:
        return "Geçersiz"
    if puan >= 85:
        return "AA"
    if puan >= 70:
        return "BB"
    if puan >= 50:
        return "CC"
    return "FF"
