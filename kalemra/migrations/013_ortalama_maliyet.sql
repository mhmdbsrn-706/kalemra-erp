-- O6: hareketli ağırlıklı ortalama maliyet. Her stok hareketi işlendiği andaki birim maliyeti saklar.
ALTER TABLE stok_hareket ADD maliyet DECIMAL(18,4) NULL, ters BIT NOT NULL DEFAULT 0;
GO
-- iptal edilmiş faturaların ters kayıtları (doğal yönün tersi) işaretlenir: ilk kaydın maliyetiyle geri alınır
UPDATE h SET ters = 1 FROM stok_hareket h JOIN fatura f ON f.no = h.belge_no
WHERE f.durum = N'İptal' AND CASE WHEN (f.tip = 'A' AND f.iade = 0) OR (f.tip = 'S' AND f.iade = 1)
                                  THEN h.cikis ELSE h.giris END > 0;
GO
CREATE INDEX ix_stok_hareket_stok ON stok_hareket(stok_id, tarih, id);
GO
-- satış faturası satırının maliyeti: kendi (ya da bağlı irsaliyenin) stok hareketindeki ortalama maliyet
CREATE VIEW v_satir_maliyet AS
SELECT fs.id fatura_satir_id, m.maliyet
FROM fatura_satir fs JOIN fatura f ON f.id = fs.fatura_id
LEFT JOIN irsaliye_satir y ON y.id = fs.irsaliye_satir_id LEFT JOIN irsaliye i ON i.id = y.irsaliye_id
OUTER APPLY (SELECT SUM((h.giris + h.cikis) * h.maliyet) / NULLIF(SUM(h.giris + h.cikis), 0) maliyet
             FROM stok_hareket h WHERE h.stok_id = fs.stok_id AND h.ters = 0 AND h.belge_no = ISNULL(i.no, f.no)) m;
