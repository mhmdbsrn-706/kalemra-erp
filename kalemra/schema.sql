-- KALEMRA ERP şeması (SQL Server). Batch ayırıcı: tek satırda GO.
CREATE TABLE sirket (
    id INT IDENTITY PRIMARY KEY,
    unvan NVARCHAR(200) NOT NULL,
    vergi_dairesi NVARCHAR(100), vergi_no NVARCHAR(20), ticaret_sicil NVARCHAR(30),
    adres NVARCHAR(300), telefon NVARCHAR(30), eposta NVARCHAR(100)
);
CREATE TABLE sube (id INT IDENTITY PRIMARY KEY, ad NVARCHAR(100) NOT NULL UNIQUE);
CREATE TABLE depo (id INT IDENTITY PRIMARY KEY, ad NVARCHAR(100) NOT NULL UNIQUE, sube_id INT REFERENCES sube(id));
CREATE TABLE donem (
    id INT IDENTITY PRIMARY KEY, ad NVARCHAR(60) NOT NULL,
    baslangic DATE NOT NULL, bitis DATE NOT NULL, durum NVARCHAR(20) NOT NULL DEFAULT N'AÇIK'
);
CREATE TABLE doviz_kur (doviz NVARCHAR(3) PRIMARY KEY, kur DECIMAL(18,4) NOT NULL);

CREATE TABLE rol (id INT IDENTITY PRIMARY KEY, ad NVARCHAR(60) NOT NULL UNIQUE, tanim NVARCHAR(200));
CREATE TABLE kullanici (
    id INT IDENTITY PRIMARY KEY,
    kullanici_adi NVARCHAR(50) NOT NULL UNIQUE,
    ad_soyad NVARCHAR(100) NOT NULL,
    sifre_hash NVARCHAR(200) NOT NULL,
    rol_id INT NOT NULL REFERENCES rol(id),
    sube_id INT REFERENCES sube(id),
    aktif BIT NOT NULL DEFAULT 1
);
CREATE TABLE yetki (
    rol_id INT NOT NULL REFERENCES rol(id),
    ekran NVARCHAR(100) NOT NULL,
    okuma BIT NOT NULL DEFAULT 0, yazma BIT NOT NULL DEFAULT 0, guncelleme BIT NOT NULL DEFAULT 0,
    silme BIT NOT NULL DEFAULT 0, onay BIT NOT NULL DEFAULT 0,
    ozel_ad NVARCHAR(60), ozel BIT NOT NULL DEFAULT 0,
    PRIMARY KEY (rol_id, ekran)
);
CREATE TABLE islem_log (
    id INT IDENTITY PRIMARY KEY,
    tarih DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    kullanici_id INT REFERENCES kullanici(id),
    modul NVARCHAR(50), belge NVARCHAR(50), islem NVARCHAR(200), durum NVARCHAR(30)
);

CREATE TABLE cari (
    id INT IDENTITY PRIMARY KEY,
    kod NVARCHAR(20) NOT NULL UNIQUE,
    unvan NVARCHAR(200) NOT NULL,
    tur NVARCHAR(30) NOT NULL,
    telefon NVARCHAR(30), sehir NVARCHAR(50), adres NVARCHAR(300),
    vergi_dairesi NVARCHAR(100), vergi_no NVARCHAR(20),
    risk_limiti DECIMAL(18,2) NOT NULL DEFAULT 0,
    aktif BIT NOT NULL DEFAULT 1
);
CREATE TABLE cari_hareket (
    id INT IDENTITY PRIMARY KEY,
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL, belge_no NVARCHAR(30), aciklama NVARCHAR(200),
    borc DECIMAL(18,2) NOT NULL DEFAULT 0, alacak DECIMAL(18,2) NOT NULL DEFAULT 0
);
CREATE INDEX ix_cari_hareket_belge ON cari_hareket(belge_no);

CREATE TABLE stok (
    id INT IDENTITY PRIMARY KEY,
    kod NVARCHAR(20) NOT NULL UNIQUE,
    ad NVARCHAR(200) NOT NULL,
    kategori NVARCHAR(60), birim NVARCHAR(20) NOT NULL DEFAULT N'Adet',
    kritik DECIMAL(18,3) NOT NULL DEFAULT 0,
    birim_maliyet DECIMAL(18,4) NOT NULL DEFAULT 0,
    satis_fiyati DECIMAL(18,4) NOT NULL DEFAULT 0,
    kdv INT NOT NULL DEFAULT 20,
    barkod NVARCHAR(40)
);
CREATE TABLE stok_hareket (
    id INT IDENTITY PRIMARY KEY,
    stok_id INT NOT NULL REFERENCES stok(id),
    depo_id INT NOT NULL REFERENCES depo(id),
    tarih DATE NOT NULL, belge_no NVARCHAR(30), aciklama NVARCHAR(200),
    giris DECIMAL(18,3) NOT NULL DEFAULT 0, cikis DECIMAL(18,3) NOT NULL DEFAULT 0,
    birim_fiyat DECIMAL(18,4) NOT NULL DEFAULT 0
);
CREATE INDEX ix_stok_hareket_belge ON stok_hareket(belge_no);

