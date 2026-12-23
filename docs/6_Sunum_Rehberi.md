# Sunum rehberi

## Gösterim sırası (yaklaşık 10 dakika)

1. `baslat.bat` ile uygulamayı aç.
2. **Graf (US-1):** HumanEval'den bir program seç, çağrı grafını ve kontrol akış grafını göster.
3. **Metrikler (US-2):** 17 metriği göster.
4. **Yükleme (US-3, 4, 5):** Dosya yükle bölümünden `docs/ornek/hesap.py` ve `docs/ornek/test_hesap.py` dosyalarını yükle, testleri üret. Önce yüklenen testlerin eksik coverage oranını, sonra RL'in ulaştığı oranı göster.
   Sonra `docs/ornek/magaza_projesi.zip` dosyasını yükle: birbirini import eden 3 dosya ve testleri birlikte çalışır, sonuç proje toplamı ve dosya bazında görünür.
5. **Toplu test (US-6):** 20 programla canlı çalıştır. Tam sonuçlar için `reports/tam_deney.xlsx` dosyasını aç.
6. **RL modeli:** Eğitim ve karşılaştırma grafiklerini göster.
7. `testleri_calistir.bat`, SonarQube görüntüsü, iki oyun ve belgeler.
8. **TaskBoard:** Trello panosunu göster: https://trello.com/b/emuhIVAc/rl-test-%C3%BCretici
   Kaynak kod: https://github.com/Yasin-Dikbas/rl-test-uretici
9. **Snake Game:** `snake_oyun.bat` ile oyunu aç, sonra `snake_testleri.bat` ile 6 testi çalıştır (3 PASS, 3 FAIL). Ayrıntılar `docs/7_Snake_Game.docx` içinde.

## Gelebilecek sorular

**Birden çok dosyalı proje yüklenebiliyor mu?**
Evet, `.py` dosyaları birlikte veya proje `.zip` olarak yüklenir. Her dosya sırayla ölçülür, diğer dosyalar ona yardımcı olur. Testler dosya adından (`test_*.py`) tanınır veya ayrı yüklenir. (`data/project.py`, `sandbox/project_session.py`)

**Docker veri setleri neden canlı çalışmıyor?**
İmajlar deneyden sonra silindi. Uygulama bunu açıklar; sonuçlar `reports/tam_deney.xlsx` dosyasındadır.

**Durum, eylem, ödül nedir?**
Durum: coverage seviyesi, ne zamandır ilerleme olmadığı, parametre türü, son denemenin sonucu, kodda sabit ve örnek çağrı olup olmadığı. Eylem: 12 girdi üretme stratejisinden biri. Ödül: yeni satır ve dal için artı, boşa giden her deneme için eksi. (`rl/environment.py`, `rl/actions.py`)

**Neden Q-Learning, neden derin öğrenme değil?**
Durum uzayı küçük (en fazla 960 durum, 12 eylem). Tablo yeterli, hızlı eğitiliyor ve açıklanabiliyor.

**Coverage'ı RL mi hesaplıyor?**
Oranı ölçen kısım kendi yazdığımız izleyici (`core/tracer.py`). RL, bu ölçümü ödül olarak kullanıp oranı artıran testleri buluyor. İzleyicinin doğruluğu `coverage.py` ile karşılaştırılarak test edildi.

**RL gerçekten işe yarıyor mu?**
Eğitimde görülmeyen 231 fonksiyonda ölçüldü:

| Deneme sayısı | RL | Eğitimsiz seçim | Rastgele test |
|---|---|---|---|
| 5 | %61,3 | %53,0 | %52,8 |
| 10 | %65,0 | %58,6 | %54,4 |
| 20 | %68,0 | %65,2 | %56,1 |
| 80 | %72,3 | %72,7 | %58,2 |

Öğrenmenin kazandırdığı şey hız: RL 5 denemede, eğitimsiz seçimin 10 denemede ulaştığından fazlasına ulaşıyor. Çok deneme hakkı verilince eğitimsiz seçim yetişiyor. Rastgele teste göre sondaki 14 puanlık farkı eylem kümesi sağlıyor. Bunu olduğundan büyük anlatma.

