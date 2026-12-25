-- Özel raporlar: kullanıcının kaydettiği pivot rapor tasarımları (tanım JSON: kaynak, satır, sütun, değer, tarih aralığı).
CREATE TABLE ozel_rapor (
    id INT IDENTITY PRIMARY KEY,
    kullanici_id INT NOT NULL REFERENCES kullanici(id),
    ad NVARCHAR(100) NOT NULL,
    tanim NVARCHAR(1000) NOT NULL,
    paylasimli BIT NOT NULL DEFAULT 0,
    olusturma DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT uq_ozel_rapor UNIQUE (kullanici_id, ad)
);
