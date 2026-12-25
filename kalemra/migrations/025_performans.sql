-- Büyük hacim (on binlerce belge) için indeksler.
-- Muhasebeleştirme değişen fişleri fis_no ile siler.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_yevmiye_fis' AND object_id = OBJECT_ID('yevmiye'))
    CREATE INDEX ix_yevmiye_fis ON yevmiye(fis_no);
GO
-- İndeksi olmayan her yabancı anahtar sütunu (ör. fatura_satir.fatura_id): birleştirmeler tablo taraması yapmasın.
DECLARE @sql NVARCHAR(MAX) = N'';
SELECT @sql += N'CREATE INDEX ' + QUOTENAME(LEFT(N'ix_fk_' + t + N'_' + k, 128)) + N' ON ' + QUOTENAME(t)
             + N'(' + QUOTENAME(k) + N');'
FROM (SELECT DISTINCT t.name t, c.name k FROM sys.foreign_key_columns f
      JOIN sys.tables t ON t.object_id = f.parent_object_id
      JOIN sys.columns c ON c.object_id = f.parent_object_id AND c.column_id = f.parent_column_id
      WHERE NOT EXISTS (SELECT 1 FROM sys.index_columns ic WHERE ic.object_id = f.parent_object_id
                        AND ic.column_id = f.parent_column_id AND ic.key_ordinal = 1)) x;
EXEC sp_executesql @sql;
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_fatura_tarih' AND object_id = OBJECT_ID('fatura'))
    CREATE INDEX ix_fatura_tarih ON fatura(tarih, tip);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_finans_hareket_belge' AND object_id = OBJECT_ID('finans_hareket'))
    CREATE INDEX ix_finans_hareket_belge ON finans_hareket(belge_no);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_stok_hareket_tarih' AND object_id = OBJECT_ID('stok_hareket'))
    CREATE INDEX ix_stok_hareket_tarih ON stok_hareket(tarih);
GO
