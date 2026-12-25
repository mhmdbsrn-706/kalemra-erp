-- Bordro ekleri: önceki işverenden devreden GV matrahı, satır bazında ek ödeme (prim / fazla mesai) ve
-- netten kesinti (avans / icra / BES). Kesinti 369 Ödenecek Diğer Yükümlülükler'e tahakkuk eder.
IF COL_LENGTH('personel', 'devir_matrah') IS NULL
    ALTER TABLE personel ADD devir_matrah DECIMAL(18,2) NOT NULL CONSTRAINT DF_personel_devir DEFAULT 0;
GO
IF COL_LENGTH('bordro_satir', 'ek_odeme') IS NULL
    ALTER TABLE bordro_satir ADD ek_odeme DECIMAL(18,2) NOT NULL CONSTRAINT DF_bsatir_ek DEFAULT 0,
                                 kesinti DECIMAL(18,2) NOT NULL CONSTRAINT DF_bsatir_kesinti DEFAULT 0,
                                 kesinti_aciklama NVARCHAR(100) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM hesap WHERE kod = '369')
    INSERT INTO hesap (kod, ad) VALUES ('369', N'Ödenecek Diğer Yükümlülükler');
GO
