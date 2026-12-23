# RL Test Üretici

Python kodunu analiz eden, pekiştirmeli öğrenme (Q-Learning) ile pytest testleri üreten ve testlerin kalitesini ölçen uygulama. LLM kullanılmaz.

## Çalıştırma

| Dosya | İşlev |
|---|---|
| `kur.bat` | Sanal ortamı ve kütüphaneleri kurar (ilk kullanımda bir kez) |
| `baslat.bat` | Ana uygulamayı tarayıcıda açar |
| `amiral_batti.bat` | Sunucuyu ve iki oyuncu penceresini açar |
| `labirent_fare.bat` | Labirent ve Fare oyununu açar |
| `testleri_calistir.bat` | Bütün testleri çalıştırır, `reports/junit.xml` oluşturur |
| `snake_oyun.bat` | Verilen Snake Game'i açar |
| `snake_testleri.bat` | Snake Game'in 6 beyaz kutu testini çalıştırır |

Gereksinim: Windows 10/11 ve Python 3.12. Docker yalnızca TestGenEval'in tam deneyi için gerekir.

## Özellikler

| Madde | Karşılığı |
|---|---|
| US-1 Graf | Çağrı grafı ve kontrol akış grafı |
| US-2 Metrik | radon ile 17 metrik |
| US-3 RL ve coverage | Yüklenen kod ve testin coverage oranı, RL ile üretilen testler. Tek dosya, birden çok `.py` veya projenin `.zip` hali yüklenebilir |
| US-4 Gösterim | Cover rate, dal coverage, test sayısı, renkli kaynak kod |
| US-5 | Mutation Score, Test Execution Time, Compilation Rate |
| US-6 | Dört veri setinin toplu testi ve Excel raporu |
| Opsiyonel | Tahmini hata (Halstead) ve optimum test sayısı (McCabe) |

## Görev takibi

Trello panosu: https://trello.com/b/emuhIVAc/rl-test-%C3%BCretici

Kaynak kod: https://github.com/Yasin-Dikbas/rl-test-uretici

## Mimari

```
app.py                    giriş noktası
src/rltest/
  ui/                     sunum katmanı (Streamlit)
  services/               iş akışları: analiz, toplu test, eğitim
  sandbox/                kullanıcı kodunu ayrı süreçte çalıştırma
  rl/                     Gymnasium ortamı, eylemler, Q-Learning ajanı
  core/                   graf, metrik, coverage, mutasyon, girdi üretimi
  data/                   veri seti erişimi
  domain/                 ortak veri nesneleri
games/battleship/         Amiral Battı (TCP socket)
games/maze_mouse/         Labirent ve Fare (Q-Learning)
snake_game/               verilen Snake Game (VB.NET) ve testleri
scripts/                  veri hazırlama, eğitim, toplu deney, belge üretimi
tests/                    pytest ve Selenium testleri
```

Kullanılan kalıplar: Singleton (`Settings`), Factory (`create_repository`, `create_agent`), Repository (`DatasetRepository`), Facade (`AnalysisService`), Strategy (`Action`).

## Deneyleri yeniden üretme

```
python scripts/prepare_datasets.py    # veri setlerini indirir ve hazırlar
python scripts/train.py               # ajanı TestGenEvalLite ile eğitir
python scripts/pull_testbeds.py [n]   # TestGenEval Docker imajlarını indirir; n verilirse en çok dosyası olan n imaj
python scripts/run_docker_batch.py    # imajı inmiş TestGenEval dosyalarını Docker içinde test eder
python scripts/stream_docker_batch.py 0.9  # eksik imajları indirir, test eder, siler (hedef oran)
python scripts/run_batch.py           # dört veri setini test eder, bütün sonuçları birleştirir
```

## Bilinen sınırlar

- Yüklenen proje en fazla 60 Python dosyası içerebilir ve yalnızca `requirements.txt` içindeki kütüphaneleri kullanabilir. Dosya başına en çok 40 fonksiyon (tek dosya yüklemede 12) denenir.
- TestGenEval iki biçimde kullanılır: bağımsız çalışabilen fonksiyonlar (Lite: 119, ana küme: 231) ve Docker içinde dosyaların tamamı (Lite: 160, ana küme: 1210). Disk sınırı nedeniyle en çok dosyası olan sürümlerin imajları indirildi; Docker deneyinde Lite'ın 160 dosyasının tamamı, ana kümenin 1047 dosyası (%87) test edildi. Kalan imajlar `scripts/stream_docker_batch.py` ile indirilip test edilir ve silinir. Ajan ilkinin Lite bölümüyle eğitilir.
- Docker deneyinde dosya başına en çok 40 fonksiyon denenir ve mutantlar yalnızca fonksiyon gövdelerinden seçilir.
- Üretilen testler regresyon testidir: beklenen değer, kodun o anki davranışıdır.
- Sandbox süreç ve süre yalıtımı sağlar, güvenlik yalıtımı sağlamaz. Güvenilmeyen kod yüklenmemelidir.
