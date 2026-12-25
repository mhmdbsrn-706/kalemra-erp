# KALEMRA ERP Kullanım Kılavuzu

Sürüm 5.0 · Aralık 2026

Bu kılavuz programı günlük kullananlar içindir: muhasebe, satış, satın alma, depo ve yönetici. Kurulum ve teknik ayrıntılar `README.md`'dedir.

**İçindekiler**

1. [Başlarken](#1-başlarken)
2. [İlk kurulumda yapılacaklar (yönetici)](#2-ilk-kurulumda-yapılacaklar-yönetici)
3. [Satın alma](#3-satın-alma)
4. [Satış ve fatura](#4-satış-ve-fatura)
5. [Stok ve depo](#5-stok-ve-depo)
6. [Cari hesaplar](#6-cari-hesaplar)
7. [Finans: kasa, banka, çek, POS, döviz](#7-finans-kasa-banka-çek-pos-döviz)
8. [Personel ve bordro](#8-personel-ve-bordro)
9. [Muhasebe ve dönem sonu](#9-muhasebe-ve-dönem-sonu)
10. [e-Fatura, e-Arşiv, e-İrsaliye, e-Defter](#10-e-fatura-e-arşiv-e-irsaliye-e-defter)
11. [Raporlar](#11-raporlar)
12. [Yedekleme ve geri yükleme](#12-yedekleme-ve-geri-yükleme)
13. [Sık görülen uyarılar ve çözümleri](#13-sık-görülen-uyarılar-ve-çözümleri)
14. [Klavye kısayolları](#14-klavye-kısayolları)

---

## 1. Başlarken

### Giriş

Masaüstündeki **KALEMRA ERP** kısayolunu açın. Kullanıcı adınızı, şifrenizi ve çalışma dönemini seçip **Giriş Yap**'a basın.

- **İlk giriş:** Her kullanıcı ilk girişte şifresini değiştirmek zorundadır. Yeni şifre en az 8 karakter olmalı, harf ve rakam içermelidir.
- **"Kullanıcı adımı hatırla":** İşaretlerseniz bu bilgisayarda kullanıcı adınız sonraki açılışta dolu gelir. Şifre hiçbir zaman hatırlanmaz.
- **Caps Lock:** Açıksa şifre alanının altında uyarı çıkar.
- **Hesap kilidi:** Şifre 5 kez yanlış girilirse hesap 15 dakika kilitlenir. Beklemek istemezseniz yöneticiniz şifrenizi sıfırlayarak kilidi hemen açabilir.

### Bağlantı ayarları

Program veritabanı sunucusuna bağlanamazsa açılışta **Bağlantı Ayarları** penceresi kendiliğinden açılır. Pencereye giriş ekranının sağ altındaki **Bağlantı Ayarları** bağlantısından da ulaşılır.

| Alan | Ne yazılır |
|---|---|
| Sunucu | SQL Server'ın adresi: `SUNUCU\SQLEXPRESS`, `192.168.1.10,1433` ya da aynı bilgisayardaysa `localhost\SQLEXPRESS` |
| Veritabanı | Şirket veritabanının adı (ör. `ERP_GLOBAL_2026`). Yoksa ilk açılışta oluşturulur |
| Kimlik doğrulama | **Windows** (Windows oturumunuzla) ya da **SQL Server** (kullanıcı adı ve şifreyle) |

**Bağlantıyı Sına** sunucuya ulaşılıp ulaşılamadığını ve veritabanının var olup olmadığını gösterir. **Kaydet** önce bağlantıyı sınar; bağlanamayan ayar kaydedilmez. Ayar o bilgisayardaki tüm Windows kullanıcıları için geçerlidir.

### Ekran düzeni

- **Şerit (üstte):** Modül sekmeleri (Dosya, Satın Alma, Satış & Fatura, Stok & Depo, Cari Hesaplar, Finans, Raporlar, Sistem) ve o modülün sık kullanılan düğmeleri.
- **Modüller & Navigasyon (solda):** Seçili modülün tüm ekranları. Bir ekrana tek tıklayınca sekme olarak açılır.
- **Belge sekmeleri (ortada):** Açık ekranlar yan yana sekmelerde durur. Kaydedilmemiş değişikliği olan bir belgeyi kapatırken program uyarır.
- **Durum çubuğu (altta):** Kullanıcı, şube, dönem, sunucu ve rolünüz.

Yetkiniz olmayan modül ya da işlem için "yetkiniz yok" uyarısı çıkar. Yetkiler rolünüze bağlıdır, yöneticiniz değiştirebilir.

### Listelerde çalışma

- **Arama:** Liste ekranlarının üstündeki **Arama** kutusu listeyi anında süzer.
- **Açma:** Bir satıra çift tıklamak kaydı ya da belgeyi açar.
- **Düğmeler:** Alttaki düğmeler seçili satıra göre açılır ya da kapanır (ör. ödenmiş bordroda "Ödeme Yap" kapalıdır).
- **Excel ve yazdırma:** Şeritteki **Excel'e Aktar** listeyi dışa aktarır, **Yazdır** listeyi süzülmüş haliyle basar. İkisi de "Excel'e Aktarabilir" yetkisi ister.

---

## 2. İlk kurulumda yapılacaklar (yönetici)

Programı kullanmaya başlamadan önce sırasıyla:

1. **Şirket bilgileri:** Dosya → Şirket Tanımları → **Düzenle**.
   - Unvan, vergi dairesi, vergi no, adres, ilçe, il, telefon ve e-posta girin; **Kaydet**.
   - **Logo Seç** ile logo ekleyin (PNG, JPG, BMP). Logo tüm belge çıktılarında görünür.
   - İlçe ve il e-Fatura için zorunludur. Boş bırakılırsa adresin sonundaki "… İlçe / İl" kısmından okunur.
2. **Çalışma dönemi:** Dosya → Çalışma Dönemleri. İçinde bulunulan yılın dönemi açık olmalıdır; ileri ya da kapalı bir tarihe kayıt yapılamaz. **Yeni yıla geçerken yeni dönem açılmalıdır**, yoksa yeni yılda kayıt yapılamaz.
3. **Şube ve depolar:** Dosya → Şube & Depo Tanımları.
4. **Kullanıcılar ve roller:** Sistem → Kullanıcı Listesi'nde **Yeni Kullanıcı** ekleyin. Neyi görüp değiştirebileceklerini Sistem → Rol ve Yetki Matrisi'nde rol bazında ayarlayın. Yetki türleri: okuma, yazma, güncelleme, silme, onaylama ve özel yetkiler (onay limiti sınırsız, risk limiti değiştirebilir, Excel'e aktarabilir).
5. **Depo yetkileri:** Sistem → Şube ve Depo Yetkileri → **Depoları Düzenle**. Kullanıcıya depo işaretlenirse yalnız o depolarda belge, sevk ve sayım yapabilir. Hiç işaretlenmezse tüm depolarda çalışır.
6. **Sistem parametreleri:** Sistem → Sistem Parametreleri → **Değiştir** (eksi stok, kasa eksiye düşebilir mi, risk limiti, talep onay limiti, yedek klasörü ve saklama süresi).
7. **Bordro parametreleri:** Finans → Bordro Parametreleri. Yılı seçip asgari ücreti, SGK oranlarını ve gelir vergisi dilimlerini kontrol edin (bkz. [8](#8-personel-ve-bordro)).
8. **E-posta:** Sistem → E-posta Ayarları (SMTP). Mutabakat mektubu göndermek için gerekir; **Test E-postası Gönder** ile deneyin. Gmail ve Office 365'te normal şifre yerine "uygulama şifresi" gerekir.
9. **e-Dönüşüm:** e-Fatura mükellefiyseniz Sistem → E-Dönüşüm Ayarları (bkz. [10](#10-e-fatura-e-arşiv-e-irsaliye-e-defter)).
10. **Açılış bilgileri:** Cari kartlar, stok kartları ve açılış bakiyeleri Dosya → Veri Aktarımı (İçe/Dışa) ile Excel / CSV'den toplu alınabilir:
    - Önce **Örnek Şablon** ile sütunları görün.
    - Dosyanızı hazırlayıp **Önizle / Doğrula**'ya basın.
    - Hata yoksa **Aktar**'a basın.

---

## 3. Satın alma

Akış: **Talep → (Tedarikçi Teklifi) → Sipariş → Alış İrsaliyesi (mal kabul) → Alış Faturası**. Her adım bir önceki belgeden aktarılarak oluşturulur, böylece miktarlar takip edilir.

1. **Talep:** Satın Alma → **Yeni Talep** (F2). Satırları girip **Kaydet**, sonra **Onaya Gönder**.
   - **Onay:** Talebi onaylama yetkisi olan başka bir kullanıcı onaylar. Kendi talebinizi onaylayamazsınız; yönetici de dahil.
   - **Onay limiti:** Limiti (varsayılan 100.000 ₺) aşan talep "Onay Limiti Sınırsız" yetkisi ister.
   - **Ret:** Reddederken neden yazmak zorunludur. Reddedilen talep düzeltilip yeniden gönderilebilir.
2. **Tedarikçi teklifi (isteğe bağlı):** Satın Alma → Tedarikçi Teklifi.
   - **Teklif Karşılaştırma** aynı ürün için gelen teklifleri en uygun net fiyattan başlayarak sıralar.
   - Seçilen teklif listeden **Siparişe Aktar** ile siparişe dönüşür.
3. **Sipariş:** **Yeni Sipariş** → **Talepten Aktar**. Yalnız onaylanmış talep aktarılabilir. Sipariş stok hareketi yapmaz.
4. **Mal kabul:** **Alış İrsaliyesi** → **Siparişten Aktar**. Stok irsaliye kaydedilince artar. "Mal Kabul Bekleyenler" teslim alınmamış siparişleri gösterir.
5. **Fatura:** **Alış Faturası** → irsaliyeden ya da doğrudan siparişten aktarın.
   - İrsaliyeden aktarılan satırlar stoğa ikinci kez işlenmez.
   - Fatura fiyatı o irsaliye satırının maliyeti olur. Fatura iptal edilirse maliyet irsaliyedeki fiyata döner.

**İade:** Alış İade Faturası, asıl faturadan **Faturadan Aktar** ile oluşturulur (fatura listesinde **İade Oluştur**). Faturada kalan miktardan fazlası iade edilemez.

Sipariş ve irsaliye durumları (Açık, Kısmi Teslim, Tamamlandı, Faturalandı) program tarafından satırlardan hesaplanır. Sonraki belgeye aktarılmış bir belge değiştirilemez.

---

## 4. Satış ve fatura

Akış: **Teklif → Sipariş → İrsaliye → Fatura**. Her adım atlanabilir; ör. doğrudan fatura kesilebilir.

- **Teklif:** Satış & Fatura → **Yeni Teklif**. Teklif listesinden **Siparişe Aktar** ya da **Reddet**.
- **Sipariş:** Açık satış siparişleri stok ekranında "Rezerve" olarak görünür. Müşteri Sipariş Takibi teslim durumunu gösterir.
- **İrsaliye:** Stok irsaliyede düşer. İrsaliye fiyatsız basılır ve teslim imza alanlarını içerir.
- **Fatura:** **Yeni Fatura** (F2). Cari, tarih, depo ve satırlar girilip **Kaydet** (Ctrl+S).

### Fatura ekranı

- **Satırlar:** **Satır Ekle** (Insert) yeni satır açar, **Satır Sil** (Delete) satırı siler. **F10** stok seçme rehberini açar.
- **Birim:** Stokta ek birim tanımlıysa (ör. Koli = 12 Adet) Birim hücresine "Koli" yazın. Fiyat 12 ile çarpılır ve stoğa 12 adet işlenir.
- **Lot / seri:** Lot takipli stokta lot numarası zorunludur.
- **Döviz:** Para birimini USD / EUR seçince kur, belge tarihindeki kurla gelir ve değiştirilebilir. Fiyatlar dövizle girilir; cariye TL karşılığı yazılır.
- **Risk limiti:** Satış müşterinin risk limitini aşıyorsa program uyarır. Limiti aşan satış "Risk Limiti Değiştirebilir" yetkisiyle ve onayla kaydedilir.
- **Taksit Planı:** Fatura 1–36 taksite bölünür; 1 taksit seçmek planı kaldırır.

### Faturanın yaşam döngüsü

| Durum | Ne yapılabilir |
|---|---|
| Kaydedildi | Düzenlenebilir |
| Kesinleşti (**Kesinleştir**) | Düzenlenemez; e-Fatura gönderilebilir |
| İptal | Stok ve cari hareketi faturanın kendi tarihinde ters kayıtla kapanır; bağlı sipariş / irsaliye miktarları geri açılır |

İadesi kesilmiş fatura, iade iptal edilmeden iptal edilemez. Ödemesi yapılmış dövizli fatura (kur farkı belgesi oluşmuş) iptal edilemez; düzeltme için iade faturası kesin.

### Diğer işlemler

- **Satış iadesi:** Fatura listesinde **İade Oluştur**. İade stok ve cariyi ters yönde işler; raporlarda satıştan düşülür.
- **Toplu Fatura Kes:** Açık irsaliyeleri tek seferde faturalar.
- **Yazdır / PDF** (Ctrl+P): Baskı önizlemesi açılır; yazıcıya gönderilir ya da **PDF Kaydet** ile kaydedilir. Çıktı her zaman belgenin kayıtlı halinden alınır; kaydedilmemiş değişiklik varsa önce kaydedin.

### Belge numarası

Yeni belgede görünen numara bir öneridir; kesin numara kayıt anında verilir. Başka bir kullanıcı aynı numarayı önce aldıysa belge bir sonraki boş numarayla kaydedilir ve size bildirilir.

---

## 5. Stok ve depo

- **Stok kartı:** Stok & Depo → **Yeni Stok Kartı** (F2). Kod, ad, birim, KDV, kritik seviye ve lot / seri takibi girilir.
  - **Birimler:** Ek birim (ör. Koli 12) tanımlanır.
  - **Hareket Göster** (F4): Kartın tüm giriş ve çıkışlarını gösterir.
- **Depolar Arası Sevk:** Çıkış ve giriş deposu seçilir. Stok çıkış deposundan düşer, giriş deposuna eklenir.
- **Sayım ve fark fişi:**
  - Sayılan miktarlar girilir.
  - Sistemdeki miktarla fark sayım fazlası ya da noksanı olarak işlenir.
  - Lot takipli stokta lotsuz bakiye varsa önce sayımla sıfırlanmalıdır.
- **Fire / sarf fişi:** Bozulan ya da kullanılan malın stoktan düşülmesi (659 / 770'e muhasebeleşir).
- **Lot / Seri Takibi:** Lot bazında bakiyeler.
- **Kritik Stok Uyarıları:** Kritik seviyenin altına düşen stoklar. Buradan doğrudan **Satın Alma Talebi** açılabilir.
- **Fiyat listeleri:** Stok & Depo → Fiyat Listeleri. Listeyi cari kartındaki "Fiyat Listesi" alanından carilere atayın; o carinin belgelerinde fiyat listeden gelir.
- **Barkod Yazdır:** Listedeki stokların etiketi basılır; barkodu olmayan stokta stok kodu basılır.
- **Maliyet:** Hareketli ağırlıklı ortalama yöntemi kullanılır.
  - Alış ve açılış ortalamayı günceller.
  - Satış, iade, sayım, fire ve sevk o anki ortalamayla işlenir.
  - Kâr raporları her hareketin kendi maliyetini kullanır. **Maliyet Analizi** stok bazında gösterir.

Sistem parametrelerinde "Eksi stoğa izin ver" kapalıysa depodaki miktardan fazla çıkış yapılamaz.

---

## 6. Cari hesaplar

- **Cari kart:** Cari Hesaplar → **Yeni Cari Kart** (F2).
  - **Temel bilgiler:** Tür (müşteri / tedarikçi), vergi no, adres, ilçe, il, e-posta, risk limiti, fiyat listesi.
  - **e-Fatura posta kutusu:** e-Fatura mükellefiyse posta kutusu girilir.
  - **Cari grupları:** Carileri gruplamak için kullanılır.
- **Hesap Ekstresi** (F4): Seçili carinin tarih aralığındaki hareketleri ve yürüyen bakiyesi. Yazdırılabilir.
- **Tahsilat / Ödeme:** Cari kartından doğrudan fiş kesilir (bkz. [7](#7-finans-kasa-banka-çek-pos-döviz)).
- **Ödeme eşleşmesi:** Tahsilat, ödeme, çek, iade ve masraflar carinin açık kalemlerine **en eski kalemden başlayarak** otomatik eşlenir. Belirli bir faturayı kapatmak için fatura listesinden **Tahsilat** / **Ödeme Yap** kullanın.
- **Borç / Alacak Yaşlandırma:** Bakiye vade dilimlerine ayrılır: vadesi gelmemiş, 1–30, 31–60, 61–90 ve 90+ gün. Vade faturadan ya da taksitten, yoksa hareket tarihinden alınır.
- **Risk Limit Aşımı Uyarıları:** Limiti aşan cariler.
- **Mutabakat:**
  - **Tek cari:** Yaşlandırma listesinde cariye çift tıklayınca mutabakat mektubu açılır. Cari kartında **Mutabakat Gönder** mektubu PDF ekli e-postayla yollar.
  - **Toplu Mutabakat:** Seçilen tarihte bakiyesi olan tüm carilerin mektuplarını, her biri ayrı sayfada olmak üzere tek bir PDF'te hazırlar.

Ödemesi eşleşmiş faturanın carisi değiştirilemez ve toplamı ödenen tutarın altına indirilemez.

---

## 7. Finans: kasa, banka, çek, POS, döviz

### Tahsilat ve ödeme

Finans → **Tahsilat Fişi** (F2) / **Ödeme Fişi**:

- **Fiş bilgileri:** Kasa, banka ya da POS hesabı, cari, tarih ve tutar girilir. Dövizli hesapta "Kur" boş bırakılırsa fiş tarihindeki kur kullanılır.
- **Faturayı kapatma:** Tutar carinin açık kalemlerine en eskiden başlayarak dağılır. Belirli bir faturayı kapatmak için fiş, fatura listesinden **Tahsilat** / **Ödeme Yap** ile kesilir; önce o fatura kapanır, kalan diğer kalemlere dağılır.
- **Carisiz fiş:** Cari seçilmeyen tahsilat ve ödemeler diğer gelir / gider (649 / 659) olarak muhasebeleşir.

Kasa bakiyesinden fazla ödeme yapılamaz. Bankada sınır kullanılabilir bakiyedir: bakiye − bloke + KMH limiti. İkisi de Sistem Parametreleri'nden değiştirilebilir.

### Banka, virman, döviz

- **Banka Hesapları:** Hesap, para birimi, bloke ve KMH limiti tanımlanır.
- **Virman Fişi:** Kendi hesaplarınız arasında para aktarımı.
- **Döviz Alım / Satım:** TL hesaptan dövizli hesaba (ya da tersi) işlem kuruyla aktarım.
- **Döviz Kasası & Kurlar:** Güncel kurlar burada görülür ve **Kur Güncelle** ile girilir.
  - Kurları **her gün güncelleyin.** Program girilen her günün kurunu saklar.
  - Kur girmeden kesilen dövizli fiş, belge tarihindeki kuru kullanır. O gün kur girilmemişse ondan önce girilen son kur kullanılır.

### Dövizli faturada kur farkı

- **Kur farkı belgesi:** Dövizli fatura, kesildiği kurdan farklı bir kurla ödenirse fark otomatik olarak kur farkı belgesiyle (KFR) cariye yazılır (646 / 656).
- **Ödeme kuru:** Aynı dövizli banka hesabından ödemede hesabın kuru kullanılır. TL kasa / bankadan ödemede fişteki "Kur" alanına girilen işlem kuru (boşsa belge tarihindeki kur) kullanılır.
- **Fatura seçmeden ödeme:** Fatura seçmeden yapılan ödemede de payına düşen dövizli faturalar için kur farkı yazılır. Kısmi ödemede yalnız ödenen döviz için fark çıkar.
- **Kur Farkı Belgeleri:** Oluşan belgeler Finans → Kur Farkı Belgeleri'ndedir.
- **Hesaplanmayan durumlar:** Çek cirosunda ve farklı dövizli hesaptan ödemede (ör. EUR hesaptan USD fatura) kur farkı hesaplanmaz.

### Çek ve senet

Finans → Çek & Senet Bordroları:

- **Alınan evrak:** Girişte müşterinin borcunu düşürür. Sonra:
  - **Tahsil Et:** kasa / bankaya girer.
  - **Ciro Et:** tedarikçiye olan borcumuzdan düşer.
  - **Karşılıksız** ya da **İade:** müşteri yeniden borçlanır.
- **Verilen evrak:** Girişte tedarikçiye olan borcumuzu düşürür. Vadesinde **Öde** ile kasa / bankadan çıkar ya da **İade** edilir.

Düğmeler evrakın o anki durumuna göre açılır.

### Kredi kartı (POS)

- **Tanım:** Finans → POS Tanımları'nda POS'u bağlı TL banka hesabı, komisyon oranı ve valör günüyle tanımlayın.
- **Tahsilat:** Tahsilatta hesap olarak POS'u seçin. Tutar valör gününe kadar 108'de bekler.
- **Bankaya aktarım:** Banka POS Hareketleri → **Vadesi Gelenleri Bankaya Aktar**. Net tutar bankaya, komisyon 653'e yazılır.

### Masraf

Finans → Masraf / Gider Belgeleri → **Yeni Masraf**:

- **Bilgiler:** Kategori, KDV oranı ve ödeme şekli seçilir.
- **Ödeme şekli:** Peşin masraf kasa / bankadan çıkar. Veresiye masraf tedarikçiye borç yazılır.
- **Rapor:** Kategori özeti **Gider Analizi** raporundadır.

---

## 8. Personel ve bordro

Finans → Personel & Bordro grubu.

### Personel kartı

Personel Kartları → **Yeni Personel**:

- **Temel bilgiler:** Sicil, ad soyad, TC, departman, görev, işe giriş, aylık brüt ücret, IBAN.
- **Devreden GV matrahı:** Yıl içinde başka işverenden gelen personel için o yıl önceki işverende oluşan gelir vergisi matrahı girilir.
- **İşten çıkış:** **İşten Çıkış** ile son çalışma günü girilir. Bordrosu ya da avansı olan personel silinemez; çıkış tarihi girilir.

### Netten brüte

Personel Kartları → **Netten Brüt**: İstenen aylık net ücret, yıl ve ay girilir. Program brüt ücreti, kesintileri ve işverene maliyeti gösterir.

Hesap, yıl başından aynı brütle çalışıldığını varsayar. Yıl ilerledikçe gelir vergisi dilimi yükseldiği için aynı net için gereken brüt artar; hangi ay için hesapladığınızı seçin. Bulunan brütü personel kartına girin.

### Avans

Personel Kartları → personeli seçin → **Avans**:

- **Avans ver:** Kasa ya da TL bankadan ödenir, 196 Personel Avansları'na yazılır.
- **Avans iadesi:** Personel avansı nakit geri öderse kullanılır. Yanlış girilen avans da iadeyle düzeltilir.
- **Açık Avans:** Listedeki bu sütun personelin henüz maaştan kesilmemiş avansını gösterir.

### Aylık bordro

1. **Bordro Hesapla:** Yıl ve ay seçilir. O ay çalışan tüm personelin bordrosu hesaplanır; ay içinde giren / çıkanın günü otomatik bulunur.
2. **Satır Düzelt** (Ücret Bordroları ekranında): Personel seçilir ve şunlar girilir:
   - **Çalışılan gün:** İzin ve rapor günleri düşülmüş gün.
   - **Ek ödeme:** Prim ya da fazla mesai (brüt).
   - **Avans Kesintisi:** Maaştan düşülecek avans. Açık avansı aşamaz.
   - **Diğer Kesinti:** İcra, BES gibi kesintiler ve açıklaması.
3. **Kontrol:** **Detay** tüm satırları, **Ücret Pusulası** personel bazında pusulayı gösterir; pusula yazdırılabilir.
4. **Ödeme Yap:** Üç ayrı ödeme yapılır: net maaş (335), gelir + damga vergisi (360), SGK + işsizlik primleri (361). Her biri ayrı kasa / banka ve tarihle girilir. Durum Bekliyor → Kısmi → Ödendi olarak ilerler.
5. **Ödemeyi Geri Al:** Yanlış girilen ödeme geri alınır.

Ödemesi yapılmış bordro düzeltilemez; önce ödemeleri geri alın. Sonraki ayın bordrosu varken önceki ay düzeltilemez, çünkü kümülatif vergi matrahı ona dayanır.

### Bordro parametreleri (yıllık)

Finans → Bordro Parametreleri'nde yıl seçilir:

- **Parametreler:** Asgari ücret, SGK tavan katsayısı, işçi / işveren SGK ve işsizlik oranları, damga vergisi oranı ve gelir vergisi dilimleri.
- **Yeni yıl:** Yeni yılın değerleri o yıl seçilip **Değiştir** ile girilir. Girilmeyen değer önceki yıldan devralınır; "Geçerli Değerin Kaynağı" sütunu değerin nereden geldiğini gösterir.
- **Geçmiş yıllar:** Bir yılı değiştirmek önceki yılların bordrolarını etkilemez.

Yıl içinde değişen oran (ör. Temmuz ara zammı) desteklenmez.

---

## 9. Muhasebe ve dönem sonu

### Otomatik muhasebe

- **Otomatik fiş:** Belgeler muhasebe fişine **kendiliğinden** dönüşür: fatura, iade, tahsilat / ödeme, virman, çek / senet, masraf, sayım, fire, POS, bordro, avans, kur farkı.
- **Yenileme:** Muhasebe ekranları açılırken ya da **Muhasebeleştir / Yenile** ile açık dönemlerin fişleri belgelerden yeniden kurulur.
- **Düzeltme:** Otomatik fiş elle silinemez; düzeltmek için belgeyi düzeltin ya da iptal edin.
- **Mahsup fişi:** Finans → Mahsup Fişi → **Yeni Mahsup Fişi**. Elle kayıt içindir; borç ve alacak eşit olmalıdır.
- **Raporlar:** Hesap Planı, Yevmiye Defteri, Genel Geçici Mizan, Bilanço ve Gelir Tablosu.
  - Bilanço, kapanış fişi beklemeden dönem sonucunu 590 / 591'de gösterir.
  - Yevmiye Defteri varsayılan olarak içinde bulunulan ayı açar.

### Dönem sonu kur değerlemesi

Finans → Dönem Sonu Kur Değerlemesi → **Yeni Değerleme**: Tarih ve değerleme kurları girilir. Açık dövizli fatura kalemleri ve dövizli banka bakiyeleri değerlenir. Fark 646 / 656'ya yazılır ve ertesi gün ters kayıtla geri alınır.

### Dönem kapatma ve yıl devri

- **Dönem kapatma:** Dosya → Çalışma Dönemleri → **Dönemi Kapat / Aç**. Kapalı dönemdeki belgeler değiştirilemez ve iptal edilemez; muhasebe fişleri donar.
- **Yıl devri:** Dosya → Dönem Açılış / Devir → **Dönem Devri Yap**. Geçen yılın kapanış ve yeni yılın açılış fişleri oluşturulur:
  - Gelir tablosu hesapları 690 üzerinden 590 / 591'e kapanır.
  - Bilanço hesapları yeni yıla açılır.
  - Dönem sonucu 570 / 580'e devreder.
  - Geçen yılın dönemleri kapanır.

  Devirden önce geçen yılın tüm belgelerinin girildiğinden ve kur değerlemesinin yapıldığından emin olun.

---

## 10. e-Fatura, e-Arşiv, e-İrsaliye, e-Defter

> Program şu anda e-belgeleri **dosya** olarak üretir. Dosyaları entegratörünüzün portalına siz yüklersiniz; doğrudan GİB / entegratör bağlantısı yoktur.

### Kurulum

1. **Ayarlar:** Sistem → E-Dönüşüm Ayarları. "e-Dönüşüm kullanılıyor: Evet" seçin, seri öneklerini (3 karakter) ve giden klasörünü girin.
2. **Posta kutusu:** e-Fatura mükellefi carilerin kartına e-Fatura / e-İrsaliye posta kutusunu (ör. `urn:mail:defaultpk@example.com`) girin. Posta kutusu olmayan cariye e-Arşiv kesilir.
3. **Şirket adresi:** Şirket kartında ilçe ve il dolu olmalıdır.

### Gönderim

1. **Fatura:** Satış faturasını **Kesinleştir**, sonra fatura listesinden **e-Belge Gönder**.
2. **İrsaliye:** Satış irsaliyesi için **e-İrsaliye Gönder**. Plaka ve şoför sorulur.
3. **Yükleme:** UBL-TR XML dosyası giden klasörüne yazılır (`e-Fatura\`, `e-Arsiv\`, `e-Irsaliye\`). Dosyayı entegratör portalına yükleyin.
4. **Takip:** Satış & Fatura → **e-Belge Giden Kutusu**'nda durum izlenir. Ticari faturanın kabul / red yanıtı da buradan işlenir.

Gönderilen belge değiştirilemez. e-Fatura, alıcı reddetmedikçe iptal edilemez; iade faturası kesilir.

### e-Defter

Finans → e-Defter → **Sonraki Ayı Oluştur**: Biten ayın yevmiye ve büyük defter XBRL dosyaları yazılır ve o ay kayda kapanır. **Klasörü Aç** ile dosyalara ulaşıp imza ve berat için entegratörünüze yükleyin. Aylar sırayla oluşturulur.

---

## 11. Raporlar

- **Yönetici Özet Paneli:**
  - Ciro, kâr, tahsilat ve stok değeri gibi göstergeler, aylık grafikler.
  - Önceki yıl ya da dönemle karşılaştırma yapılabilir.
  - TL / USD / EUR gösterim seçilebilir. Dövizli gösterimde her ay kendi ay sonu kuruyla çevrilir.
- **Satış, alış, kâr / zarar, nakit akışı, envanter, kritik stok, gelir-gider** raporları Raporlar modülündedir.
- **Pivot Rapor Tasarımcısı:**
  - Satır, sütun ve değer alanlarını seçerek kendi özet tablonuzu oluşturursunuz.
  - Beğendiğiniz tasarımı kaydedebilirsiniz; kaydedilenler **Özel Raporlarım**'da durur.
- **Kullanıcı İşlem Logları:** Kim, ne zaman, hangi belgede ne yaptı. Hatalı girişler de "Başarısız" olarak görünür.

Tüm raporlar **Excel'e Aktar** ve **Yazdır / PDF** ile dışa alınabilir.

---

## 12. Yedekleme ve geri yükleme

- **Gece yedeği:** Sunucu bilgisayarda her gece 02:00'de otomatik tam yedek alınır ve doğrulanır. Bilgisayar o saatte kapalıysa ilk açılışta alınır.
  - Sonuç Kullanıcı İşlem Logları'nda ve `C:\ProgramData\KALEMRA\gece_yedek.log` dosyasında görünür.
  - **Dikkat:** Görev, kurulumu yapan kullanıcının Windows oturumu açıkken çalışır.
- **Uygulama içi otomatik yedek:** Program açıkken son yedek "Otomatik yedek aralığı"ndan (varsayılan 24 saat) eskiyse yedek alınır.
- **Elle yedek:** Dosya → **Hızlı Yedek Al** ya da Dosya → Veritabanı Yönetimi → **Yedek Al**.
- **Saklama:** "Yedek saklama süresi"nden (varsayılan 30 gün) eski otomatik yedekler silinir. En yeni 7 yedek her durumda kalır.
- **Yedeği başka yere kopyalayın:** Yedekler sunucunun diskindedir. Disk arızasına karşı yedek klasörünü düzenli olarak harici diske ya da başka bir bilgisayara kopyalayın.
- **Geri yükleme:** Dosya → Veritabanı Yönetimi → listeden yedeği seçip **Seçili Yedeğe Geri Dön** (ya da bir `.bak` dosyası seçin).
  - Geri yüklemeden önce mevcut halin güvenlik yedeği otomatik alınır.
  - **Yedekten sonra girilen tüm kayıtlar kaybolur.**
  - Diğer kullanıcıların açık oturumları kapanır.

---

## 13. Sık görülen uyarılar ve çözümleri

| Uyarı | Neden | Ne yapmalı |
|---|---|---|
| Açılışta **Bağlantı Ayarları** penceresi açılıyor | Sunucuya ulaşılamıyor | Sunucu bilgisayarının ve SQL Server hizmetinin açık olduğunu, ağ bağlantısını kontrol edin; **Bağlantıyı Sına** |
| "… dönemi kapalı" / "… tanımlı bir çalışma dönemine ait değil" | Belge tarihi kapalı ya da açılmamış döneme düşüyor | Tarihi düzeltin ya da yöneticiden dönemi açmasını isteyin (yeni yılda yeni dönem açılmalı) |
| "… depoda yeterli stok yok" | Çıkış miktarı depodaki stoktan fazla | Önce alış / sevk / sayım girin; ya da eksi stoğa izin verin (Sistem Parametreleri) |
| "… bakiyesi yetersiz" / "kullanılabilir bakiye yetersiz" | Ödeme bakiyeyi aşıyor | Önce tahsilat ya da virman girin |
| Risk limiti aşıldı | Müşterinin bakiyesi risk limitini geçiyor | Yetkili kullanıcı onaylar ya da cari kartında limit artırılır |
| "… için kur girilmeli" | O dövizin hiç kuru girilmemiş | Finans → Döviz Kasası & Kurlar → **Kur Güncelle** |
| "Belge siz açtıktan sonra başka bir kullanıcı tarafından değiştirildi" | Aynı belgeyi iki kişi düzenledi | Değişiklikleriniz kaydedilmedi; belgeyi kapatıp yeniden açın ve tekrar girin |
| "… sonraki bir belgeye aktarılmış; değiştirilemez" | Sipariş / irsaliye faturaya aktarılmış | Önce sonraki belgeyi iptal edin |
| "… e-Fatura olarak gönderildi; değiştirilemez" | Gönderilmiş e-belge | İade faturası kesin |
| "Ödemesi yapılmış bordro düzeltilemez" | Bordro ödemesi girilmiş | Ücret Bordroları → **Ödemeyi Geri Al**, sonra düzeltin |
| "Avans kesintisi … açık avansı aşamaz" | Kesilen avans verilenden fazla | Önce **Avans** ile avansı girin ya da tutarı düşürün |
| "'…' modülüne erişim yetkiniz yok" | Rolünüzde yetki yok | Yöneticinizden rol yetkisi isteyin |
| Hesap kilitlendi | 5 hatalı şifre denemesi | 15 dakika bekleyin ya da yönetici **Şifre Sıfırla** |

---

## 14. Klavye kısayolları

| Tuş | Nerede | İşlev |
|---|---|---|
| F1 | Dosya sekmesi | Şirket Tanımları |
| F2 | Satın Alma / Satış & Fatura / Stok & Depo / Cari Hesaplar / Finans sekmesi | Yeni Talep / Yeni Fatura / Yeni Stok Kartı / Yeni Cari Kart / Tahsilat Fişi |
| F4 | Cari kartları / Stok kartları | Hesap Ekstresi / Hareket Göster |
| F10 | Belge ekranı | Stok seçme rehberi |
| Insert | Belge ekranı | Satır ekle |
| Delete | Belge satırları | Satır sil |
| Ctrl+S | Belge ekranı, Şirket Tanımları | Kaydet |
| Ctrl+P | Belge ekranı | Yazdır / PDF önizleme |
| Enter | Giriş ekranı | Kullanıcı adından şifreye geçer, şifrede giriş yapar |

F1 ve F2, şeritte o anda açık olan sekmenin düğmesini çalıştırır.
