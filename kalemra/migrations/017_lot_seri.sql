-- Lot / seri takibi: takipli stokta her stok hareketi bir lot / seri numarası taşır; lot bakiyesi depoda eksiye düşemez.
ALTER TABLE stok ADD lot_takip BIT NOT NULL CONSTRAINT DF_stok_lot_takip DEFAULT 0;
ALTER TABLE stok_hareket ADD lot NVARCHAR(50) NULL;
ALTER TABLE fatura_satir ADD lot NVARCHAR(50) NULL;
ALTER TABLE irsaliye_satir ADD lot NVARCHAR(50) NULL;
GO
CREATE INDEX ix_stok_hareket_lot ON stok_hareket(stok_id, depo_id, lot) WHERE lot IS NOT NULL;
GO
EXEC sp_refreshview 'v_stok';
EXEC sp_refreshview 'v_fatura_satir';
EXEC sp_refreshview 'v_irsaliye_satir';
