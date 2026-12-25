-- Satın alma talebi (onay akışlı) ve iade faturaları.
-- Talep stok/cari hareketi üretmez. Onaylanan talep siparişe aktarılır.
-- İade faturası fatura tablosunda iade = 1 ile tutulur; stok ve cariyi ters yönde işler.
CREATE TABLE talep (
    id INT IDENTITY PRIMARY KEY,
    tip CHAR(1) NOT NULL DEFAULT 'A' CHECK (tip = 'A'),
    no NVARCHAR(30) NOT NULL UNIQUE,
    cari_id INT REFERENCES cari(id),  -- önerilen tedarikçi (isteğe bağlı)
    tarih DATE NOT NULL, ihtiyac_tarihi DATE,
    depo_id INT NOT NULL REFERENCES depo(id),
    aciklama NVARCHAR(1000),
    onay_durum NVARCHAR(20) NOT NULL DEFAULT N'Taslak'
        CHECK (onay_durum IN (N'Taslak', N'Onay Bekliyor', N'Onaylandı', N'Reddedildi')),
    onaylayan_id INT REFERENCES kullanici(id), onay_tarihi DATETIME2, ret_nedeni NVARCHAR(300),
    ara_toplam DECIMAL(18,2) NOT NULL, iskonto DECIMAL(18,2) NOT NULL,
    kdv DECIMAL(18,2) NOT NULL, genel_toplam DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE TABLE talep_satir (
    id INT IDENTITY PRIMARY KEY,
    talep_id INT NOT NULL REFERENCES talep(id) ON DELETE CASCADE,
    sira INT NOT NULL,
    stok_id INT NOT NULL REFERENCES stok(id),
    miktar DECIMAL(18,3) NOT NULL, birim_fiyat DECIMAL(18,4) NOT NULL,  -- tahmini fiyat
    isk DECIMAL(5,2) NOT NULL DEFAULT 0, kdv_oran INT NOT NULL DEFAULT 20
);
ALTER TABLE siparis_satir ADD talep_satir_id INT REFERENCES talep_satir(id);
ALTER TABLE fatura ADD iade BIT NOT NULL DEFAULT 0;
ALTER TABLE fatura_satir ADD iade_satir_id INT REFERENCES fatura_satir(id);
GO
-- yeni kolonlar * ile seçen view'lara yansısın
EXEC sp_refreshview 'v_siparis_satir';
EXEC sp_refreshview 'v_siparis';
GO
-- iptal edilen siparişin karşılanmamış kısmı talebe geri döner
CREATE VIEW v_talep_satir AS
SELECT t.*, ISNULL(s.m, 0) AS siparislenen, t.miktar - ISNULL(s.m, 0) AS kalan
FROM talep_satir t
OUTER APPLY (SELECT SUM(CASE WHEN sp.iptal = 1 THEN v.teslim ELSE v.miktar END) m
             FROM v_siparis_satir v JOIN siparis sp ON sp.id = v.siparis_id
             WHERE v.talep_satir_id = t.id) s
GO
CREATE VIEW v_talep AS
SELECT t.*, c.kod AS cari_kod, c.unvan, d.ad AS depo, k.ad_soyad AS talep_eden, x.miktar,
       CASE WHEN t.onay_durum <> N'Onaylandı' THEN t.onay_durum
            WHEN ISNULL(x.siparislenen, 0) = 0 THEN N'Onaylandı'
            WHEN x.kalan > 0 THEN N'Kısmi Siparişleşti'
            ELSE N'Siparişleşti' END AS durum
FROM talep t
LEFT JOIN cari c ON c.id = t.cari_id
JOIN depo d ON d.id = t.depo_id
LEFT JOIN kullanici k ON k.id = t.kullanici_id
OUTER APPLY (SELECT SUM(miktar) miktar, SUM(siparislenen) siparislenen,
                    SUM(CASE WHEN kalan > 0 THEN kalan ELSE 0 END) kalan
             FROM v_talep_satir WHERE talep_id = t.id) x
GO
CREATE VIEW v_fatura_satir AS
SELECT fs.*, ISNULL(i.m, 0) AS iade_edilen, fs.miktar - ISNULL(i.m, 0) AS kalan
FROM fatura_satir fs
OUTER APPLY (SELECT SUM(miktar) m FROM fatura_satir WHERE iade_satir_id = fs.id) i
GO
CREATE VIEW v_fatura AS
SELECT f.*, c.kod AS cari_kod, c.unvan, d.ad AS depo
FROM fatura f JOIN cari c ON c.id = f.cari_id JOIN depo d ON d.id = f.depo_id
