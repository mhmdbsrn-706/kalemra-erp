-- Birim çevrimi: stokun ana birimi dışındaki birimler (ör. 1 Koli = 12 Adet). Belge satırı kendi biriminde
-- miktar ve fiyat taşır; stok hareketi ve maliyet ana birimle (miktar × katsayı) işlenir. birim NULL = ana birim.
CREATE TABLE stok_birim (
    id INT IDENTITY PRIMARY KEY,
    stok_id INT NOT NULL REFERENCES stok(id) ON DELETE CASCADE,
    birim NVARCHAR(20) NOT NULL,
    katsayi DECIMAL(18,6) NOT NULL CHECK (katsayi > 0),
    barkod NVARCHAR(50) NULL,
    CONSTRAINT uq_stok_birim UNIQUE (stok_id, birim)
);
ALTER TABLE talep_satir ADD birim NVARCHAR(20) NULL, katsayi DECIMAL(18,6) NOT NULL CONSTRAINT DF_talep_satir_katsayi DEFAULT 1;
ALTER TABLE teklif_satir ADD birim NVARCHAR(20) NULL, katsayi DECIMAL(18,6) NOT NULL CONSTRAINT DF_teklif_satir_katsayi DEFAULT 1;
ALTER TABLE siparis_satir ADD birim NVARCHAR(20) NULL, katsayi DECIMAL(18,6) NOT NULL CONSTRAINT DF_siparis_satir_katsayi DEFAULT 1;
ALTER TABLE irsaliye_satir ADD birim NVARCHAR(20) NULL, katsayi DECIMAL(18,6) NOT NULL CONSTRAINT DF_irsaliye_satir_katsayi DEFAULT 1;
ALTER TABLE fatura_satir ADD birim NVARCHAR(20) NULL, katsayi DECIMAL(18,6) NOT NULL CONSTRAINT DF_fatura_satir_katsayi DEFAULT 1;
GO
-- SELECT * kullanan görünümler yeni kolonları görsün (bağımlı görünümler için iki tur)
DECLARE @v NVARCHAR(300), @tur INT = 0;
WHILE @tur < 2
BEGIN
    DECLARE g CURSOR LOCAL FAST_FORWARD FOR SELECT QUOTENAME(SCHEMA_NAME(schema_id)) + '.' + QUOTENAME(name) FROM sys.views;
    OPEN g; FETCH NEXT FROM g INTO @v;
    WHILE @@FETCH_STATUS = 0 BEGIN EXEC sp_refreshview @v; FETCH NEXT FROM g INTO @v; END
    CLOSE g; DEALLOCATE g;
    SET @tur += 1;
END
