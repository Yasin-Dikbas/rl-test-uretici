"""Pages of the Streamlit application."""

from __future__ import annotations

import ast
from dataclasses import dataclass

import pandas as pd
import streamlit as st

from rltest.config import Settings
from rltest.core.call_graph import build_call_graph, build_control_flow_graph
from rltest.core.metrics import compute_metrics, estimate_quality
from rltest.data.project import Project, ProjectError, build_project, decode
from rltest.data.repositories import DATASET_ROLES, HUMANEVAL, create_repository
from rltest.domain.models import AnalysisResult, Policy, Problem, Status
from rltest.sandbox.container import is_docker_running
from rltest.services.analysis import (
    AnalysisService,
    ModelStore,
    merge_suites,
    module_name_from,
    unmeasured,
)
from rltest.services.batch import COLUMNS, BatchService, save_report, summarize
from rltest.ui import components as ui

_FROM_DATASET, _FROM_FILE, _FROM_TEXT = "Veri setinden seç", "Dosya yükle", "Kod yapıştır"
FULL_EXPERIMENT = "tam_deney.xlsx"


@dataclass(frozen=True)
class Selection:
    """What the user wants to analyse; ``project`` is set for several files."""

    problem: Problem
    module_name: str = "program"
    project: Project | None = None


@st.cache_data
def _load_dataset(name: str) -> list[Problem]:
    return create_repository(name).load()


def _task_label(problem: Problem) -> str:
    detail = problem.container["code_file"] if problem.container else problem.entry_point
    return f"{problem.task_id}  {detail}"


def _select_problem() -> Selection:
    """Input area: returns the chosen program or project."""
    origin = st.radio(
        "Kaynak", [_FROM_DATASET, _FROM_FILE, _FROM_TEXT], horizontal=True, key="origin"
    )
    if origin == _FROM_DATASET:
        names = list(DATASET_ROLES)
        left, right = st.columns(2)
        dataset = left.selectbox("Veri seti", names, index=names.index(HUMANEVAL), key="dataset")
        problems = {p.task_id: p for p in _load_dataset(dataset)}
        task = right.selectbox(
            "Program",
            list(problems),
            format_func=lambda key: _task_label(problems[key]),
            key=f"task_{dataset}",
        )
        return Selection(problems[task])
    if origin == _FROM_FILE:
        return _select_files()
    left, right = st.columns(2)
    source = left.text_area("Uygulama kodu", height=280, key="code_text")
    tests = right.text_area("Test kodu (isteğe bağlı)", height=280, key="test_text")
    return Selection(Problem("program", "", source, "", tests))


def _select_files() -> Selection:
    left, right = st.columns(2)
    code = left.file_uploader(
        "Uygulama kodu (.py dosyaları veya projenin .zip hali)",
        type=["py", "zip"],
        accept_multiple_files=True,
        key="code_file",
    )
    tests = right.file_uploader(
        "Test kodu (.py, isteğe bağlı)", type="py", accept_multiple_files=True, key="test_file"
    )
    empty = Selection(Problem("program", "", ""))
    if not code:
        return empty
    if len(code) == 1 and len(tests) <= 1 and code[0].name.lower().endswith(".py"):
        name = module_name_from(code[0].name)
        test_code = decode(tests[0].getvalue()) if tests else ""
        return Selection(Problem(name, "", decode(code[0].getvalue()), "", test_code), name)
    try:
        project = build_project(
            [(f.name, f.getvalue()) for f in code], [(f.name, f.getvalue()) for f in tests]
        )
    except ProjectError as error:
        st.error(str(error))
        return empty
    if not project.code_paths:
        st.error("Yüklenen dosyalarda test edilecek Python kodu bulunamadı.")
        return empty
    st.caption(
        f"{len(project.code_paths)} kod dosyası, {len(project.test_paths)} test dosyası bulundu."
    )
    path = st.selectbox("İncelenecek dosya", project.code_paths, key="project_file")
    problem = Problem(path, "", project.files[path])
    return Selection(problem, project.module_name(path), project)


def analysis_page() -> None:
    st.title("Kod analizi ve test üretimi")
    selection = _select_problem()
    problem = selection.problem
    if not problem.source.strip():
        st.info("Başlamak için bir Python dosyası yükleyin veya kod girin.")
        return
    try:
        ast.parse(problem.source)
    except (SyntaxError, ValueError) as error:
        st.error("Kod derlenemedi. Sözdizimini düzeltip yeniden deneyin.")
        st.code(f"{type(error).__name__}: {error}", language="text")
        st.code(problem.source, line_numbers=True)
        if selection.project:  # the other files can still be tested
            _test_section(selection)
        return

    code_tab, graph_tab, metric_tab, test_tab = st.tabs(
        ["Kod", "Graf", "Metrikler", "RL ile test ve coverage"]
    )
    with code_tab:
        _code_section(problem)
    with graph_tab:
        _graph_section(problem.source)
    with metric_tab:
        _metric_section(problem.source)
    with test_tab:
        _test_section(selection)


