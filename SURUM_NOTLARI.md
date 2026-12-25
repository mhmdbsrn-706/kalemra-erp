# KALEMRA ERP Sürüm Notları

## v5.0.0 — 20.12.2026

Bu sürüm, bir önceki 4.3.0 sürümüne göre programı birden fazla bilgisayarda kurulabilir hale getirir ve yıl sonu öncesi veri doğruluğunu artırır. Kullanım anlatımı için [KULLANIM_KILAVUZU.md](KULLANIM_KILAVUZU.md).

### Ad ve logo (25.12.2026)

Programın adı **KALEMRA ERP** oldu; logo ve ikon da yenilendi.

- **Veriler:** Veritabanı (`ERP_GLOBAL_2026`), kullanıcılar ve şifreler aynen kalır.
- **Değişen yerler:** Ayar klasörü `C:\ProgramData\KALEMRA`, ayar dosyası `kalemra.ini`, program `KALEMRA.exe`, ortam değişkenleri `KALEMRA_SERVER` / `KALEMRA_DB`, e-belge klasörü `Belgeler\KALEMRA e-Belge`.
- **Giriş ekranı:** Hatırlanan kullanıcı adı ve tema seçimi bir kez yeniden yapılır.

### Güncellemeden önce

- **Yedek alın:** Güncellemeden önce Dosya → **Hızlı Yedek Al**.
- **Veritabanı güncellemeleri (024–029):** İlk açılışta kendiliğinden uygulanır. Gerçek veritabanının yedek kopyasında denendi; yeniden muhasebeleştirmede hiçbir hesap bakiyesi değişmedi.
- **Ayar ve log klasörü:** Bağlantı ayarları ve gece yedeği logu artık `C:\ProgramData\KALEMRA` klasöründe.

### Yeni

- **Kurulum paketi:** Program Python kurulu olmayan bilgisayara kurulabiliyor.
  - `paketle.bat` paketi derler; hedef bilgisayarda `kurulum.bat` yönetici olarak çalıştırılır.
  - Program Program Files'a kurulur, masaüstü ve Başlat menüsü kısayolları oluşturulur.
  - Sunucu bilgisayarda `kurulum.bat /yedek` gece yedeği görevini de kurar.
- **Bağlantı Ayarları:** Ağdaki SQL Server'a Windows ya da SQL Server kimlik doğrulamasıyla bağlanma.
  - Kaydetmeden önce bağlantı sınanır.
  - Bağlanılamazsa program kapanmak yerine ayar penceresini açar.
  - SQL şifresi şifreli saklanır.
- **Yeni giriş ekranı:** Hatalar pencerenin içinde gösterilir. "Kullanıcı adını hatırla", şifreyi göster/gizle, Caps Lock uyarısı ve karanlık tema eklendi.
- **Kurumsal giriş (SSO):** Yöneticinin Kullanıcı Listesi → Windows Hesabı ile bağladığı Windows hesabı şifresiz girer.
- **Yıla bağlı bordro parametreleri:** Asgari ücret, vergi dilimleri ve SGK / damga oranları yıl yıl saklanır. 2027 oranları girildiğinde 2026 bordroları etkilenmez.
- **Personel avansı:** Kasa / bankadan avans verilir ve 196'ya yazılır. Bordroda "Avans Kesintisi" ile maaştan düşülür. İcra / BES gibi diğer kesintiler 369'a yazılır. Ücret pusulasında iki kesinti ayrı görünür.
- **Netten brüte ücret hesabı:** Personel Kartları → Netten Brüt.
- **Bordro satır düzeltme:** Eksik gün, prim / fazla mesai ve kesinti girilir. Devreden gelir vergisi matrahı personel kartına yazılır.
- **Kur geçmişi:** Her günün kuru saklanır.
  - Kur girilmeden kesilen dövizli fiş, belge tarihindeki kuru kullanır.
  - Carisiz dövizli kasa / banka hareketlerinin TL karşılığı sonradan kur değişince artık değişmez.
  - Yönetici Özeti dövizli gösterimde her ayı kendi ay sonu kuruyla çevirir.
- **Yedek saklama süresi:** Varsayılan 30 günden eski otomatik yedekler silinir; en yeni 7 yedek her durumda kalır.
- **Şirket kartında İlçe / İl:** e-Fatura satıcı adresi buradan alınır.
- **Kullanım kılavuzu:** `KULLANIM_KILAVUZU.md`.

### Düzeltilen

- **İrsaliyeli alış maliyeti:**
  - Aynı stok irsaliyede iki satırsa, birinin faturası artık diğerinin maliyetini değiştirmiyor.
  - Fatura iptal edilince ya da düzenlenince maliyet irsaliye fiyatına dönüyor.
- **Kur farkı:** Fatura seçilmeden yapılan tahsilat / ödemede de dövizli faturalar için kur farkı belgesi yazılıyor.
- **Kısayollar:** Şeritteki F1 / F2 kısayolları ve Şirket Tanımları'ndaki Ctrl+S artık çalışıyor.
- **Seçim pencereleri:** Picker pencereleri sütunlarına göre genişliyor (bordro detayı kesik görünüyordu).

### Hızlanan

Ölçüm büyük veriyle yapıldı (24 bin fatura, 122 bin yevmiye maddesi):

| Ekran | Önce | Şimdi |
|---|---|---|
| Yevmiye Defteri (içinde bulunulan ay) | 62 sn | ~3 sn |
| Stok Hareket Fişleri | 34 sn | 1,9 sn |
| Satış Fatura Listesi | 20 sn | 2,2 sn |
| Gelir Tablosu | 14 sn | 0,8 sn |
| Mizan | 12 sn | 0,2 sn |
| Bilanço | 10 sn | 0,4 sn |

Belgede değişiklik olmadıysa muhasebe fişleri yeniden kurulmuyor.

### Bilinen sınırlar

- **e-Dönüşüm:** e-Fatura / e-Arşiv / e-İrsaliye ve e-Defter yalnız dosya olarak üretilir. Gönderim, imza ve berat entegratör portalından yapılır.
- **Kur farkı:** Çek cirosunda ve farklı dövizli hesaptan ödemede (ör. EUR hesaptan USD fatura) hesaplanmaz.
- **Bordro:**
  - Yıl içinde değişen oran (ör. Temmuz ara zammı) desteklenmez.
  - Teşvikler (5 puan dışı), SGK bildirgesi ve muhtasar dosyası yok.
  - Gerçek kullanımdan önce bir ay mali müşavir bordrosuyla karşılaştırılmalı.
- **Gece yedeği:** Görev, kuran kullanıcının Windows oturumu açıkken çalışır.
- **Kurulum paketi:** İmzasız olduğu için Windows SmartScreen ilk açılışta uyarı verebilir.
- **Eski kurlar:** Kur geçmişi güncellemenin yapıldığı günden başlar; daha eski hareketler o günün kuruyla kalır.
