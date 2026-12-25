-- Çek/senet işlemleri ve masraf belgeleri.
-- Çek durumu saklanır (bir durum makinesidir); para/cari etkileri her geçişte cari_hareket ve finans_hareket'e
-- çekin referansıyla (belge_no = CS-<id>) yazılır.
ALTER TABLE cek_senet ADD
    tur NVARCHAR(10) NOT NULL CONSTRAINT DF_cek_senet_tur DEFAULT N'Çek',
    banka NVARCHAR(100) NULL,
    aciklama NVARCHAR(200) NULL,
    kayit_tarihi DATE NULL,
    islem_tarihi DATE NULL,
    ciro_cari_id INT NULL REFERENCES cari(id);
GO
-- Verilen çeklerde "portföy" yoktur: vadesinde ödenecek
UPDATE cek_senet SET durum = N'Ödenecek' WHERE tip = N'Verilen' AND durum = N'Portföyde';
ALTER TABLE cek_senet ADD CONSTRAINT CK_cek_senet_tur CHECK (tur IN (N'Çek', N'Senet'));
ALTER TABLE cek_senet ADD CONSTRAINT CK_cek_senet_durum CHECK (
    (tip = N'Alınan' AND durum IN (N'Portföyde', N'Tahsil Edildi', N'Ciro Edildi', N'Karşılıksız', N'İade Edildi')) OR
    (tip = N'Verilen' AND durum IN (N'Ödenecek', N'Ödendi', N'İade Alındı')));
GO
CREATE TABLE masraf (
    id INT IDENTITY PRIMARY KEY,
    no NVARCHAR(30) NOT NULL UNIQUE,
    tarih DATE NOT NULL,
    kategori NVARCHAR(50) NOT NULL,
    aciklama NVARCHAR(200),
    belge_no NVARCHAR(50),                 -- tedarikçinin fatura / fiş numarası
    tutar DECIMAL(18,2) NOT NULL CHECK (tutar > 0),   -- KDV hariç
    kdv_oran DECIMAL(5,2) NOT NULL DEFAULT 20,
    kdv DECIMAL(18,2) NOT NULL,
    toplam DECIMAL(18,2) NOT NULL,
    hesap_tip CHAR(1) NULL CHECK (hesap_tip IN ('K', 'B')),  -- peşin ödendiyse kasa/banka
    hesap_id INT NULL,
    cari_id INT NULL REFERENCES cari(id),    -- veresiye ise tedarikçi
    kullanici_id INT NULL REFERENCES kullanici(id),
    -- ya peşin (kasa/banka) ya veresiye (cari): ikisi birden ya da hiçbiri olmaz
    CHECK ((hesap_tip IS NOT NULL AND hesap_id IS NOT NULL AND cari_id IS NULL) OR
           (hesap_tip IS NULL AND hesap_id IS NULL AND cari_id IS NOT NULL))
);