def _code_section(problem: Problem) -> None:
    st.code(problem.source, line_numbers=True)
    if problem.test_code:
        with st.expander("Test kodu"):
            st.code(problem.test_code, line_numbers=True)


def _graph_section(source: str) -> None:
    kind = st.radio(
        "Graf türü", ["Çağrı grafı", "Kontrol akış grafı"], horizontal=True, key="graph_kind"
    )
    if kind == "Çağrı grafı":
        graph = build_call_graph(source)
        st.caption("Düğümler fonksiyonları, oklar çağrıları gösterir. Düğümler sürüklenebilir.")
    else:
        graph = build_control_flow_graph(source)
        st.caption("Düğümler kod satırlarını, oklar olası geçişleri gösterir.")
    if graph.number_of_nodes():
        show = ui.show_graph if kind == "Çağrı grafı" else ui.show_flow_graph
        show(graph)
        st.caption(f"{graph.number_of_nodes()} düğüm, {graph.number_of_edges()} kenar")
    else:
        st.info("Bu kodda gösterilecek bir fonksiyon veya çağrı yok.")


def _metric_section(source: str) -> None:
    metrics = compute_metrics(source)
    table = pd.DataFrame({"Metrik": metrics.keys(), "Değer": [f"{v:g}" for v in metrics.values()]})
    st.dataframe(table, hide_index=True, width="stretch", height=35 * (len(table) + 1) + 3)


def _test_section(selection: Selection) -> None:
    problem, project = selection.problem, selection.project
    left, middle, right = st.columns(3)
    budget = left.slider("Fonksiyon başına deneme", 10, 300, 80, 10, key="budget")
    mutants = middle.slider("En fazla mutant", 5, 100, 30, 5, key="mutants")
    seed = right.number_input("Rastgelelik tohumu", 0, 9999, 42, key="seed")
    # Choosing another file of the same project keeps the results.
    content = project or (problem.task_id, problem.source, problem.test_code)
    key = (content, budget, mutants, seed)
    if st.button("Testleri üret ve ölç", type="primary", key="run"):
        with st.spinner("RL ajanı test üretiyor..."):
            options = {"budget": budget, "max_mutants": mutants, "seed": int(seed)}
            if project:
                result = _run_project(project, options)
            else:
                result = AnalysisService().analyze(
                    problem, Policy.Q_LEARNING, selection.module_name, **options
                )
        st.session_state["analysis"] = (key, result)
    stored = st.session_state.get("analysis")
    if stored and stored[0] == key:
        if project:
            _show_project(project, stored[1])
            st.header(problem.task_id)
            _show_result(problem, stored[1][problem.task_id])
        else:
            _show_result(problem, stored[1])


def _run_project(project: Project, options: dict) -> dict[str, AnalysisResult]:
    bar = st.progress(0.0)

    def update(done: int, total: int, path: str) -> None:
        bar.progress(done / total, f"{done} / {total} dosya: {path}")

    results = AnalysisService().analyze_project(project, progress=update, **options)
    bar.empty()
    return results


def _show_project(project: Project, results: dict[str, AnalysisResult]) -> None:
    """Totals of the whole project and one row per file."""
    missing = {path: unmeasured(project.files[path]) for path in results}
    if any(result.user for result in results.values()):
        st.subheader("Proje toplamı: yüklenen testler")
        suites = [result.user or missing[path] for path, result in results.items()]
        ui.show_suite(merge_suites(suites, same_tests=True))
    st.subheader("Proje toplamı: RL ajanının ürettiği testler")
    suites = [
        result.generated if result.generated.coverage.total_lines else missing[path]
        for path, result in results.items()
    ]
    ui.show_suite(merge_suites(suites, same_tests=False))
    st.subheader("Dosya bazında sonuçlar")
    st.dataframe(ui.project_table(results), hide_index=True, width="stretch")
    st.caption(
        "Çalıştırılamayan dosyaların satırları toplamda kapsanmamış sayılır. "
        "Derlenemeyen dosyalar toplama girmez."
    )


def _show_result(problem: Problem, result) -> None:
    if result.user:
        st.subheader("Veri setinin testleri" if problem.dataset else "Yüklenen testler")
        ui.show_suite(result.user)
        with st.expander("Bu testlerin kapsadığı satırlar"):
            ui.show_source_coverage(problem.source, result.user.coverage)
    if not ui.show_status(result):
        return
    st.subheader("RL ajanının ürettiği testler")
    ui.show_suite(result.generated)
    ui.show_source_coverage(problem.source, result.generated.coverage)
    _show_estimates(problem.source, result.generated.test_count)

    st.subheader("Test case listesi")
    st.dataframe(ui.tests_table(result), hide_index=True, width="stretch")
    st.download_button("Testleri indir (.py)", result.test_file, "test_generated.py")
    with st.expander("Üretilen test dosyası"):
        st.code(result.test_file)

    st.subheader("Ajanın davranışı")
    left, right = st.columns(2)
    left.plotly_chart(
        ui.line_chart({"Coverage": result.coverage_curve}, "Deneme", "Satır ve dal coverage (%)")
    )
    counts = result.action_counts
    right.plotly_chart(ui.bar_chart(list(counts), list(counts.values()), "Seçilme sayısı"))


