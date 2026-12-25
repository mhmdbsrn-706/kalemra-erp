-- e-Dönüşüm: carinin GİB posta kutusu (etiket) ve gönderilen e-belgeler.
-- Etiketi olan cariye e-Fatura, olmayana e-Arşiv kesilir; e-İrsaliye yalnızca e-İrsaliye etiketi olana gönderilir.
ALTER TABLE cari ADD
    e_fatura_etiket NVARCHAR(200) NULL,
    e_irsaliye_etiket NVARCHAR(200) NULL,
    eposta NVARCHAR(100) NULL,
    ilce NVARCHAR(50) NULL;
GO
-- Bir belge için tek e-belge: 'Hata'da aynı numara ve ETTN ile yeniden gönderilir
CREATE TABLE ebelge (
    id INT IDENTITY PRIMARY KEY,
    kaynak NVARCHAR(10) NOT NULL CHECK (kaynak IN ('fatura', 'irsaliye')),
    belge_no NVARCHAR(30) NOT NULL,
    tur NVARCHAR(12) NOT NULL CHECK (tur IN (N'e-Fatura', N'e-Arşiv', N'e-İrsaliye')),
    senaryo NVARCHAR(20) NOT NULL,
    ettn UNIQUEIDENTIFIER NOT NULL UNIQUE,
    gib_no NVARCHAR(16) NOT NULL UNIQUE,
    durum NVARCHAR(20) NOT NULL CHECK (durum IN (N'Gönderildi', N'Yanıt Bekliyor', N'Kabul Edildi', N'Reddedildi',
                                                 N'Hata', N'İptal')),
    xml NVARCHAR(MAX) NOT NULL,
    olusturma DATETIME NOT NULL DEFAULT GETDATE(),
    gonderim DATETIME NULL,
    yanit_tarihi DATETIME NULL,
    yanit NVARCHAR(400) NULL,
    kullanici_id INT NULL REFERENCES kullanici(id),
    CONSTRAINT UQ_ebelge_belge UNIQUE (kaynak, belge_no)
);
GO
-- v_cari 'c.*' ile tanımlı; yeni kolonları görsün
EXEC sp_refreshview 'v_cari';
