-- Şirket kartına ilçe / il (e-Fatura satıcı adresi; boşsa adresin sonundan okunur).
-- Personel avansı: kasa / bankadan verilen avans 196 Personel Avansları'na, bordrodaki avans kesintisi 196'dan düşer.
IF COL_LENGTH('sirket', 'ilce') IS NULL
    ALTER TABLE sirket ADD ilce NVARCHAR(50) NULL, sehir NVARCHAR(50) NULL;
GO
IF COL_LENGTH('finans_hareket', 'personel_id') IS NULL
    ALTER TABLE finans_hareket ADD personel_id INT NULL CONSTRAINT FK_finans_personel REFERENCES personel(id);
GO
IF COL_LENGTH('bordro_satir', 'avans') IS NULL
    ALTER TABLE bordro_satir ADD avans DECIMAL(18,2) NOT NULL CONSTRAINT DF_bsatir_avans DEFAULT 0;
GO
IF NOT EXISTS (SELECT 1 FROM hesap WHERE kod = '196')
    INSERT INTO hesap (kod, ad) VALUES ('196', N'Personel Avansları');
GO
