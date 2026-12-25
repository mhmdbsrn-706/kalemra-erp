-- Tarihsel kur: her kur güncellemesi o günün kaydını yazar. Geçmiş, bugünkü kurla başlar; böylece daha eski
-- hareketler muhasebede bugün olduğu gibi (ilk kayıttaki kurla) kalır, yeni hareketler kendi tarihindeki kurla değerlenir.
CREATE TABLE doviz_kur_gecmis (
    doviz NVARCHAR(3) NOT NULL,
    tarih DATE NOT NULL,
    kur DECIMAL(18,6) NOT NULL,
    CONSTRAINT pk_doviz_kur_gecmis PRIMARY KEY (doviz, tarih)
);
GO
INSERT INTO doviz_kur_gecmis (doviz, tarih, kur)
SELECT doviz, CAST(GETDATE() AS DATE), kur FROM doviz_kur WHERE doviz <> 'TRY' AND kur > 0;
