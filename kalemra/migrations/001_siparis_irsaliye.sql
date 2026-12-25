-- Sipariş → İrsaliye → Fatura akışı.
-- Sipariş stok/cari hareketi üretmez. İrsaliye stoğu hareket ettirir.
-- İrsaliyeden gelen fatura satırı stoğa tekrar işlenmez.
CREATE TABLE siparis (
    id INT IDENTITY PRIMARY KEY,
    tip CHAR(1) NOT NULL CHECK (tip IN ('S', 'A')),
    no NVARCHAR(30) NOT NULL UNIQUE,
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL, teslim_tarihi DATE,
    depo_id INT NOT NULL REFERENCES depo(id),
    odeme_sarti NVARCHAR(60), aciklama NVARCHAR(1000),
    iptal BIT NOT NULL DEFAULT 0,
    ara_toplam DECIMAL(18,2) NOT NULL, iskonto DECIMAL(18,2) NOT NULL,
    kdv DECIMAL(18,2) NOT NULL, genel_toplam DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE TABLE siparis_satir (
    id INT IDENTITY PRIMARY KEY,
    siparis_id INT NOT NULL REFERENCES siparis(id) ON DELETE CASCADE,
    sira INT NOT NULL,
    stok_id INT NOT NULL REFERENCES stok(id),
    miktar DECIMAL(18,3) NOT NULL, birim_fiyat DECIMAL(18,4) NOT NULL,
    isk DECIMAL(5,2) NOT NULL DEFAULT 0, kdv_oran INT NOT NULL DEFAULT 20
);
CREATE TABLE irsaliye (
    id INT IDENTITY PRIMARY KEY,
    tip CHAR(1) NOT NULL CHECK (tip IN ('S', 'A')),
    no NVARCHAR(30) NOT NULL UNIQUE,
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL,
    depo_id INT NOT NULL REFERENCES depo(id),
    aciklama NVARCHAR(1000),
    ara_toplam DECIMAL(18,2) NOT NULL, iskonto DECIMAL(18,2) NOT NULL,
    kdv DECIMAL(18,2) NOT NULL, genel_toplam DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE TABLE irsaliye_satir (
    id INT IDENTITY PRIMARY KEY,
    irsaliye_id INT NOT NULL REFERENCES irsaliye(id) ON DELETE CASCADE,
    sira INT NOT NULL,
    stok_id INT NOT NULL REFERENCES stok(id),
    miktar DECIMAL(18,3) NOT NULL, birim_fiyat DECIMAL(18,4) NOT NULL,
    isk DECIMAL(5,2) NOT NULL DEFAULT 0, kdv_oran INT NOT NULL DEFAULT 20,
    siparis_satir_id INT REFERENCES siparis_satir(id)
);
ALTER TABLE fatura_satir ADD
    siparis_satir_id INT REFERENCES siparis_satir(id),
    irsaliye_satir_id INT REFERENCES irsaliye_satir(id);
GO
-- teslim: irsaliyeyle ya da doğrudan faturayla karşılanan miktar
CREATE VIEW v_siparis_satir AS
SELECT ss.*, ISNULL(i.m, 0) + ISNULL(f.m, 0) AS teslim,
       ss.miktar - ISNULL(i.m, 0) - ISNULL(f.m, 0) AS kalan
FROM siparis_satir ss
OUTER APPLY (SELECT SUM(miktar) m FROM irsaliye_satir WHERE siparis_satir_id = ss.id) i
OUTER APPLY (SELECT SUM(miktar) m FROM fatura_satir WHERE siparis_satir_id = ss.id) f
GO
CREATE VIEW v_siparis AS
SELECT s.*, c.kod AS cari_kod, c.unvan, d.ad AS depo, t.miktar, t.teslim,
       CASE WHEN s.iptal = 1 THEN N'İptal'
            WHEN ISNULL(t.teslim, 0) = 0 THEN N'Açık'
            WHEN t.kalan > 0 THEN N'Kısmi Teslim'
            ELSE N'Tamamlandı' END AS durum
FROM siparis s
JOIN cari c ON c.id = s.cari_id
JOIN depo d ON d.id = s.depo_id
OUTER APPLY (SELECT SUM(miktar) miktar, SUM(teslim) teslim,
                    SUM(CASE WHEN kalan > 0 THEN kalan ELSE 0 END) kalan
             FROM v_siparis_satir WHERE siparis_id = s.id) t
GO
CREATE VIEW v_irsaliye_satir AS
SELECT s.*, ISNULL(f.m, 0) AS faturalanan, s.miktar - ISNULL(f.m, 0) AS kalan
FROM irsaliye_satir s
OUTER APPLY (SELECT SUM(miktar) m FROM fatura_satir WHERE irsaliye_satir_id = s.id) f
GO
CREATE VIEW v_irsaliye AS
SELECT i.*, c.kod AS cari_kod, c.unvan, d.ad AS depo, t.miktar,
       CASE WHEN ISNULL(t.faturalanan, 0) = 0 THEN N'Faturalanmadı'
            WHEN t.kalan > 0 THEN N'Kısmi Faturalandı'
            ELSE N'Faturalandı' END AS durum
FROM irsaliye i
JOIN cari c ON c.id = i.cari_id
JOIN depo d ON d.id = i.depo_id
OUTER APPLY (SELECT SUM(miktar) miktar, SUM(faturalanan) faturalanan,
                    SUM(CASE WHEN kalan > 0 THEN kalan ELSE 0 END) kalan
             FROM v_irsaliye_satir WHERE irsaliye_id = i.id) t
