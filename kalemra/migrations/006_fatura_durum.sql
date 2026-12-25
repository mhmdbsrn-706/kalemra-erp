-- Fatura yaşam döngüsü: Kaydedildi (düzenlenebilir) → Kesinleşti → İptal.
-- İptal edilen faturanın hareketleri ters kayıtla kapatılır; numara ve satırlar iz için korunur.
ALTER TABLE fatura ADD
    kesin_tarihi DATETIME NULL,
    iptal_nedeni NVARCHAR(200) NULL,
    iptal_tarihi DATETIME NULL;
GO
ALTER TABLE fatura ADD CONSTRAINT CK_fatura_durum CHECK (durum IN (N'Kaydedildi', N'Kesinleşti', N'İptal'));
-- v_fatura 'f.*' ile tanımlı; yeni kolonları görmesi için yenilenmeli
EXEC sp_refreshview 'v_fatura';
