"""Static code metrics (radon) and estimates derived from them."""

from __future__ import annotations

from radon.complexity import cc_visit
from radon.metrics import h_visit, mi_visit
from radon.raw import analyze


def compute_metrics(source: str) -> dict[str, float]:
    """Return size, Halstead, complexity and maintainability metrics."""
    raw = analyze(source)
    halstead = h_visit(source).total
    blocks = cc_visit(source)
    complexities = [block.complexity for block in blocks] or [1]
    return {
        "LOC": raw.loc,
        "LLOC": raw.lloc,
        "SLOC": raw.sloc,
        "Yorum Satırı": raw.comments,
        "Çoklu Satır (docstring)": raw.multi,
        "Boş Satır": raw.blank,
        "Halstead Kelime Haznesi": halstead.vocabulary,
        "Halstead Uzunluk": halstead.length,
        "Halstead Hacim": round(halstead.volume, 3),
        "Halstead Zorluk": round(halstead.difficulty, 3),
        "Halstead Çaba": round(halstead.effort, 3),
        "Halstead Zaman (sn)": round(halstead.time, 3),
        "Halstead Tahmini Hata": round(halstead.bugs, 4),
        "Fonksiyon/Sınıf Sayısı": len(blocks),
        "Çevrimsel Karmaşıklık (ort.)": round(sum(complexities) / len(complexities), 2),
        "Çevrimsel Karmaşıklık (maks.)": max(complexities),
        "Sürdürülebilirlik İndeksi": round(mi_visit(source, multi=True), 3),
    }


def estimate_quality(source: str) -> dict[str, float]:
    """Estimate defect count and optimal test count from code metrics.

    Defects follow Halstead's ``B = V / 3000``. The optimal test count is the
    number of linearly independent paths (McCabe), summed over all functions.
    """
    functions = [b for b in cc_visit(source) if not hasattr(b, "methods")]
    return {
        "estimated_defects": round(h_visit(source).total.bugs, 4),
        "optimal_tests": sum(f.complexity for f in functions) or 1,
    }
