"""Reusable presentation helpers without business logic."""

from __future__ import annotations

import html
import math

import networkx as nx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from pyvis.network import Network

from rltest.domain.models import AnalysisResult, CoverageSummary, Status, SuiteResult

ACCENT = "#2563eb"
NODE_COLORS = {
    "function": "#2563eb",
    "module": "#64748b",
    "builtin": "#94a3b8",
    "external": "#d97706",
}
# The graph is created inside a hidden tab, so it is centred again when it gets a size.
_FIT_SCRIPT = """<script>
const fit = () => network.fit({maxZoomLevel: 1.3});
new ResizeObserver(() => { network.redraw(); fit(); })
  .observe(document.getElementById("mynetwork"));
network.on("stabilized", fit);
</script>"""
POLICY_LABELS = {
    "q_learning": "RL (Q-Learning)",
    "uniform": "Eğitimsiz eylem seçimi",
    "random_input": "Rastgele test",
}
POLICY_COLORS = {"q_learning": "#2563eb", "uniform": "#d97706", "random_input": "#64748b"}
STATUS_MESSAGES = {
    Status.SYNTAX_ERROR: "Kod derlenemedi. Sözdizimini düzeltip yeniden deneyin.",
    Status.LOAD_ERROR: "Kod yüklenirken hata verdi. Kod başka dosyaları import ediyorsa "
    "projenin bütün dosyalarını veya zip halini yükleyin.",
    Status.NO_TARGET: "Test üretilecek bir fonksiyon veya metot bulunamadı.",
    Status.TIMEOUT: "Kod süre sınırını aştığı için durduruldu.",
    Status.CRASH: "Kod çalışırken Python süreci kapandı. Uygulama bundan etkilenmedi.",
    Status.NO_DOCKER: "Docker Desktop çalışmıyor. Docker Desktop'ı açıp yeniden deneyin.",
    Status.NO_IMAGE: "Bu projenin Docker imajı bilgisayarda yok. İmajları "
    "`python scripts/pull_testbeds.py` indirir.",
}
STATUS_LABELS = {
    Status.OK: "Tamam",
    Status.SYNTAX_ERROR: "Derlenemedi",
    Status.LOAD_ERROR: "Yüklenemedi",
    Status.NO_TARGET: "Fonksiyon yok",
    Status.TIMEOUT: "Süre aşıldı",
    Status.CRASH: "Süreç kapandı",
}


def show_status(result: AnalysisResult) -> bool:
    """Explain a failed analysis; return True when results can be shown."""
    if result.status is Status.OK:
        return True
    st.error(STATUS_MESSAGES[result.status])
    if result.message:
        st.code(result.message, language="text")
    return False


def percent(value: float | None) -> str:
    return "Yok" if value is None or math.isnan(value) else f"%{value:.1f}"


def show_suite(suite: SuiteResult) -> None:
    """Headline figures of one test suite."""
    coverage = suite.coverage
    first = st.columns(3)
    first[0].metric("Cover Rate (satır)", percent(coverage.line_rate))
    first[1].metric("Dal coverage", percent(coverage.branch_rate))
    first[2].metric("Test sayısı", suite.test_count)
    second = st.columns(3)
    second[0].metric(
        "Mutation Score",
        percent(suite.mutation_score),
        help=f"Öldürülen mutant: {suite.killed} / {suite.mutants}",
    )
    second[1].metric("Test süresi", f"{suite.execution_ms:.2f} ms")
    second[2].metric("Compilation Rate", percent(suite.compilation_rate))
    if suite.test_count and suite.passed < suite.test_count:
        st.warning(f"{suite.test_count} testin {suite.passed} tanesi geçti.")
    if suite.errors:
        with st.expander("Test hataları"):
            st.code("\n\n".join(suite.errors), language="text")


