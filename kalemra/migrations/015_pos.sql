-- POS: kredi kartı tahsilatı önce 108'de bekler, valör günü komisyon düşülerek bağlı banka hesabına aktarılır.
CREATE TABLE pos_tanim (
    id INT IDENTITY PRIMARY KEY,
    ad NVARCHAR(100) NOT NULL UNIQUE,
    banka_hesap_id INT NOT NULL REFERENCES banka_hesap(id),
    komisyon DECIMAL(5,2) NOT NULL DEFAULT 0 CHECK (komisyon BETWEEN 0 AND 100),
    valor_gun INT NOT NULL DEFAULT 0 CHECK (valor_gun BETWEEN 0 AND 365),
    aktif BIT NOT NULL DEFAULT 1
);
CREATE TABLE pos_hareket (
    id INT IDENTITY PRIMARY KEY,
    no NVARCHAR(30) NOT NULL UNIQUE,
    pos_id INT NOT NULL REFERENCES pos_tanim(id),
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL,
    tutar DECIMAL(18,2) NOT NULL CHECK (tutar > 0),
    komisyon DECIMAL(18,2) NOT NULL DEFAULT 0,
    valor DATE NOT NULL,
    durum NVARCHAR(20) NOT NULL DEFAULT N'Bekliyor' CHECK (durum IN (N'Bekliyor', N'Hesaba Geçti', N'İptal')),
    aktarim_no NVARCHAR(30) NULL,
    aktarim_tarihi DATE NULL,
    aciklama NVARCHAR(200),
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE INDEX ix_pos_hareket_valor ON pos_hareket(durum, valor);
INSERT INTO hesap (kod, ad)
SELECT k, a FROM (VALUES ('108', N'Diğer Hazır Değerler (POS)'), ('653', N'Komisyon Giderleri (-)')) v(k, a)
WHERE NOT EXISTS (SELECT 1 FROM hesap WHERE kod = v.k);
