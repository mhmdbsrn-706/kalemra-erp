-- Kur farkı: dövizli fatura, fatura kurundan farklı kurla ödenince kapanan döviz tutarı × (ödeme kuru - fatura kuru).
-- tutar cari tarafıdır: + cari borçlanır (lehimize, 646), - cari alacaklanır (aleyhimize, 656); KDV dahil.
CREATE TABLE kur_farki (
    id INT IDENTITY PRIMARY KEY,
    no NVARCHAR(30) NOT NULL UNIQUE,
    fatura_no NVARCHAR(30) NOT NULL,
    odeme_no NVARCHAR(30) NOT NULL,
    cari_id INT NOT NULL REFERENCES cari(id),
    tarih DATE NOT NULL,
    doviz NVARCHAR(3) NOT NULL,
    doviz_tutar DECIMAL(18,2) NOT NULL,
    fatura_kur DECIMAL(18,6) NOT NULL,
    odeme_kur DECIMAL(18,6) NOT NULL,
    tutar DECIMAL(18,2) NOT NULL CHECK (tutar <> 0),
    kdv DECIMAL(18,2) NOT NULL,
    kullanici_id INT REFERENCES kullanici(id)
);
CREATE INDEX ix_kur_farki_fatura ON kur_farki(fatura_no);