def show_source_coverage(source: str, coverage: CoverageSummary) -> None:
    """Source listing in which covered and missed statements are coloured."""
    covered, missed = set(coverage.covered_lines), set(coverage.missed_lines)
    rows = []
    for number, line in enumerate(source.splitlines(), 1):
        state = "hit" if number in covered else "miss" if number in missed else "none"
        mark = {"hit": "✓", "miss": "✗", "none": " "}[state]
        rows.append(
            f'<div class="{state}"><span>{number:>4} {mark}</span> {html.escape(line)}</div>'
        )
    style = (
        "<style>.cov{font:13px/1.55 Consolas,monospace;white-space:pre;overflow:auto;"
        "max-height:520px;border:1px solid #8884;border-radius:8px;padding:8px 0}"
        ".cov div{padding:0 12px;min-width:max-content}.cov span{opacity:.6}"
        ".cov .hit{background:#16a34a2e}.cov .miss{background:#dc262638}</style>"
    )
    st.markdown(f'{style}<div class="cov">{"".join(rows)}</div>', unsafe_allow_html=True)
    st.caption("✓ yeşil: çalışan satır, ✗ kırmızı: çalışmayan satır, renksiz: yürütülemez satır")


def show_graph(graph: nx.DiGraph) -> None:
    """Interactive call graph; nodes can be dragged and zoomed."""
    network = _new_network()
    network.barnes_hut(spring_length=190, spring_strength=0.02)
    for node, data in graph.nodes(data=True):
        color = NODE_COLORS.get(data.get("kind"), ACCENT)
        network.add_node(node, label=node, color=color, shape="dot", size=18)
    for origin, target in graph.edges:
        network.add_edge(origin, target, color="#94a3b8")
    _render_network(network)


def show_flow_graph(graph: nx.DiGraph) -> None:
    """Control flow graph laid out like the source: top to bottom, indented."""
    network = _new_network()
    network.toggle_physics(False)
    for row, (line, data) in enumerate(sorted(graph.nodes(data=True))):
        network.add_node(
            line,
            label=data["label"],
            x=data["indent"] * 45,
            y=row * 75,
            physics=False,
            color=ACCENT,
            shape="box",
            font={"color": "#ffffff"},
        )
    for origin, target, data in graph.edges(data=True):
        curve = {"type": "curvedCW", "roundness": 0.0 if target - origin == 1 else 0.35}
        network.add_edge(origin, target, label=data["label"], color="#94a3b8", smooth=curve)
    _render_network(network)


def _new_network() -> Network:
    return Network(height="520px", width="100%", directed=True, cdn_resources="in_line")


def _render_network(network: Network) -> None:
    page = network.generate_html(notebook=False).replace("</body>", f"{_FIT_SCRIPT}</body>")
    st.iframe(page, height=560)


def line_chart(series: dict[str, list[float]], x_title: str, y_title: str) -> go.Figure:
    """Line chart; keys are policy names or plain labels."""
    figure = go.Figure()
    for name, values in series.items():
        figure.add_scatter(
            x=list(range(1, len(values) + 1)),
            y=values,
            name=POLICY_LABELS.get(name, name),
            line={"width": 2, "color": POLICY_COLORS.get(name, ACCENT)},
        )
    figure.update_layout(
        xaxis_title=x_title,
        yaxis_title=y_title,
        height=360,
        margin={"l": 10, "r": 10, "t": 20, "b": 10},
        hovermode="x unified",
        legend={"orientation": "h", "y": 1.12},
        showlegend=len(series) > 1,
    )
    return figure


def bar_chart(labels: list[str], values: list[float], y_title: str) -> go.Figure:
    figure = go.Figure(go.Bar(x=labels, y=values, marker_color=ACCENT))
    figure.update_layout(
        yaxis_title=y_title, height=320, margin={"l": 10, "r": 10, "t": 20, "b": 10}
    )
    return figure


def project_table(results: dict[str, AnalysisResult]) -> pd.DataFrame:
    """One row per file, like the coverage view of an IDE."""
    rows = []
    for path, result in results.items():
        row = {"Dosya": path, "Durum": STATUS_LABELS[result.status]}
        if result.user:
            row["Yüklenen testler (%)"] = round(result.user.coverage.line_rate, 1)
        if result.status is Status.OK:
            coverage = result.generated.coverage
            row |= {
                "RL testleri (%)": round(coverage.line_rate, 1),
                "Kapsanan satır": len(coverage.covered_lines),
                "Kaçırılan satır": len(coverage.missed_lines),
                "Test sayısı": result.generated.test_count,
            }
        rows.append(row)
    return pd.DataFrame(rows)


def tests_table(result: AnalysisResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Test": t.name, "Çağrı": t.call[:300], "Beklenen": t.expected[:300]}
            for t in result.tests
        ]
    )