CREATE TABLE fatura (
    id INT IDENTITY PRIMARY KEY,
    tip CHAR(1) NOT NULL CHECK (tip IN ('S', 'A')),
    no NVARCHAR(30) NOT NULL UNIQUE,
    belge_no NVARCHAR(30),
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL, vade DATE,
    depo_id INT NOT NULL REFERENCES depo(id),
    doviz NVARCHAR(3) NOT NULL DEFAULT 'TRY',
    odeme_sarti NVARCHAR(60), fatura_turu NVARCHAR(60), aciklama NVARCHAR(1000),
    durum NVARCHAR(30) NOT NULL DEFAULT N'Kaydedildi',
    ara_toplam DECIMAL(18,2) NOT NULL, iskonto DECIMAL(18,2) NOT NULL,
    kdv DECIMAL(18,2) NOT NULL, genel_toplam DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE TABLE fatura_satir (
    id INT IDENTITY PRIMARY KEY,
    fatura_id INT NOT NULL REFERENCES fatura(id) ON DELETE CASCADE,
    sira INT NOT NULL,
    stok_id INT NOT NULL REFERENCES stok(id),
    miktar DECIMAL(18,3) NOT NULL, birim_fiyat DECIMAL(18,4) NOT NULL,
    isk DECIMAL(5,2) NOT NULL DEFAULT 0, kdv_oran INT NOT NULL DEFAULT 20
);

CREATE TABLE kasa (id INT IDENTITY PRIMARY KEY, ad NVARCHAR(100) NOT NULL, doviz NVARCHAR(3) NOT NULL DEFAULT 'TRY');
CREATE TABLE banka_hesap (
    id INT IDENTITY PRIMARY KEY,
    banka NVARCHAR(100) NOT NULL, sube NVARCHAR(100), tur NVARCHAR(60),
    iban NVARCHAR(40) NOT NULL UNIQUE, doviz NVARCHAR(3) NOT NULL DEFAULT 'TRY',
    blokeli DECIMAL(18,2) NOT NULL DEFAULT 0
);
-- hesap_tip: K = kasa, B = banka
CREATE TABLE finans_hareket (
    id INT IDENTITY PRIMARY KEY,
    tarih DATE NOT NULL,
    hesap_tip CHAR(1) NOT NULL CHECK (hesap_tip IN ('K', 'B')),
    hesap_id INT NOT NULL,
    cari_id INT REFERENCES cari(id),
    belge_no NVARCHAR(30), aciklama NVARCHAR(200),
    giris DECIMAL(18,2) NOT NULL DEFAULT 0, cikis DECIMAL(18,2) NOT NULL DEFAULT 0
);
CREATE TABLE cek_senet (
    id INT IDENTITY PRIMARY KEY,
    tip NVARCHAR(10) NOT NULL CHECK (tip IN (N'Alınan', N'Verilen')),
    no NVARCHAR(30), cari_id INT NOT NULL REFERENCES cari(id),
    vade DATE NOT NULL, tutar DECIMAL(18,2) NOT NULL,
    durum NVARCHAR(20) NOT NULL DEFAULT N'Portföyde'
);
GO
CREATE VIEW v_cari AS
SELECT c.*, ISNULL(h.borc, 0) AS borc, ISNULL(h.alacak, 0) AS alacak,
       ISNULL(h.borc, 0) - ISNULL(h.alacak, 0) AS bakiye
FROM cari c
OUTER APPLY (SELECT SUM(borc) borc, SUM(alacak) alacak FROM cari_hareket WHERE cari_id = c.id) h
GO
CREATE VIEW v_stok AS
SELECT s.*, ISNULL(h.miktar, 0) AS miktar, ISNULL(h.miktar, 0) * s.birim_maliyet AS deger
FROM stok s
OUTER APPLY (SELECT SUM(giris - cikis) miktar FROM stok_hareket WHERE stok_id = s.id) h
GO
CREATE VIEW v_banka AS
SELECT b.*, ISNULL(h.giris, 0) AS giris, ISNULL(h.cikis, 0) AS cikis,
       ISNULL(h.giris, 0) - ISNULL(h.cikis, 0) AS bakiye,
       (ISNULL(h.giris, 0) - ISNULL(h.cikis, 0)) * ISNULL(k.kur, 1) AS bakiye_tl
FROM banka_hesap b
LEFT JOIN doviz_kur k ON k.doviz = b.doviz
OUTER APPLY (SELECT SUM(giris) giris, SUM(cikis) cikis FROM finans_hareket
             WHERE hesap_tip = 'B' AND hesap_id = b.id) h
GO
CREATE VIEW v_kasa AS
SELECT k.*, ISNULL(h.giris, 0) - ISNULL(h.cikis, 0) AS bakiye
FROM kasa k
OUTER APPLY (SELECT SUM(giris) giris, SUM(cikis) cikis FROM finans_hareket
             WHERE hesap_tip = 'K' AND hesap_id = k.id) h
