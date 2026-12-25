-- Genel muhasebe: Tek Düzen Hesap Planı'nın kullanılan hesapları ve yevmiye maddeleri.
-- kaynak 'OTO': belgelerden üretilir (açık dönemlerde her muhasebeleştirmede yeniden kurulur, kapalı dönemde donar)
-- kaynak 'MAN': elle girilen mahsup fişi
CREATE TABLE hesap (
    kod NVARCHAR(20) PRIMARY KEY,
    ad NVARCHAR(120) NOT NULL,
    aktif BIT NOT NULL DEFAULT 1
);
CREATE TABLE yevmiye (
    id INT IDENTITY PRIMARY KEY,
    tarih DATE NOT NULL,
    fis_no NVARCHAR(30) NOT NULL,
    kaynak CHAR(3) NOT NULL CHECK (kaynak IN ('OTO', 'MAN')),
    hesap_kod NVARCHAR(20) NOT NULL REFERENCES hesap(kod),
    cari_id INT NULL REFERENCES cari(id),
    aciklama NVARCHAR(200),
    borc DECIMAL(18,2) NOT NULL DEFAULT 0,
    alacak DECIMAL(18,2) NOT NULL DEFAULT 0,
    kullanici_id INT REFERENCES kullanici(id),
    CHECK (borc >= 0 AND alacak >= 0 AND (borc = 0 OR alacak = 0))
);
CREATE INDEX ix_yevmiye_tarih ON yevmiye(tarih, fis_no);
CREATE INDEX ix_yevmiye_hesap ON yevmiye(hesap_kod, tarih);

INSERT INTO hesap (kod, ad) VALUES
 ('100', N'Kasa'), ('101', N'Alınan Çekler'), ('102', N'Bankalar'), ('103', N'Verilen Çekler ve Ödeme Emirleri (-)'),
 ('120', N'Alıcılar'), ('121', N'Alacak Senetleri'), ('153', N'Ticari Mallar'), ('191', N'İndirilecek KDV'),
 ('197', N'Sayım ve Tesellüm Noksanları'),
 ('320', N'Satıcılar'), ('321', N'Borç Senetleri'), ('360', N'Ödenecek Vergi ve Fonlar'), ('391', N'Hesaplanan KDV'),
 ('397', N'Sayım ve Tesellüm Fazlaları'),
 ('500', N'Sermaye'), ('570', N'Geçmiş Yıllar Kârları'), ('580', N'Geçmiş Yıllar Zararları (-)'),
 ('590', N'Dönem Net Kârı'), ('591', N'Dönem Net Zararı (-)'),
 ('600', N'Yurt İçi Satışlar'), ('601', N'Yurt Dışı Satışlar'), ('610', N'Satıştan İadeler (-)'),
 ('621', N'Satılan Ticari Mallar Maliyeti (-)'), ('646', N'Kambiyo Kârları'), ('649', N'Diğer Olağan Gelir ve Kârlar'),
 ('656', N'Kambiyo Zararları (-)'), ('659', N'Diğer Olağan Gider ve Zararlar (-)'),
 ('760', N'Pazarlama Satış ve Dağıtım Giderleri'), ('770', N'Genel Yönetim Giderleri');