def _show_estimates(source: str, generated: int) -> None:
    estimate = estimate_quality(source)
    st.subheader("Kod temelli tahminler")
    columns = st.columns(3)
    columns[0].metric(
        "Tahmini hata sayısı", estimate["estimated_defects"], help="Halstead: B = V / 3000"
    )
    columns[1].metric(
        "Optimum test tahmini",
        estimate["optimal_tests"],
        help="McCabe: doğrusal bağımsız yol sayısı",
    )
    columns[2].metric("Ajanın seçtiği test", generated)


def batch_page() -> None:
    st.title("Toplu test")
    st.caption(
        "Her program ayrı bir süreçte çalışır. Docker kümeleri için Docker Desktop açık olmalı "
        "ve proje imajları indirilmiş olmalıdır."
    )
    roles = pd.DataFrame(
        [
            {"Veri seti": name, "Program": len(_load_dataset(name)), "Kullanım amacı": role}
            for name, role in DATASET_ROLES.items()
        ]
    )
    st.dataframe(roles, hide_index=True, width="stretch")
    chosen = st.multiselect(
        "Test edilecek veri setleri", list(DATASET_ROLES), [HUMANEVAL], key="batch_datasets"
    )
    limit = st.number_input("Veri seti başına program (0 = tümü)", 0, 500, 20, key="batch_limit")
    if st.button("Toplu testi başlat", type="primary", disabled=not chosen, key="batch_run"):
        if any("Docker" in name for name in chosen) and not is_docker_running():
            st.error(ui.STATUS_MESSAGES[Status.NO_DOCKER])
        else:
            st.session_state["batch"] = _run_batch(chosen, int(limit))
    if "batch" in st.session_state:
        _show_batch(*st.session_state["batch"])
    _show_stored_experiment()


@st.cache_data
def _read_summary(path: str, _modified: float) -> pd.DataFrame:
    return pd.read_excel(path, sheet_name="Ozet")


def _show_stored_experiment() -> None:
    """Results of the complete experiment, which takes hours to repeat."""
    path = Settings().report_dir / FULL_EXPERIMENT
    if not path.exists():
        return
    st.subheader("Tam deney sonuçları")
    st.dataframe(_read_summary(str(path), path.stat().st_mtime), hide_index=True, width="stretch")
    st.download_button("Tam deneyin Excel raporunu indir", path.read_bytes(), path.name)


def _run_batch(chosen: list[str], limit: int) -> tuple:
    tables = {}
    bar = st.progress(0.0)
    for name in chosen:
        problems = _load_dataset(name)[: limit or None]

        def update(done: int, total: int, _task: str, name: str = name) -> None:
            bar.progress(done / total, f"{name}: {done} / {total}")

        tables[name] = BatchService().run(problems, progress=update)
    bar.empty()
    return tables, save_report(tables)


def _show_batch(tables: dict, path) -> None:
    summary = pd.DataFrame([summarize(table, name) for name, table in tables.items()])
    st.subheader("Veri seti özeti")
    st.dataframe(summary, hide_index=True, width="stretch")
    st.download_button("Excel raporunu indir", path.read_bytes(), path.name)
    st.subheader("Program bazında sonuçlar")
    for tab, (_, table) in zip(st.tabs(list(tables)), tables.items(), strict=True):
        with tab:
            st.dataframe(table.rename(columns=COLUMNS).round(2), hide_index=True, width="stretch")


def model_page() -> None:
    st.title("RL modeli")
    model = ModelStore().load()
    if not model["history"]:
        st.warning("Eğitilmiş model bulunamadı. `python scripts/train.py` komutunu çalıştırın.")
        return
    st.markdown(
        "**Durum:** coverage seviyesi, kaç denemedir ilerleme olmadığı, parametre türü, "
        "son denemenin sonucu, kodda sabit ve örnek çağrı olup olmadığı  \n"
        "**Eylem:** 12 girdi üretme stratejisi (rastgele, sınır değer, sabit, boş, büyük, "
        "yanlış tür, mutasyon, çaprazlama, tür değiştirme, sahte nesne, docstring örneği, "
        "eksik dala yönelme)  \n"
        "**Ödül:** yeni satır ve dallar için artı, boşa giden deneme ve tekrar için eksi"
    )
    st.subheader("Eğitim")
    st.caption(f"Yalnızca {model['training_dataset']} kullanıldı.")
    rewards = [record["reward"] for record in model["history"]]
    st.plotly_chart(ui.line_chart({"Ödül": rewards}, "Epoch", "Ortalama ödül"))
    st.subheader("Karşılaştırma")
    st.caption(
        f"{model['comparison_dataset']}: eğitimde görülmeyen programlar, 3 farklı tohum, "
        "bütün yöntemler için aynı deneme bütçesi"
    )
    st.plotly_chart(
        ui.line_chart(model["comparison"], "Deneme", "Ortalama satır ve dal coverage (%)")
    )
