-- Sistem parametreleri: yalnızca varsayılandan farklı değerler saklanır (varsayılanlar services.PARAMETRELER'de)
CREATE TABLE parametre (
    anahtar NVARCHAR(40) PRIMARY KEY,
    deger NVARCHAR(50) NOT NULL
);
-- Kredili mevduat (KMH) limiti: banka hesabının eksiye düşebileceği tutar
ALTER TABLE banka_hesap ADD kmh_limit DECIMAL(18,2) NOT NULL CONSTRAINT DF_banka_kmh DEFAULT 0;
GO
EXEC sp_refreshview 'v_banka';
