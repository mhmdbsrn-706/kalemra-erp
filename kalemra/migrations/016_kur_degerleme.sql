-- Dönem sonu kur değerlemesi: açık dövizli fatura kalemleri ve dövizli banka bakiyeleri değerleme kuruyla TL'ye
-- çevrilir; fark 646 / 656'ya yazılır, ertesi gün ters kayıtla geri alınır. Tutarlar değerleme anında dondurulur.
CREATE TABLE kur_degerleme (
    id INT IDENTITY PRIMARY KEY,
    no NVARCHAR(30) NOT NULL UNIQUE,
    tarih DATE NOT NULL,
    kurlar NVARCHAR(200) NOT NULL,
    olusturma DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    kullanici_id INT REFERENCES kullanici(id)
);
-- tutar: değerlenen hesaba (120 / 320 / 102) yazılan tutar, + borç (lehimize, 646), - alacak (aleyhimize, 656)
CREATE TABLE kur_degerleme_satir (
    id INT IDENTITY PRIMARY KEY,
    degerleme_id INT NOT NULL REFERENCES kur_degerleme(id) ON DELETE CASCADE,
    tur NVARCHAR(10) NOT NULL CHECK (tur IN ('cari', 'banka')),
    belge_no NVARCHAR(30) NULL,
    cari_id INT NULL REFERENCES cari(id),
    banka_id INT NULL REFERENCES banka_hesap(id),
    doviz NVARCHAR(3) NOT NULL,
    doviz_tutar DECIMAL(18,2) NOT NULL,
    eski_kur DECIMAL(18,6) NULL,
    kur DECIMAL(18,6) NOT NULL,
    defter_tl DECIMAL(18,2) NOT NULL,
    degerli_tl DECIMAL(18,2) NOT NULL,
    tutar DECIMAL(18,2) NOT NULL
);
