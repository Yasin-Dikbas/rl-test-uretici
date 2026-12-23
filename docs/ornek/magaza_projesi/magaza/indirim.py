"""Örnek proje: indirim kuralları."""


def indirim_orani(tutar: float, uye: bool) -> float:
    if tutar >= 1000:
        oran = 0.15
    elif tutar >= 500:
        oran = 0.10
    else:
        oran = 0.0
    if uye:
        oran += 0.05
    return oran
