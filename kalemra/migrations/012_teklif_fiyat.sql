-- Teklifler (satış: müşteriye verilen; alış: tedarikçiden alınan), fiyat listeleri.
-- Teklif stok/cari hareketi üretmez; kabul edilen kısmı siparişe aktarılır.
CREATE TABLE teklif (
    id INT IDENTITY PRIMARY KEY,
    tip CHAR(1) NOT NULL CHECK (tip IN ('S', 'A')),
    no NVARCHAR(30) NOT NULL UNIQUE,
    belge_no NVARCHAR(30),                      -- tedarikçinin teklif numarası
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL, gecerlilik DATE,
    depo_id INT NOT NULL REFERENCES depo(id),
    odeme_sarti NVARCHAR(60), aciklama NVARCHAR(1000),
    reddedildi BIT NOT NULL DEFAULT 0, ret_nedeni NVARCHAR(300),
    ara_toplam DECIMAL(18,2) NOT NULL, iskonto DECIMAL(18,2) NOT NULL,
    kdv DECIMAL(18,2) NOT NULL, genel_toplam DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE TABLE teklif_satir (
    id INT IDENTITY PRIMARY KEY,
    teklif_id INT NOT NULL REFERENCES teklif(id) ON DELETE CASCADE,
    sira INT NOT NULL,
    stok_id INT NOT NULL REFERENCES stok(id),
    miktar DECIMAL(18,3) NOT NULL, birim_fiyat DECIMAL(18,4) NOT NULL,
    isk DECIMAL(5,2) NOT NULL DEFAULT 0, kdv_oran INT NOT NULL DEFAULT 20
);
ALTER TABLE siparis_satir ADD teklif_satir_id INT REFERENCES teklif_satir(id);

CREATE TABLE fiyat_listesi (
    id INT IDENTITY PRIMARY KEY,
    ad NVARCHAR(100) NOT NULL UNIQUE,
    tip CHAR(1) NOT NULL CHECK (tip IN ('S', 'A')),
    baslangic DATE NULL, bitis DATE NULL,
    aktif BIT NOT NULL DEFAULT 1
);
CREATE TABLE fiyat_listesi_satir (
    liste_id INT NOT NULL REFERENCES fiyat_listesi(id) ON DELETE CASCADE,
    stok_id INT NOT NULL REFERENCES stok(id),
    fiyat DECIMAL(18,4) NOT NULL CHECK (fiyat >= 0),
    isk DECIMAL(5,2) NOT NULL DEFAULT 0 CHECK (isk BETWEEN 0 AND 100),
    PRIMARY KEY (liste_id, stok_id)
);
ALTER TABLE cari ADD fiyat_listesi_id INT NULL REFERENCES fiyat_listesi(id);
GO
EXEC sp_refreshview 'v_cari';
EXEC sp_refreshview 'v_siparis_satir';
EXEC sp_refreshview 'v_siparis';
GO
-- iptal edilen siparişin teslim edilmemiş kısmı teklife geri döner
CREATE VIEW v_teklif_satir AS
SELECT t.*, ISNULL(s.m, 0) AS siparislenen, t.miktar - ISNULL(s.m, 0) AS kalan
FROM teklif_satir t
OUTER APPLY (SELECT SUM(CASE WHEN sp.iptal = 1 THEN v.teslim ELSE v.miktar END) m
             FROM v_siparis_satir v JOIN siparis sp ON sp.id = v.siparis_id
             WHERE v.teklif_satir_id = t.id) s
GO
CREATE VIEW v_teklif AS
SELECT t.*, c.kod AS cari_kod, c.unvan, d.ad AS depo, x.miktar,
       CASE WHEN t.reddedildi = 1 THEN N'Reddedildi'
            WHEN x.kalan <= 0 THEN N'Siparişleşti'
            WHEN ISNULL(x.siparislenen, 0) > 0 THEN N'Kısmi Siparişleşti'
            WHEN t.gecerlilik < CAST(GETDATE() AS DATE) THEN N'Süresi Doldu'
            ELSE N'Açık' END AS durum
FROM teklif t
JOIN cari c ON c.id = t.cari_id
JOIN depo d ON d.id = t.depo_id
OUTER APPLY (SELECT SUM(miktar) miktar, SUM(siparislenen) siparislenen,
                    SUM(CASE WHEN kalan > 0 THEN kalan ELSE 0 END) kalan
             FROM v_teklif_satir WHERE teklif_id = t.id) x
