![Kalemra ERP](logo/kalemra_logo.png)

# KALEMRA ERP

Kullanıcılar için: **[KULLANIM_KILAVUZU.md](KULLANIM_KILAVUZU.md)**. Bu dosya kurulum ve teknik ayrıntılar içindir.

Python (PySide6) masaüstü ERP uygulaması. Veritabanı SQL Server (`localhost\SQLEXPRESS`) üzerinde çalışır.

Modüller: satın alma, satış ve fatura, stok ve depo, cari hesaplar, finans, genel muhasebe, personel ve bordro, e-belge dosyaları (UBL-TR, e-Defter), raporlar ve yetkilendirme.

![Yönetici özeti](docs/yonetici-ozeti.png)

| Giriş | Fatura listesi |
|---|---|
| ![Giriş ekranı](docs/giris.png) | ![Satış fatura listesi](docs/fatura-listesi.png) |

> e-Fatura, e-Arşiv, e-İrsaliye ve e-Defter yalnız **dosya** olarak üretilir; GİB'e gönderim ve imza yoktur. Bordro ve muhasebe sonuçlarını gerçek kullanımdan önce mali müşavirinizle doğrulayın.

## Gereksinimler

Windows 10 / 11, Python 3.11+, SQL Server (Express yeterli) ve SQL Server ODBC sürücüsü.

## Çalıştırma

```powershell
pip install -r requirements.txt
python main.py
```

Uygulama ilk açılışta `ERP_GLOBAL_2026` veritabanını, şemayı ([kalemra/schema.sql](kalemra/schema.sql)) ve örnek verileri oluşturur. Örnek firma, kişi, banka ve numaraların hepsi hayalîdir.
Bağlantı ayarları giriş ekranındaki **Bağlantı Ayarları** bağlantısından (ya da bağlanılamadığında açılan pencereden) değiştirilir: sunucu (ör. `SUNUCU\SQLEXPRESS` ya da `192.168.1.10,1433`), veritabanı, Windows ya da SQL Server kimlik doğrulaması. Ayarlar `C:\ProgramData\KALEMRA\kalemra.ini`'ye yazılır (bilgisayardaki tüm Windows kullanıcıları için ortak); SQL şifresi Windows DPAPI ile şifrelenir ve yalnız o bilgisayarda çözülür (dosya başka bilgisayara kopyalanırsa şifre yeniden girilir). Kaydetmeden önce bağlantı sınanır. `KALEMRA_SERVER` / `KALEMRA_DB` ortam değişkenleri dosyadaki değerin önüne geçer (testler bunu kullanır). Başka bilgisayardan bağlanmak için SQL Server'da TCP/IP açık ve güvenlik duvarında 1433 (ya da SQL Browser için UDP 1434) izinli olmalı.

## Kurulum paketi (Python gerektirmez)

