-- Personel kartları ve aylık ücret bordrosu (tahakkuk 770 / 335-360-361, ödemeler kasa / bankadan).
CREATE TABLE personel (
    id INT IDENTITY PRIMARY KEY,
    sicil NVARCHAR(20) NOT NULL UNIQUE,
    tc CHAR(11) NULL,
    ad_soyad NVARCHAR(100) NOT NULL,
    departman_id INT NULL REFERENCES departman(id),
    gorev NVARCHAR(60) NULL,
    giris DATE NOT NULL,
    cikis DATE NULL,
    brut DECIMAL(18,2) NOT NULL CHECK (brut >= 0),
    iban NVARCHAR(34) NULL,
    olusturma DATETIME2 NOT NULL DEFAULT SYSDATETIME()
);
GO
CREATE TABLE bordro (
    id INT IDENTITY PRIMARY KEY,
    no NVARCHAR(30) NOT NULL UNIQUE,
    yil INT NOT NULL, ay INT NOT NULL CHECK (ay BETWEEN 1 AND 12),
    tarih DATE NOT NULL,
    net_odeme_no NVARCHAR(30) NULL, vergi_odeme_no NVARCHAR(30) NULL, sgk_odeme_no NVARCHAR(30) NULL,
    olusturma DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    kullanici_id INT NULL REFERENCES kullanici(id),
    CONSTRAINT uq_bordro_donem UNIQUE (yil, ay)
);
GO
CREATE TABLE bordro_satir (
    id INT IDENTITY PRIMARY KEY,
    bordro_id INT NOT NULL REFERENCES bordro(id) ON DELETE CASCADE,
    personel_id INT NOT NULL REFERENCES personel(id),
    gun INT NOT NULL,
    brut DECIMAL(18,2) NOT NULL, sgk_matrah DECIMAL(18,2) NOT NULL,
    sgk_isci DECIMAL(18,2) NOT NULL, issizlik_isci DECIMAL(18,2) NOT NULL,
    gv_matrah DECIMAL(18,2) NOT NULL, kum_matrah DECIMAL(18,2) NOT NULL,
    gelir_vergisi DECIMAL(18,2) NOT NULL, gv_istisna DECIMAL(18,2) NOT NULL,
    damga DECIMAL(18,2) NOT NULL, dv_istisna DECIMAL(18,2) NOT NULL,
    net DECIMAL(18,2) NOT NULL,
    sgk_isveren DECIMAL(18,2) NOT NULL, issizlik_isveren DECIMAL(18,2) NOT NULL,
    CONSTRAINT uq_bordro_personel UNIQUE (bordro_id, personel_id)
);
GO
IF NOT EXISTS (SELECT 1 FROM hesap WHERE kod = '335') INSERT INTO hesap (kod, ad) VALUES ('335', N'Personele Borçlar');
IF NOT EXISTS (SELECT 1 FROM hesap WHERE kod = '361') INSERT INTO hesap (kod, ad) VALUES ('361', N'Ödenecek Sosyal Güvenlik Kesintileri');
-- mevcut roller: bordro yetkisi Banka & Kasa yetkisinden kopyalanır (yeni kurulumda seed ekler)
INSERT INTO yetki (rol_id, ekran, okuma, yazma, guncelleme, silme, onay, ozel_ad, ozel)
SELECT rol_id, N'Finans - Personel & Bordro', okuma, yazma, guncelleme, silme, onay, N'Bordro Ödemesi Yapabilir', ozel
FROM yetki y WHERE ekran = N'Finans - Banka & Kasa'
  AND NOT EXISTS (SELECT 1 FROM yetki z WHERE z.rol_id = y.rol_id AND z.ekran = N'Finans - Personel & Bordro');
