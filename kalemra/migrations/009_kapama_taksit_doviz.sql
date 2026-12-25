-- Açık kalem eşleştirmesi: carinin borç kalemi (fatura, ödeme, çek cirosu...) ile alacak kalemi (tahsilat, iade,
-- alış faturası...) belge numarasıyla eşlenir. Kalem = (cari_id, belge_no) için SUM(borc - alacak).
CREATE TABLE kapama (
    id INT IDENTITY PRIMARY KEY,
    cari_id INT NOT NULL REFERENCES cari(id),
    borc_no NVARCHAR(30) NOT NULL,
    alacak_no NVARCHAR(30) NOT NULL,
    tutar DECIMAL(18,2) NOT NULL CHECK (tutar > 0),
    tarih DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE INDEX ix_kapama_borc ON kapama(cari_id, borc_no);
CREATE INDEX ix_kapama_alacak ON kapama(cari_id, alacak_no);
CREATE INDEX ix_cari_hareket_cari ON cari_hareket(cari_id, belge_no);

-- Taksit planı: fatura numarasına bağlıdır (fatura güncellenince id değişir, numara değişmez)
CREATE TABLE fatura_taksit (
    fatura_no NVARCHAR(30) NOT NULL,
    sira INT NOT NULL,
    vade DATE NOT NULL,
    tutar DECIMAL(18,2) NOT NULL CHECK (tutar > 0),
    PRIMARY KEY (fatura_no, sira)
);

-- Dövizli fatura: tutar kolonları TL'dir (raporlar değişmez); kur ve döviz genel toplamı ayrıca saklanır
ALTER TABLE fatura ADD kur DECIMAL(18,6) NOT NULL CONSTRAINT DF_fatura_kur DEFAULT 1,
                       doviz_toplam DECIMAL(18,2) NULL;
ALTER TABLE fatura_satir ADD doviz_fiyat DECIMAL(18,4) NULL;
GO
CREATE VIEW v_cari_kalem AS
WITH k AS (SELECT cari_id, belge_no, MIN(tarih) tarih, SUM(borc - alacak) net
           FROM cari_hareket WHERE belge_no IS NOT NULL GROUP BY cari_id, belge_no HAVING SUM(borc - alacak) <> 0)
SELECT k.cari_id, k.belge_no, k.tarih, CASE WHEN k.net > 0 THEN 'B' ELSE 'A' END yon, ABS(k.net) tutar,
       ISNULL(kp.t, 0) kapanan, ABS(k.net) - ISNULL(kp.t, 0) kalan
FROM k OUTER APPLY (SELECT SUM(tutar) t FROM kapama x WHERE x.cari_id = k.cari_id AND
                    x.borc_no = CASE WHEN k.net > 0 THEN k.belge_no END OR
                    x.cari_id = k.cari_id AND x.alacak_no = CASE WHEN k.net < 0 THEN k.belge_no END) kp;
GO
EXEC sp_refreshview 'v_fatura';
EXEC sp_refreshview 'v_fatura_satir';
-- Mevcut veri: ödemeler en eski kalemden başlayarak (FIFO) eşleştirilir — services.eslestir_hepsi() ile
