-- Giriş kilidi: art arda hatalı deneme sayısı ve kilidin bittiği an
ALTER TABLE kullanici ADD hatali_giris INT NOT NULL CONSTRAINT DF_kullanici_hatali DEFAULT 0,
                          kilit_bitis DATETIME NULL;
-- Kullanıcı–depo yetkisi: kullanıcının satırı yoksa tüm depolarda işlem yapabilir
CREATE TABLE kullanici_depo (
    kullanici_id INT NOT NULL REFERENCES kullanici(id),
    depo_id INT NOT NULL REFERENCES depo(id),
    PRIMARY KEY (kullanici_id, depo_id)
);
-- Metin türündeki parametreler (yedek klasörü) için alan genişletilir
ALTER TABLE parametre ALTER COLUMN deger NVARCHAR(400) NOT NULL;
