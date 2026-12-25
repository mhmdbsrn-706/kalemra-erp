-- e-Defter: oluşturulan her ay (yevmiye + büyük defter XBRL-GL dosyaları). Oluşturulan ay kayda kapanır.
CREATE TABLE edefter (
    id INT IDENTITY PRIMARY KEY,
    yil INT NOT NULL, ay INT NOT NULL CHECK (ay BETWEEN 1 AND 12),
    ilk_madde INT NOT NULL, son_madde INT NOT NULL, satir INT NOT NULL,
    borc DECIMAL(18,2) NOT NULL, alacak DECIMAL(18,2) NOT NULL,
    yevmiye_yol NVARCHAR(400) NOT NULL, kebir_yol NVARCHAR(400) NOT NULL,
    yevmiye_sha CHAR(64) NOT NULL, kebir_sha CHAR(64) NOT NULL,
    olusturma DATETIME2 NOT NULL DEFAULT SYSDATETIME(),
    kullanici_id INT NULL REFERENCES kullanici(id),
    CONSTRAINT uq_edefter UNIQUE (yil, ay)
);