```powershell
pip install pyinstaller
.\paketle.bat
```
`dist\KALEMRA` klasörü (~125 MB) hazır pakettir. Klasörü hedef bilgisayara kopyalayın, içindeki `kurulum.bat`'i **yönetici olarak** çalıştırın: program `C:\Program Files\KALEMRA ERP`'ye kopyalanır, masaüstü ve Başlat menüsü kısayolu oluşturulur, `C:\ProgramData\KALEMRA` tüm kullanıcılara yazılabilir yapılır. SQL Server'ın kurulu olduğu bilgisayarda `kurulum.bat /yedek` gece 02:00 yedek görevini de kurar (`KALEMRA.exe --gece-yedek`, kuran kullanıcının oturumu açıkken). Güncelleme: yeni paketle `kurulum.bat`'i yeniden çalıştırın (açık KALEMRA kapatılır; ayarlar ProgramData'da olduğu için korunur, veritabanı güncellemeleri ilk açılışta uygulanır). SQL Server ayrıca kurulmalıdır; ODBC sürücüsü Windows'un yerleşik "SQL Server" sürücüsüdür, ODBC Driver 17/18 varsa o kullanılır.

Uygulama ikonu (pencere, görev çubuğu, `KALEMRA.exe`) `logo/kalemra_logo.svg`'den üretilir: logo değişirse `python ikon_uret.py` ile `kalemra/kalemra.ico`, `kalemra/kalemra.png` ve `logo/kalemra_logo.png` yeniden yazılır, sonra paket yeniden derlenir.

| Kullanıcı | Şifre | Rol |
|---|---|---|
| admin | admin | Yönetici (Admin) |
| mehmet | 123456 | Muhasebe |
| ayse | 123456 | Satış |
| ali | 123456 | Depo |
| can | 123456 | Satın Alma Müdürü (talep onayı) |

Bunlar yalnız ilk kurulumun herkesçe bilinen şifreleridir. Her kullanıcı ilk girişte şifresini değiştirmek zorundadır; gerçek kullanımda kullanmayacağınız örnek hesapları pasife alın. Bu, sonradan eklenen kullanıcılar için de geçerlidir.

## Yapı

- `kalemra/db.py`: bağlantı, kurulum ve sorgu yardımcıları
- `kalemra/services.py`: iş kuralları (fatura → stok/cari hareketi, tahsilat/ödeme, virman, depo transferi, sayım, yetki, yedek)
- `kalemra/ui.py`: ortak tasarım parçaları (stil, grid, kart, liste sayfası, form diyaloğu, rehber)
- `kalemra/pages.py`: modül ekranları ve ribbon/navigasyon tanımı (`MODULES`)
- `kalemra/shell.py`: ana pencere kabuğu ve giriş ekranı

Satın alma **Talep → Sipariş** ile başlar:
- Talep onay akışı: Taslak → Onay Bekliyor → Onaylandı / Reddedildi. Reddetmek için neden yazmak zorunludur.
- Talebi oluşturan kişi kendi talebini onaylayamaz (admin dahil).
- Onaylamak için rolde "Onaylama" yetkisi gerekir. 100.000 ₺ üstü talepler ayrıca "Onay Limiti Sınırsız" özel yetkisi ister (`services.ONAY_LIMIT`).
- Yalnızca onaylı talep siparişe aktarılabilir. İptal edilen siparişin karşılanmamış miktarı talebe geri döner.

**İade faturaları** asıl faturadan aktarılır ("Faturadan Aktar" ya da fatura listesinde "İade Oluştur"):
- İade, stok ve cariyi ters yönde işler. Faturada kalan miktardan fazlası iade edilemez.
- İade edilmiş bir fatura değiştirilemez. Raporlarda iadeler satıştan düşülür.

Belge akışı **Sipariş → İrsaliye → Fatura** şeklindedir:
- Sipariş stok hareketi üretmez; açık satış siparişleri stok ekranında "Rezerve" olarak görünür.
- Stok, irsaliyede hareket eder. İrsaliyeden aktarılan fatura satırları stoğa tekrar işlenmez.
- Siparişten doğrudan da fatura kesilebilir.
- Sipariş ve irsaliye durumu (Açık / Kısmi Teslim / Tamamlandı, Faturalandı) saklanmaz, satırlardan hesaplanır.
- Sonraki belgeye aktarılmış bir belge değiştirilemez.

Şema değişiklikleri `kalemra/migrations/` klasöründedir. Her açılışta uygulanmamış olanlar sırayla uygulanır ve `schema_surum` tablosuna kaydedilir.

Stok miktarları ve cari/banka bakiyeleri saklanmaz; hareket tablolarından view'larla (`v_stok`, `v_cari`, `v_banka`, `v_kasa`) hesaplanır.

## Yazdırma ve PDF

- **Belgeler:** Fatura, iade, sipariş, irsaliye ve talep ekranında "Yazdır / PDF (Ctrl+P)" düğmesi ya da ribbon'daki Yazdır baskı önizlemeyi açar. Önizlemeden yazıcıya gönderilir ya da "PDF Kaydet" ile PDF'e kaydedilir.
- **Kayıtlı hal:** Çıktı her zaman belgenin kayıtlı halinden alınır; kaydedilmemiş değişiklik varsa önce kaydetmek gerekir.
- **İrsaliye:** Fiyatsız basılır, Teslim Eden / Teslim Alan imza alanlarıyla.
- **Logo:** Şirket logosu Dosya → Şirket Tanımları → "Logo Seç" ile eklenir. PNG, JPG ve BMP kabul edilir; logo PNG'ye çevrilip gerekirse küçültülür. Belge çıktılarının sol üstünde görünür.
- **Listeler:** Açık listeler, arama süzgeci uygulanmış haliyle ribbon'daki "Yazdır" ile basılır. Bunun için "Excel'e Aktarabilir" özel yetkisi gerekir (ya da Yönetici rolü).

## Veri bütünlüğü kuralları

- **Belge numarası:** Yeni belge ekranındaki numara bir öneridir; kesin numara kayıt anında, kilitli olarak verilir. Aynı numarayı başka bir kullanıcı önce aldıysa belge bir sonraki boş numarayla kaydedilir ve kullanıcıya bildirilir. Numaranın yılı belge tarihinden alınır.
- **Eşzamanlı düzenleme:** Açık bir belgeyi siz düzenlerken başka biri kaydederse, sizin kaydınız reddedilir ve belgeyi yeniden açmanız istenir. Güncellemeler önceki toplamla birlikte işlem loguna yazılır.
- **Dönem:** Her kayıt açık bir çalışma dönemine düşmeli; ileri tarihli kayıt yapılamaz, vade/teslim tarihi belge tarihinden önce olamaz. Kapatılan dönemdeki belgeler değiştirilemez ve iptal edilemez. Dönemler Dosya → Çalışma Dönemleri'nden açılır ve kapatılır. **Yeni yıla geçerken yeni dönem açılmalıdır**, aksi halde kayıt yapılamaz.
- **Fatura yaşam döngüsü:** *Kaydedildi* (düzenlenebilir) → *Kesinleşti* (düzenlenemez) → *İptal*. İptal, stok ve cari hareketlerini faturanın kendi tarihinde ters kayıtla kapatır; bağlı sipariş/irsaliye miktarları geri açılır. İadesi olan fatura, iade iptal edilmeden iptal edilemez. İptal edilen faturalar satış ve kâr raporlarına girmez.

## Sistem parametreleri (Sistem → Sistem Parametreleri)

| Parametre | Varsayılan | Etkisi |
|---|---|---|
| Eksi stoğa izin ver | Hayır | Satış, iade ve alış iptali depodaki stoktan fazla çıkış yapamaz |
| Kasa eksiye düşebilir | Hayır | Kasa bakiyesinden fazla ödeme yapılamaz |
| Banka kullanılabilir bakiyeyi aşabilir | Hayır | Çıkış `bakiye − bloke + KMH limiti`ni aşamaz (KMH limiti banka kartında) |
| Risk limiti aşımı yetki ister | Evet | Limiti aşan satış yalnızca "Risk Limiti Değiştirebilir" yetkisiyle ve onayla kaydedilir |
| Talep onay limiti | 100.000 ₺ | "Onay Limiti Sınırsız" yetkisi olmayanın onaylayabileceği en yüksek tutar |
| Yedek klasörü | (boş) | Boşsa SQL Server'ın varsayılan yedek klasörü. Klasör sunucuda olmalı ve SQL Server hizmetinin yazma izni olmalı |
| Otomatik yedek aralığı | 24 saat | Uygulama açıkken son yedek bu süreden eskiyse yedek alınır; 0 kapatır |

## Ödeme eşleştirme, taksit ve döviz

- **Eşleştirme (kapama):** Tahsilat, ödeme, çek, iade ve masraf carinin açık kalemlerine en eski kalemden başlayarak otomatik eşlenir. Fatura listesinde "Tahsilat" / "Ödeme Yap" ile fiş doğrudan seçili faturaya kesilir. Ödemesi eşleşmiş faturanın carisi değişemez, toplamı ödenen tutarın altına inemez.
- **Taksit planı:** Fatura ekranı ya da listesindeki "Taksit Planı" ile 1–36 taksit; 1 taksit planı kaldırır. Ödemeler en erken taksitten düşülür; yaşlandırma raporu taksit vadelerini kullanır.
- **Döviz:** Satış/alış faturasında USD veya EUR seçilip kur girilir (varsayılan: Kur Güncelle ekranındaki kur). Satır fiyatları dövizle, tutarlar ve cari hareket TL olarak saklanır; çıktıda TL karşılığı yazar. Dövizli banka hesabından fişte tutar hesabın para birimindedir, cariye tutar × kur yazılır. Kur girilmezse belge tarihindeki kur (o gün girilmemişse önceki son kur) kullanılır.

## Kur farkı
Dövizli faturayı fatura listesinden "Tahsilat / Ödeme" ile kapatın: aynı dövizli banka hesabında hesap kuru, TL kasa / bankada "Kur" alanına girilen işlem kuru (boş = fiş tarihindeki kur) esas alınır ve fark KFR belgesiyle cariye yazılır (646 / 656). Fatura seçilmeden yapılan tahsilat / ödemede de payına düşen dövizli faturalar için kur farkı yazılır. Belgeler: Finans → Kur Farkı Belgeleri.

## Gece yedeği (Görev Zamanlayıcı)
`gece_yedek.py`, Windows Görev Zamanlayıcı'daki **KALEMRA ERP Gece Yedegi** göreviyle her gece 02:00'de çalışır (bilgisayar o saatte kapalıysa ilk açılışta). Uygulama kapalıyken de veritabanının tam yedeğini alır, doğrular; sonucu İşlem Logları'na ve `C:\ProgramData\KALEMRA\gece_yedek.log` dosyasına yazar. Görev Windows oturumunuz açıkken çalışır. Saklama süresinden (Sistem Parametreleri, varsayılan 30 gün) eski otomatik yedekler silinir; en yeni 7 yedek her durumda kalır. Kurulum paketiyle kurulan bilgisayarda görev `kurulum.bat /yedek` ile kurulur.

Görevi yeniden kurmak için (PowerShell, proje klasöründe):
```powershell
Register-ScheduledTask -TaskName 'KALEMRA ERP Gece Yedegi' -Action (New-ScheduledTaskAction -Execute (Get-Command pythonw).Source -Argument "`"$PWD\gece_yedek.py`"" -WorkingDirectory $PWD) -Trigger (New-ScheduledTaskTrigger -Daily -At 02:00) -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries)
```
Kaldırmak için:
```powershell
Unregister-ScheduledTask -TaskName 'KALEMRA ERP Gece Yedegi' -Confirm:$false
```

Eski yedekler Sistem Parametreleri → "Yedek saklama süresi (gün)" (varsayılan 30) ile silinir; en yeni 7 yedek ve elle adlandırılmış yedekler her durumda kalır.

## Personel, bordro ve e-Defter
Finans → Personel & Bordro: personel kartlarını girin, "Bordro Hesapla" ile ayın bordrosunu çıkarın (oranlar Bordro Parametreleri'nde yıl yıl tutulur: yeni yılın asgari ücretini ve tarifesini o yılı seçip girin; girilmeyen değer önceki yıldan devralınır); izin / rapor günü, prim / fazla mesai ve avans / icra / BES kesintisini "Satır Düzelt" ile girin (kesinti 369'a yazılır); yıl içinde başka işverenden gelen personelin devreden matrahı personel kartına girilir. Ödemeleri Ücret Bordroları ekranından yapın. Finans → e-Defter: biten her ay için "Sonraki Ayı Oluştur" yevmiye ve büyük defter XBRL dosyalarını yazar ve o ayı kayda kapatır; dosyaları imza / berat için entegratörünüze yükleyin.
Avans: Personel Kartları → **Avans** ile kasa / TL bankadan avans verilir (ya da personelin geri ödediği avans alınır); 196 Personel Avansları'na yazılır, listede "Açık Avans" görünür. Bordroda **Satır Düzelt → Avans Kesintisi** maaştan düşer ve 196'yı kapatır (açık avansı aşamaz); icra / BES gibi diğer kesintiler 369'a tahakkuk eder. **Netten Brüt**: istenen aylık net için brüt ücreti hesaplar (yıl başından aynı brütle çalışıldığı varsayılır; aralıkta vergi dilimi yükseldiği için brüt artar).

## E-posta ve mutabakat
Sistem → E-posta Ayarları'ndan SMTP bilgilerini girin ve "Test E-postası Gönder" ile deneyin (Gmail / Office 365'te uygulama şifresi gerekir). Cari kartında e-posta adresi olan carilere Cari Kartları → "Mutabakat Gönder" ya da Toplu Mutabakat ile PDF ekli mutabakat mektubu gönderilir.

## Birim çevrimi
Stok Kartları → "Birimler" ile ek birim tanımlayın (ör. Koli, katsayı 12). Belge satırında Birim hücresine "Koli" yazınca fiyat 12 ile çarpılır; stoğa 12 adet olarak işlenir.

## Lot / seri takibi
Stok kartında "Lot / Seri Takibi: Evet" seçin (stokta lotsuz bakiye varsa önce sayımla sıfırlayın). Bu stokta irsaliye / fatura satırlarına, transfer, sayım ve fire fişlerine lot no girmek zorunludur; lot bakiyeleri Stok & Depo → Lot / Seri Takibi ekranındadır.

## Dönem sonu kur değerlemesi
Finans → Kur Değerleme → "Yeni Değerleme": tarih ve değerleme kurlarını girin. Açık dövizli fatura kalemleri ve dövizli banka bakiyeleri değerlenir, fark 646 / 656'ya yazılır ve ertesi gün ters kayıtla geri alınır.

## POS (kredi kartı)
Finans → POS Tanımları'nda POS'u bağlı TL banka hesabı, komisyon ve valör günüyle tanımlayın. Tahsilatta hesap olarak "POS (kredi kartı)" seçin; tutar valöre kadar 108'de bekler. Banka POS Hareketleri → "Vadesi Gelenleri Bankaya Aktar" net tutarı bankaya, komisyonu 653'e yazar.

## Genel muhasebe

Finans → **Genel Muhasebe** grubu: Hesap Planı, Yevmiye Defteri, Mahsup Fişi, Mizan, Bilanço, Gelir Tablosu (Finans yetkileri geçerlidir; Raporlar → Mali Tablolar bilançoyu açar).

- Belgeler (fatura, iade, tahsilat/ödeme, virman, çek/senet, masraf, sayım, açılış) muhasebe fişine **otomatik** dönüşür. Rapor açılışında ve "Muhasebeleştir / Yenile" ile açık dönemlerin fişleri belgelerden yeniden kurulur; kapatılan dönemin fişleri donar. Otomatik fiş elle silinemez: belgeyi düzeltin ya da iptal edin.
- **Mahsup fişi** elle girilir (borç = alacak olmalı); kapalı döneme girilemez, kapalı dönemdekiler silinemez.
- Bilanço, yıl sonu kapanış fişi beklemeden dönem sonucunu 590/591'de gösterir.
- Satılan malın maliyeti stoğun güncel birim maliyetiyle hesaplanır.

## e-Dönüşüm (e-Fatura, e-Arşiv, e-İrsaliye)

1. Sistem → **E-Dönüşüm Ayarları**: "e-Dönüşüm kullanılıyor" = Evet; seri önekleri (3 karakter) ve giden klasörü.
2. Cari kartına e-Fatura / e-İrsaliye **posta kutusu** (GİB etiketi, ör. `urn:mail:defaultpk@example.com`) girilir. Posta kutusu olmayan cariye e-Arşiv kesilir.
3. Satış faturası **kesinleştirilir**, fatura listesinden "e-Belge Gönder"; satış irsaliyesi için "e-İrsaliye Gönder" (plaka ve şoför sorulur).
4. UBL-TR XML giden klasörüne yazılır (`e-Fatura\`, `e-Arsiv\`, `e-Irsaliye\`); entegratör portalına yüklenir. Satış & Fatura → **e-Belge Giden Kutusu**'nda durum izlenir, ticari faturanın kabul / red yanıtı işlenir.

Gönderilen belge değiştirilemez; e-Fatura alıcı reddetmedikçe iptal edilemez (iade faturası kesilir). Gerçek entegratör bağlantısı henüz yoktur.

## Teklif, fiyat listesi, fire, barkod ve veri aktarımı
- **Teklifler:** Satış & Fatura → Yeni Teklif, Satın Alma → Tedarikçi Teklifi. Teklif listesinden "Siparişe Aktar" / "Reddet"; Satın Alma → Teklif Karşılaştırma en uygun net fiyatı ilk sıraya koyar.
- **Fiyat listeleri:** Stok & Depo → Fiyat Listeleri; listeyi cari kartındaki "Fiyat Listesi" alanından atayın.
- **Fire / sarf fişi:** Stok & Depo → Fire / Sarf Fişi (659 / 770'e muhasebeleşir).
- **Barkod etiketi:** Stok Kartları → Barkod Yazdır (listedeki stoklar; barkod yoksa stok kodu basılır).
- **İçe aktarma:** Dosya → Veri Aktarımı. İlk satır başlık; "Örnek Şablon" sütunları verir. Önce "Önizle / Doğrula", sonra "Aktar".

## Maliyet (hareketli ağırlıklı ortalama)
Alış faturası / irsaliyesi ve açılış devri ortalamayı günceller; satış, iade, sayım, fire ve transfer o anki ortalamayla işlenir. Her stok hareketi kendi maliyetini saklar (`stok_hareket.maliyet`); kâr raporları ve 621 kaydı bu maliyeti kullanır. Stok kartındaki "Birim Maliyet" hesaplanan son ortalamadır.

## Güvenlik ve yedekleme

- **Giriş:** 5 hatalı denemede hesap 15 dakika kilitlenir; yönetici şifre sıfırlayarak kilidi hemen açabilir. Hatalı girişler İşlem Logları'nda "Başarısız" olarak görünür. Şifreler en az 8 karakter olmalı, harf ve rakam içermeli.
- **Depo yetkisi (Sistem → Şube ve Depo Yetkileri):** Kullanıcıya depo işaretlenirse yalnızca o depolarda belge, transfer (çıkış deposu) ve sayım yapabilir. Hiç işaretlenmemişse tüm depolarda çalışır.
- **Yedekleme (Dosya → Veritabanı Yönetimi):** Yedek geçmişi, elle yedek, seçili yedeğe ya da bir `.bak` dosyasına geri dönme. Geri yüklemeden önce mevcut halin güvenlik yedeği otomatik alınır; yedekten sonraki tüm kayıtlar kaybolur ve açık oturumlar kapanır.

## Finans: çek/senet, masraf, yaşlandırma, mutabakat

- **Çek & senet:** Finans → Çek & Senet Bordroları. Alınan evrak girişte müşterinin borcunu düşürür; sonra *Tahsil Et* (kasa/bankaya girer), *Ciro Et* (tedarikçiye borcumuzdan düşer), *Karşılıksız* ya da *İade* (müşteri yeniden borçlanır). Verilen evrak girişte tedarikçiye borcu düşürür; vadesinde *Öde* (kasa/bankadan çıkar) ya da *İade*. Düğmeler seçili evrakın durumuna göre açılır; her hareket `CS-00001` referansıyla cari/finans hareketlerine yazılır.
- **Masraf:** Finans → Masraf / Gider Belgeleri. Kategori, KDV oranı ve ödeme şekli seçilir: peşin (kasa/bankadan çıkar) ya da veresiye (tedarikçiye borç). Kategori özeti "Gider Analizi" raporundadır.
- **Yaşlandırma:** Cari Hesaplar → Borç / Alacak Yaşlandırma. Bakiye vade dilimlerine (vadesi gelmemiş, 1-30, 31-60, 61-90, 90+ gün) ayrılır; ödemeler en eski borçtan düşülür. Vade faturadan, yoksa hareket tarihinden alınır.
- **Mutabakat:** Yaşlandırma listesinde bir cariye çift tıklayınca o cari için mutabakat mektubu açılır. "Toplu Mutabakat", seçilen tarihte bakiyesi olan tüm cariler için mektupları tek PDF'te, her biri ayrı sayfada hazırlar.

## Test

```powershell
python -m unittest discover tests
```

Testler ayrı bir `ERP_KALEMRA_TEST` veritabanı oluşturur ve test bitince bu veritabanını siler.
- `test_services.py` iş kurallarını sınar.
- `test_ui.py` arayüzü ekranda pencere açmadan (offscreen) gerçek pencerelerle sınar: ekranların açılması, kaydedilmemiş belge uyarıları, canlı yetki ve oturum kapatma, giriş ve kullanıcı yönetimi, talep ve iade ekran akışları.
