-- İlk girişte şifre değişikliği: yeni kullanıcılar ve mevcut tüm kullanıcılar bir sonraki girişte şifre değiştirir
ALTER TABLE kullanici ADD sifre_degismeli BIT NOT NULL CONSTRAINT DF_kullanici_sifre_degismeli DEFAULT 1;
