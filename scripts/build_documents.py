"""Builds the Word documents in ``docs/``; test results come from ``reports/junit.xml``.

Usage: python -m pytest --junitxml=reports/junit.xml && python scripts/build_documents.py
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ElementTree
from datetime import date
from pathlib import Path

import pandas as pd
from docx import Document
from docx.shared import Cm, Pt

from rltest.config import PROJECT_ROOT, Settings

DOCS = PROJECT_ROOT / "docs"
IMAGES = DOCS / "images"
CUSTOMER = "Emin Borandağ"
TASK_BOARD = "https://trello.com/b/emuhIVAc/rl-test-%C3%BCretici"
REPOSITORY = "https://github.com/Yasin-Dikbas/rl-test-uretici"
TEAM = (("Yasin Dikbaş", "242802021"), ("Tuncay Per", "242802049"))
DELIVERY = "24 Aralık 2026"

REQUIREMENTS = [
    (
        "FG-01",
        "Veri setinden seçilen, yüklenen veya yapıştırılan Python kodu graf olarak gösterilir.",
    ),
    ("FG-02", "Kod için en az 10 yazılım metriği hesaplanır."),
    (
        "FG-03",
        "Tek dosya veya çok dosyalı proje, test koduyla birlikte çalıştırılır ve coverage oranı "
        "hesaplanır.",
    ),
    ("FG-04", "Pekiştirmeli öğrenme ajanı coverage oranını artıran test case'ler üretir."),
    ("FG-05", "Coverage oranı, test sayısı ve kapsanan satırlar gösterilir."),
    ("FG-06", "Mutation Score, test çalışma süresi ve Compilation Rate gösterilir."),
    ("FG-07", "Dört veri seti toplu olarak test edilir, sonuçlar veri seti bazında raporlanır."),
    ("FG-08", "Kod metriklerinden tahmini hata ve optimum test sayısı hesaplanır (opsiyonel)."),
]
QUALITY_REQUIREMENTS = [
    (
        "KG-01",
        "Test edilen kod ayrı bir süreçte, süre sınırıyla çalışır; hatası uygulamayı durdurmaz.",
    ),
    ("KG-02", "Aynı kod, ayar ve tohum ile aynı testler üretilir."),
    ("KG-03", "Uygulama internet bağlantısı olmadan çalışır."),
    ("KG-04", "Test üretiminde büyük dil modeli (LLM) kullanılmaz."),
    ("KG-05", "Uygulama yalnızca yerel bilgisayardan erişilebilir."),
]

# id, title, precondition, steps, expected result, automated tests that prove it
TEST_CASES = [
    ("TC-01", "Çağrı grafı gösterimi", "Uygulama açık",
     "1. HumanEval/0 seçilir\n2. Graf sekmesi açılır", "Fonksiyon ve çağrı düğümleri görünür",
     ["test_call_graph_links_callers_and_callees", "test_graph_and_metrics_are_shown"]),
    ("TC-02", "En az 10 metrik üretimi", "Uygulama açık",
     "1. Bir program seçilir\n2. Metrikler sekmesi açılır", "En az 10 metrik listelenir",
     ["test_metrics_include_at_least_ten_values"]),
    ("TC-03", "Yüklenen kod ve testin coverage oranı", "grade.py ve test_grade.py hazır",
     "1. Dosya yükle seçilir\n2. İki dosya yüklenir\n3. Testleri üret ve ölç düğmesine basılır",
     "Yüklenen testlerin coverage oranı ve eksik satırları gösterilir",
     ["test_user_suite_is_measured", "test_uploaded_code_and_tests_are_measured"]),
    ("TC-04", "RL ile tam coverage", "Eğitilmiş model var",
     "1. Üç dallı bir fonksiyon girilir\n2. Test üretimi başlatılır",
     "Satır ve dal coverage %100 olur, bütün testler geçer",
     ["test_agent_reaches_full_coverage", "test_pasted_code_is_analysed"]),
    ("TC-05", "Coverage ölçümünün doğruluğu", "coverage.py kurulu",
     "1. Aynı testler programın ölçücüsü ve coverage.py ile çalıştırılır",
     "Kaçırılan satırlar iki araçta aynıdır", ["test_line_rate_matches_coverage_py"]),
    ("TC-06", "Hatalı koda dayanıklılık", "Uygulama açık",
     "1. Sözdizimi hatalı, boş veya eksik kütüphaneli kod girilir",
     "Açıklayıcı mesaj gösterilir, uygulama çalışmaya devam eder",
     ["test_invalid_code_shows_message_instead_of_crash", "test_bad_programs_are_reported"]),
    ("TC-07", "Sonsuz döngü ve donan kod", "Uygulama açık",
     "1. Sonsuz döngü veya uzun bekleme içeren kod çalıştırılır",
     "Kod süre sınırında durdurulur",
     ["test_difficult_programs_are_survived", "test_blocking_native_call_hits_timeout"]),
    ("TC-08", "Toplu test ve Excel raporu", "Veri setleri data klasöründe",
     "1. Toplu test sayfası açılır\n2. Veri seti seçilip test başlatılır",
     "Veri seti özeti ve Excel raporu oluşur",
     ["test_batch_can_be_started", "test_batch_reports_failures_and_successes"]),
    ("TC-09", "Veri sızıntısı kontrolü", "Veri setleri hazır",
     "1. Eğitim ve ana deney kümeleri karşılaştırılır", "Ortak program bulunmaz",
     ["test_training_and_experiment_data_do_not_overlap"]),
    ("TC-10", "Q-Learning güncellemesi", "Yok",
     "1. Bilinen ödülle iki öğrenme adımı yapılır", "Değerler Bellman denklemine uyar",
     ["test_q_update_follows_bellman_equation"]),
    ("TC-11", "Çok dosyalı proje", "docs/ornek/magaza_projesi.zip hazır",
     "1. Dosya yükle seçilir\n2. Zip dosyası yüklenir\n3. Testleri üret ve ölç düğmesine basılır",
     "Birbirini import eden dosyalar birlikte çalışır, sonuç proje toplamı ve dosya bazında "
     "gösterilir",
     ["test_project_files_import_each_other", "test_coverage_of_project_matches_coverage_py",
      "test_uploaded_project_is_measured"]),
    ("TC-12", "Docker kapalıyken çalışma", "Docker Desktop kapalı",
     "1. Docker kümesi seçilir\n2. Toplu test başlatılır",
     "Docker'ın kapalı olduğu açıklanır, uygulama çalışmaya devam eder",
     ["test_docker_problems_are_distinguished", "test_batch_with_closed_docker_is_not_started"]),
]  # fmt: skip
BATTLESHIP_CASES = [
    ("AB-01", "Gemi batırma", "Tahtada Hücumbot var", "1. Geminin iki karesine atış yapılır",
     "Önce isabet, sonra battı sonucu döner", ["test_ship_is_sunk_after_all_cells_are_hit"]),
    ("AB-02", "Geçersiz yerleştirme", "Boş tahta", "1. Gemi tahta dışına yerleştirilir",
     "Hamle reddedilir", ["test_ship_must_stay_on_board"]),
    ("AB-03", "Ağ üzerinden tam oyun", "Sunucu açık",
     "1. İki oyuncu bağlanır\n2. Filolar gönderilir\n3. Oyun bitene kadar atış yapılır",
     "Kazanan iki tarafa bildirilir, yeni oyun açılabilir",
     ["test_full_network_game_and_rematch"]),
    ("AB-04", "Kural dışı mesajlar", "Sunucu açık", "1. Sıra dışı atış ve bozuk mesaj gönderilir",
     "Sunucu hata mesajı döndürür, oyun sürer", ["test_server_rejects_cheating_and_garbage"]),
    ("AB-05", "Bağlantı kopması", "Oyun başladı", "1. Oyunculardan biri ayrılır",
     "Diğer oyuncu bilgilendirilir", ["test_opponent_disconnect_is_reported"]),
]  # fmt: skip
MAZE_CASES = [
    ("LF-01", "En kısa yolun öğrenilmesi", "5 farklı labirent", "1. Fare 400 bölüm eğitilir",
     "Öğrenilen yol, BFS ile bulunan en kısa yol kadardır",
     ["test_mouse_learns_the_shortest_path"]),
    ("LF-02", "Duvar cezası", "Fare başlangıçta", "1. Duvara doğru hareket edilir",
     "Fare yerinde kalır, -5 ödül alır", ["test_walls_block_and_are_punished"]),
    ("LF-03", "Geçersiz labirent boyutu", "Yok", "1. Çift veya çok küçük boyut istenir",
     "Hata üretilir", ["test_invalid_maze_size"]),
    ("LF-04", "Klavye komutları", "Oyun penceresi açık", "1. Bütün tuşlara sırayla basılır",
     "Pencere hatasız çalışır", ["test_maze_window_survives_every_key"]),
]  # fmt: skip


class TestResults:
    """Looks up the outcome of automated tests in a JUnit report."""

    __test__ = False

    def __init__(self, path: Path) -> None:
        self._outcomes: dict[str, list[str]] = {}
        for case in ElementTree.parse(path).iter("testcase"):
            name = case.get("name", "").partition("[")[0]
            failed = any(child.tag in ("failure", "error") for child in case)
            skipped = case.find("skipped") is not None
            outcome = "failed" if failed else "skipped" if skipped else "passed"
            self._outcomes.setdefault(name, []).append(outcome)

    @property
    def totals(self) -> dict[str, int]:
        outcomes = [o for values in self._outcomes.values() for o in values]
        return {kind: outcomes.count(kind) for kind in ("passed", "failed", "skipped")}

    def describe(self, names: list[str]) -> tuple[str, str]:
        """Return (actual result, verdict); unknown tests are an error."""
        outcomes = [outcome for name in names for outcome in self._outcomes[name]]
        passed = outcomes.count("passed")
        text = f"{len(outcomes)} otomatik kontrolden {passed} tanesi geçti"
        return text, "Geçti" if passed == len(outcomes) else "Kaldı"


class DocumentBuilder:
    """Small layer over python-docx with one consistent style."""

    def __init__(self, title: str, subtitle: str) -> None:
        self._document = Document()
        section = self._document.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin = section.right_margin = Cm(2.2)
        self._document.styles["Normal"].font.name = "Calibri"
        self._document.styles["Normal"].font.size = Pt(11)
        self._document.add_heading(title, 0)
        self._document.add_paragraph(subtitle)

    def heading(self, text: str, level: int = 1) -> None:
        self._document.add_heading(text, level)

    def text(self, text: str) -> None:
        self._document.add_paragraph(text)

    def items(self, values: list[str], numbered: bool = False) -> None:
        for value in values:
            self._document.add_paragraph(value, "List Number" if numbered else "List Bullet")

    def table(self, header: list[str], rows: list, widths: list[float] | None = None) -> None:
        table = self._document.add_table(rows=1, cols=len(header), style="Light Grid Accent 1")
        for cell, value in zip(table.rows[0].cells, header, strict=True):
            cell.text = value
        for row in rows:
            for cell, value in zip(table.add_row().cells, row, strict=True):
                cell.text = str(value)
        for row in table.rows if widths else []:
            for cell, width in zip(row.cells, widths, strict=True):
                cell.width = Cm(width)
        self._document.add_paragraph()

    def image(self, name: str, caption: str) -> None:
        self._document.add_picture(str(IMAGES / name), width=Cm(16))
        self._document.add_paragraph(caption)

    def test_cases(self, cases: list[tuple], results: TestResults) -> None:
        """One two-column table per test case, as usual in a test document."""
        for identifier, title, precondition, steps, expected, names in cases:
            actual, verdict = results.describe(names)
            self.heading(f"{identifier}: {title}", 2)
            rows = [
                ("Ön koşul", precondition),
                ("Adımlar", steps),
                ("Beklenen sonuç", expected),
                ("Gerçekleşen sonuç", actual),
                ("Durum", verdict),
                ("Otomatik test", "\n".join(names)),
            ]
            self.table(["Alan", "Açıklama"], rows, [4, 12.5])

    def save(self, name: str) -> None:
        self._document.save(DOCS / name)
        print(name)


def experiment_summary() -> pd.DataFrame:
    return pd.read_excel(Settings().report_dir / "tam_deney.xlsx", sheet_name="Ozet")


def docker_files(name: str) -> int:
    """Number of files of a Docker data set that took part in the experiment."""
    summary = experiment_summary()
    return int(summary.loc[summary["Veri Seti"] == name, "Program"].iloc[0])


def build_contract() -> None:
    doc = DocumentBuilder(
        "Yazılım Şartnamesi ve Sözleşmesi", "Pekiştirmeli Öğrenme ile Otomatik Test Case Hazırlama"
    )
    doc.heading("1. Taraflar")
    doc.table(
        ["Taraf", "Ad Soyad", "Öğrenci No / Görev"],
        [
            ("Müşteri", CUSTOMER, "Dersin öğretmeni"),
            *(("Yüklenici", name, number) for name, number in TEAM),
        ],
    )
    doc.heading("2. Konu ve kapsam")
    doc.text(
        "Sözleşmenin konusu, Python programları için pekiştirmeli öğrenme ile test case üreten, "
        "coverage ve mutation score ölçen bir yazılımın geliştirilmesi, testi ve teslimidir."
    )
    doc.heading("3. Yüklenicinin yükümlülükleri")
    doc.items(
        [
            "Yazılımı Ek-1'deki gereksinimlere uygun geliştirmek",
            "Kaynak kodu, test dokümanını ve kullanım kılavuzunu teslim etmek",
            "Kabul testlerinde bulunan hataları gidermek",
        ]
    )
    doc.heading("4. Müşterinin yükümlülükleri")
    doc.items(["Veri setlerini ve kabul ölçütlerini bildirmek", "Kabul testlerini yapmak"])
    doc.heading("5. Teslim ve gecikme")
    doc.text(
        "Teslim tarihi: " + DELIVERY + "\n"
        "Geç teslimde proje notlandırma belgesindeki not düşüşü uygulanır."
    )
    doc.heading("6. Kabul")
    doc.text(
        "Kabul, Ek-2'deki ölçütlere göre yapılır. Bulunan her hata için 3 puan, programı çökerten "
        "her hata için 10 puan düşülür."
    )
    doc.heading("7. Fikri haklar ve gizlilik")
    doc.text(
        "Üçüncü taraf kütüphaneler ve veri setleri kendi lisanslarına tabidir. Yazılım kullanıcı "
        "kodunu dışarıya göndermez."
    )
    doc.heading("8. İmzalar")
    doc.table(
        ["Taraf", "Ad Soyad", "Tarih", "İmza"],
        [("Müşteri", CUSTOMER, "", ""), *(("Yüklenici", name, "", "") for name, _ in TEAM)],
    )
    doc.heading("Ek-1: Gereksinimler")
    doc.table(["No", "Fonksiyonel gereksinim"], REQUIREMENTS, [2.5, 14])
    doc.table(["No", "Kalite gereksinimi"], QUALITY_REQUIREMENTS, [2.5, 14])
    doc.heading("Ek-2: Kabul ölçütleri")
    doc.table(
        ["Gereksinim", "Ölçüt", "Test case"],
        [
            ("FG-01", "Graf görüntülenir", "TC-01"),
            ("FG-02", "En az 10 metrik vardır", "TC-02"),
            ("FG-03", "Coverage, coverage.py ile aynı satırları bulur", "TC-03, TC-05, TC-11"),
            ("FG-04, FG-05, FG-06", "Testler üretilir ve değerler gösterilir", "TC-04, TC-10"),
            ("FG-07", "Excel raporu oluşur, veri sızıntısı yoktur", "TC-08, TC-09"),
            ("KG-01", "Hatalı kod uygulamayı durdurmaz", "TC-06, TC-07, TC-12"),
        ],
    )
    doc.heading("Ek-3: Teknik şartname")
    doc.table(
        ["Katman", "Sorumluluk", "Teknoloji"],
        [
            ("ui", "Arayüz", "Streamlit, Plotly, pyvis"),
            ("services", "Analiz, toplu test, eğitim", "pandas, openpyxl"),
            ("sandbox", "Kodu ayrı süreçte çalıştırma", "subprocess, pytest"),
            ("rl", "Ortam ve Q-Learning ajanı", "Gymnasium"),
            ("core", "Graf, metrik, coverage, mutasyon", "ast, radon, networkx"),
            ("data", "Veri setlerine erişim", "openpyxl, JSONL"),
            ("domain", "Ortak veri nesneleri", "dataclasses"),
        ],
    )
    doc.text("Çalışma ortamı: Windows 10/11, Python 3.12, güncel bir web tarayıcısı")
    doc.text(f"Kaynak kod deposu: {REPOSITORY}")
    doc.save("1_Yazilim_Sartnamesi.docx")


def build_test_document(results: TestResults) -> None:
    doc = DocumentBuilder("Yazılım Test Dokümanı (STD)", f"Sürüm 1.0, {date.today():%d.%m.%Y}")
    doc.heading("1. Amaç ve kapsam")
    doc.text(
        "Bu doküman, RL Test Üretici yazılımının gereksinimlerini doğrulayan test case'leri ve "
        "sonuçlarını içerir. Gerçekleşen sonuçlar reports/junit.xml dosyasından alınır."
    )
    doc.heading("2. Test ortamı ve yaklaşım")
    doc.items(
        [
            "Windows 11, Python 3.12, Microsoft Edge",
            "White box: pytest ile çekirdek, RL ve sandbox testleri",
            "Arayüz: Streamlit AppTest ve Selenium ile gerçek tarayıcı testleri",
            "Doğrulama: coverage sonucunun coverage.py ile karşılaştırılması",
        ]
    )
    doc.text(f"Testler ve kaynak kod: {REPOSITORY}")
    doc.heading("3. Özet")
    totals = results.totals
    doc.table(
        ["Toplam", "Geçen", "Kalan", "Atlanan"],
        [(sum(totals.values()), totals["passed"], totals["failed"], totals["skipped"])],
    )
    doc.heading("4. Test case'ler")
    doc.test_cases(TEST_CASES, results)
    doc.save("2_STD_Test_Dokumani.docx")


def build_report() -> None:
    model = json.loads(Settings().model_path.read_text(encoding="utf-8"))
    doc = DocumentBuilder("Proje Raporu", "Pekiştirmeli Öğrenme ile Otomatik Test Case Hazırlama")
    doc.heading("1. Yöntem")
    doc.text(
        "Her fonksiyon için bir bölüm (episode) oynanır. Ajan her adımda bir girdi üretme "
        "stratejisi seçer, girdi fonksiyonda çalıştırılır ve yeni kapsanan satır ve dallara göre "
        "ödül verilir."
    )
    doc.table(
        ["Öğe", "Tanım"],
        [
            (
                "Durum",
                "Coverage seviyesi, ilerlemesiz deneme sayısı, parametre türü, son denemenin "
                "sonucu, kodda sabit olup olmadığı, docstring içinde örnek çağrı olup olmadığı",
            ),
            (
                "Eylem",
                "Rastgele, sınır değer, koddaki sabitler, boş, büyük, yanlış tür, başarılı girdiyi "
                "değiştirme, başarılı girdileri çaprazlama, parametre türünü değiştirme, "
                "sahte nesne, docstring örneği, tek sonucu görülmüş koşula ulaşan "
                "girdiyi değiştirme",
            ),
            (
                "Ödül",
                "Yeni kapsama: +1 ve kalan hedeflerden kapsanan oran x 4. Her deneme: -0,1. "
                "Tekrar: -0,3. Süre aşımı: -0,5. Tam kapsama: +2",
            ),
            ("Öğrenme", "Q(s,a) = Q(s,a) + 0,05 x (r + 0,5 x maks Q(s',a') - Q(s,a))"),
        ],
        [3, 13.5],
    )
    doc.heading("2. Ölçümler")
    doc.items(
        [
            "Coverage: sys.settrace ile yazılan özgün ölçücü satırları ve dalları izler.",
            "Mutation Score: koda küçük hatalar eklenir, testlerin yakaladığı oran bulunur.",
            "Compilation Rate: tek programda derlenen test oranıdır. Toplu testte derlenemeyen "
            "programlar da 0 olarak ortalamaya girer.",
            "Beklenen değerler programın gözlenen davranışıdır; testler regresyon testidir.",
        ]
    )
    doc.heading("3. Veri setleri ve veri sızıntısı")
    doc.items(
        [
            "TestGenEvalLite: eğitim ve ödül ayarı",
            "TestGenEval: ana deney; bağımsız çalışabilen fonksiyonlar, Lite ile ortak dosya "
            "ve fonksiyonlar çıkarıldı",
            "TestGenEval (Docker): her dosya kendi projesinin yayımlanmış Docker imajında "
            f"çalışır. Test edilen dosya: {docker_files('TestGenEval (Docker)')} / 1210 "
            f"(Lite: {docker_files('TestGenEvalLite (Docker)')} / 160). Lite dosyaları hariç "
            "sonuç ayrıca verilir",
            "HumanEval ve 67_Python_Code_Small: bağımsız dış test",
        ]
    )
    doc.text(
        "Docker imajları proje sürümü başına 1,5-10 GB'tır; 262 imajın tamamı yaklaşık 300 GB "
        "tutar. Disk ve süre sınırı nedeniyle en çok dosyası olan sürümlerin imajları indirildi, "
        "geri kalan dosyalar deneye girmedi. Docker deneyinde coverage, dosyanın içe "
        "aktarılmasıyla çalışan satırları da içerir. "
        "Dosya başına en çok 40 fonksiyon denenir ve mutantlar yalnızca fonksiyon gövdelerinden "
        "seçilir. Ölçüm bu çalışmanın kendi ölçücüsüyle yapıldığından sonuçlar yayınlanmış "
        "TestGenEval sonuçlarıyla doğrudan karşılaştırılamaz."
    )
    doc.heading("4. Toplu test sonuçları")
    results = experiment_summary()
    in_docker = results["Veri Seti"].str.contains("Docker")
    for part in (results[~in_docker], results[in_docker]):
        summary = part.T.reset_index()
        doc.table([str(v) for v in summary.iloc[0]], summary.iloc[1:].values.tolist())
        doc.text("")
    doc.heading("5. RL katkısı")
    doc.text("Eğitimde görülmeyen TestGenEval programlarında, aynı deneme bütçesiyle:")
    steps = (5, 10, 20, 40, model["budget"])
    doc.table(
        ["Yöntem", *(f"{step} deneme" for step in steps)],
        [
            (label, *(model["comparison"][name][step - 1] for step in steps))
            for label, name in (
                ("RL (Q-Learning)", "q_learning"),
                ("Eğitimsiz eylem seçimi", "uniform"),
                ("Rastgele test", "random_input"),
            )
        ],
    )
    doc.text(
        "Değerler ortalama satır ve dal coverage yüzdesidir. Öğrenmenin katkısı hızdır: RL ilk "
        "denemelerde belirgin biçimde öndedir. Deneme hakkı arttıkça eğitimsiz eylem seçimi "
        "RL'e yetişir. Rastgele teste göre sondaki fark eylem kümesinden gelir."
    )
    doc.heading("6. Ekran görüntüleri")
    for name, caption in (
        ("graph.png", "Çağrı grafı"),
        ("flow.png", "Kontrol akış grafı"),
        ("metrics.png", "Kod metrikleri"),
        ("upload.png", "Yüklenen kod ve testin sonucu"),
        ("project.png", "Çok dosyalı projenin sonucu"),
        ("model.png", "Eğitim ve karşılaştırma"),
        ("sonarqube.png", "SonarQube analiz sonucu"),
    ):
        doc.image(name, caption)
    doc.text(
        "SonarQube'ün bir güvenlik uyarısı (python:S5443, /tmp/rltest klasörü) yanlış alarm olarak "
        "işaretlendi: klasör bilgisayarda değil, ağ erişimi olmayan tek kullanımlık Docker "
        "konteynerinin içindedir. Gerekçe SonarQube'de kayıtlıdır."
    )
    doc.heading("7. Görev takibi")
    doc.text(f"Görevler Trello panosunda izlenir: {TASK_BOARD}")
    doc.text(f"Kaynak kod deposu: {REPOSITORY}")
    doc.save("3_Proje_Raporu.docx")


def build_battleship_document(results: TestResults) -> None:
    doc = DocumentBuilder("Amiral Battı", "Socket programlama ile iki oyunculu oyun")
    doc.heading("1. Kurallar")
    doc.items(
        [
            "Tahta 10x10 karedir. Filo: Amiral 5, Kruvazör 4, Muhrip 3, Denizaltı 3, Hücumbot 2.",
            "Oyuncular sırayla ateş eder. Rakibin bütün gemilerini batıran kazanır.",
        ]
    )
    doc.heading("2. Mimari")
    doc.items(
        [
            "board.py: oyun kuralları",
            "protocol.py: TCP üzerinde satır bazlı JSON mesajları",
            "server.py: iki tahtayı da tutan ve hamleleri doğrulayan sunucu",
            "client.py: Tkinter arayüzü",
        ]
    )
    doc.table(
        ["Mesaj", "Yön", "İçerik"],
        [
            ("joined", "Sunucu > İstemci", "Oyuncu numarası"),
            ("fleet", "İstemci > Sunucu", "Gemi adı, satır, sütun, yön"),
            ("turn", "Sunucu > İstemci", "Sıradaki oyuncu"),
            ("fire", "İstemci > Sunucu", "Satır, sütun"),
            ("shot", "Sunucu > İstemci", "Sonuç ve batan geminin kareleri"),
            ("game_over", "Sunucu > İstemci", "Kazanan"),
            ("rematch / new_game", "İki yön", "Yeniden oynama"),
            ("error / opponent_left", "Sunucu > İstemci", "Hata veya ayrılma bilgisi"),
        ],
    )
    doc.heading("3. Kullanım")
    doc.items(
        [
            "amiral_batti.bat dosyasını çalıştırın: sunucu ve iki oyuncu penceresi açılır.",
            "İki pencerede de Bağlan düğmesine basın.",
            "Gemileri tıklayarak yerleştirin (sağ tık döndürür) ve Hazırım düğmesine basın.",
            "Başka bilgisayardan oynamak için sunucu kutusuna sunucunun IP adresini yazın.",
        ],
        numbered=True,
    )
    doc.image("battleship.png", "Oyun ekranı")
    doc.heading("4. Test case'ler")
    doc.test_cases(BATTLESHIP_CASES, results)
    doc.save("4_Amiral_Batti.docx")


def build_maze_document(results: TestResults) -> None:
    doc = DocumentBuilder("Labirent ve Fare", "Pekiştirmeli öğrenme ile 2D oyun")
    doc.heading("1. Problem tanımı")
    doc.text("Fare, haritayı bilmeden deneme yanılma ile peynire giden en kısa yolu öğrenir.")
    doc.table(
        ["Öğe", "Tanım"],
        [
            ("Durum", "Farenin bulunduğu kare"),
            ("Eylem", "Yukarı, aşağı, sol, sağ"),
            ("Ödül", "Peynir +100, duvar -5, her adım -1"),
            ("Parametreler", "alfa 0,3; gama 0,95; keşif oranı 1,0'dan 0,02'ye azalır"),
        ],
    )
    doc.heading("2. Mimari")
    doc.items(
        [
            "maze.py: labirent üretimi, hareket, ödül ve BFS ile en kısa yol",
            "agent.py: Q-Learning ajanı",
            "app.py: Pygame arayüzü",
        ]
    )
    doc.heading("3. Kullanım")
    doc.text("labirent_fare.bat dosyasını çalıştırın.")
    doc.table(
        ["Tuş", "İşlev"],
        [
            ("Boşluk", "Öğrenmeyi başlatır veya duraklatır"),
            ("Yukarı / Aşağı", "Hızı değiştirir"),
            ("T", "300 bölüm hızlı eğitir ve yolu gösterir"),
            ("G", "Öğrenilen yolu gösterir"),
            ("N / B / R", "Yeni labirent / boyut / öğrenmeyi sıfırlama"),
        ],
    )
    doc.image("maze.png", "300 bölüm sonunda öğrenilen yol")
    doc.heading("4. Test case'ler")
    doc.test_cases(MAZE_CASES, results)
    doc.save("5_Labirent_ve_Fare.docx")


SNAKE = PROJECT_ROOT / "snake_game"
# id, precondition, steps, cause of the failure (None when the case passes)
SNAKE_CASES = {
    "TC-S1": ("Oyun yeni açıldı", "1. Oyun açılır", None),
    "TC-S2": ("Oyun yeni açıldı", "1. d tuşuna basılır, bir adım beklenir\n2. s tuşuna basılır, "
              "bir adım beklenir", None),
    "TC-S3": ("Oyun yeni açıldı", "1. a tuşuna basılır\n2. Yılan sol duvara kadar ilerler", None),
    "TC-S4": ("Yılan sağa gidiyor, fare başın hemen önünde",
              "1. d tuşuna basılır\n2. Yılan fareyi yer",
              "lenght_Snake yeni parçayı (snake(lenght_of_Snake)) değil, bir öncekini "
              "(snake(lenght_of_Snake - 1)) forma ekliyor. Yeni parça hiç görünmüyor."),
    "TC-S5": ("Yılan duvara çarptı, You Lost mesajı kapatıldı",
              "1. w tuşuna basılır",
              "Form1_KeyPress her tuşta tm_SnakeMover.Start() çağırıyor; oyunun bittiğini "
              "tutan bir durum yok. Yılan alanın dışında hareket etmeye devam ediyor."),
    "TC-S6": ("Oyun yeni açıldı, Caps Lock açık", "1. D (büyük harf) tuşuna basılır",
              "Select Case yalnızca küçük harfleri (a, d, w, s) karşılaştırıyor."),
}


def build_snake_document() -> None:
    doc = DocumentBuilder("Snake Game", "Verilen VB.NET oyununun çalıştırılması ve test case'leri")
    doc.heading("1. Çalıştırma")
    doc.items(
        [
            "Oyunun kaynak kodu değiştirilmeden snake_game/orijinal klasöründedir.",
            "snake_oyun.bat oyunu, snake_testleri.bat testleri çalıştırır. İkisi de kodu "
            ".NET Framework 4'ün VB derleyicisiyle bellekte derler (calistir.ps1).",
            "Kontroller: a sol, d sağ, w yukarı, s aşağı. "
            "Kırmızı kare fare, beyaz kareler yılandır.",
        ]
    )
    doc.heading("2. Test yöntemi")
    doc.text(
        "Testler beyaz kutu testidir (snake_game/SnakeTests.vb). Her test yeni bir Form1 açar, "
        "tuş ve zamanlayıcı olaylarını yansıma (reflection) ile çağırır ve formun iç durumunu "
        "kontrol eder. \"You Lost\" mesaj kutuları Microsoft UI Automation ile okunup kapatılır. "
        "Her testin sonundaki ekran görüntüsü snake_game/ekran klasörüne kaydedilir."
    )
    rows = [line.split("\t") for line in
            (SNAKE / "build" / "sonuclar.txt").read_text(encoding="utf-8").splitlines()]
    doc.table(["Test", "Başlık", "Durum"], [(r[0], r[1], r[4]) for r in rows], [2.5, 11, 3])
    doc.heading("3. Test case'ler")
    for identifier, title, expected, actual, verdict in rows:
        precondition, steps, cause = SNAKE_CASES[identifier]
        doc.heading(f"{identifier}: {title}", 2)
        table = [
            ("Ön koşul", precondition),
            ("Adımlar", steps),
            ("Beklenen sonuç", expected),
            ("Gerçekleşen sonuç", actual),
            ("Durum", verdict),
        ]
        if cause:
            table.append(("Hatanın nedeni", cause))
        doc.table(["Alan", "Açıklama"], table, [4, 12.5])
        doc.image(SNAKE / "ekran" / f"{identifier}.png", f"{identifier} sonundaki ekran")
    doc.save("7_Snake_Game.docx")


def main() -> None:
    results = TestResults(Settings().report_dir / "junit.xml")
    build_contract()
    build_test_document(results)
    build_report()
    build_battleship_document(results)
    build_maze_document(results)
    build_snake_document()


if __name__ == "__main__":
    main()
