-- Yıla bağlı bordro parametreleri: bir yılın kendi değeri yoksa önceki yılınki, o da yoksa genel parametre geçerli.
CREATE TABLE bordro_parametre (
    yil INT NOT NULL,
    anahtar NVARCHAR(50) NOT NULL,
    deger NVARCHAR(400) NOT NULL,
    CONSTRAINT pk_bordro_parametre PRIMARY KEY (yil, anahtar)
);