**Veri sızıntısını nasıl önlediniz?**
Eğitim yalnızca TestGenEvalLite ile yapıldı. Lite, TestGenEval'in alt kümesi olduğu için ortak dosya ve fonksiyonlar ana deneyden çıkarıldı. HumanEval ve 67'lik küme hiç eğitimde kullanılmadı.

**TestGenEval'in tamamı mı kullanıldı?**
Lite'ın 160 dosyasının tamamı ve ana kümenin 1210 dosyasından 1047'si (%87), veri setini hazırlayanların yayımladığı Docker imajında test edildi (`scripts/run_docker_batch.py`). Her proje sürümünün ayrı imajı var; 262 imajın tamamı yaklaşık 300 GB tuttuğu için en çok dosyası olan sürümlerin imajları indirildi; her imaj kullanıldıktan sonra silindi. Kalan imajların çoğu tek dosyalık. Bunu açıkça söyle, "hepsi" deme. Ajan Windows'ta çalışır, konteynerde yalnızca fonksiyonu çağırıp izleyen küçük bir yürütücü vardır; çünkü projeler eski Python sürümleri ister. Konteynerin ağ erişimi yoktur. RL karşılaştırması ise Docker gerektirmeyen 231 fonksiyonda yapıldı.

**Mutation Score nedir?**
Koda küçük hatalar eklenir (`<` yerine `<=` gibi). Testlerin yakaladığı hataların oranıdır. Bazı değişiklikler davranışı değiştirmediği için %100 her zaman mümkün değildir.

**67'lik veri setinde hatalı program var mıydı?**
Evet. 50. satırdaki `lower_case` fonksiyonunda `try:` satırı gövdesiz bırakılmıştı, Python derleyemiyordu. Excel dosyasına dokunmadık; düzeltilmiş hali gerekçesiyle `data/67_corrections.json` dosyasında. Böylece 67 programın tamamı analiz ediliyor.

**SonarQube'de yanlış alarm olarak işaretlenen bulgu nedir?**
`sandbox/container.py` içindeki `/tmp/rltest` klasörü (python:S5443). Klasör bilgisayarda değil, ağ erişimi olmayan tek kullanımlık Docker konteynerinin içinde; başka kullanıcı yok. Gerekçe bulgunun yorumunda yazıyor.

**Hangi tasarım kalıpları var?**
Singleton (`config.py`), Factory ve Repository (`data/repositories.py`), Facade (`services/analysis.py`), Strategy (`rl/actions.py`). Mimari katmanlıdır.

**Labirentte fare en kısa yolu bulduğunu nereden biliyorsunuz?**
Öğrenilen yol, BFS ile hesaplanan en kısa yolla karşılaştırılıyor. Ekranda iki değer de yazıyor.

**Snake Game'deki hatalar neler?**
- TC-S4: Fare yenince yeni parça forma eklenmiyor; `lenght_Snake` bir önceki parçayı ekliyor. Yılan uzamıyor gibi görünüyor.
- TC-S5: Kaybettikten sonra herhangi bir tuş zamanlayıcıyı yeniden başlatıyor, yılan alanın dışında gitmeye devam ediyor.
- TC-S6: Caps Lock açıkken (büyük harf) yön tuşları çalışmıyor.

**Snake neden .exe olarak değil de PowerShell ile açılıyor?**
Windows 11'in Akıllı Uygulama Denetimi imzasız yeni .exe dosyalarını engelliyor. Kod aynı; PowerShell, .NET Framework'ün VB derleyicisiyle onu bellekte derleyip çalıştırıyor.

## Sunumdan önce

- [ ] Bilgisayarda bütün `.bat` dosyalarını bir kez çalıştır
- [x] Şartnamedeki ekip bilgileri dolduruldu
- [ ] Şartnamenin çıktısını al, imzalayın (müşteri satırı hocanın)
- [ ] `rl/environment.py` ve `rl/agent.py` dosyalarını oku (toplam 200 satır civarı)
- [x] Snake test case'leri
- [x] TestBird giriş testi gönderildi (19.12.2026, `docs/images/testbird_gonderildi.png`)
- [ ] TestBird onay mailinin ekran görüntüsü (`docs/images/testbird.png`)
