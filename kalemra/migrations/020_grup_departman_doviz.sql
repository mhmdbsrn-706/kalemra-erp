-- Cari grupları, departmanlar (masraf merkezi) ve döviz alım / satımda işlem TL karşılığı.
CREATE TABLE cari_grup (
    id INT IDENTITY PRIMARY KEY,
    ad NVARCHAR(60) NOT NULL UNIQUE,
    aciklama NVARCHAR(200) NULL
);
ALTER TABLE cari ADD grup_id INT NULL CONSTRAINT FK_cari_grup REFERENCES cari_grup(id) ON DELETE SET NULL;
CREATE TABLE departman (
    id INT IDENTITY PRIMARY KEY,
    ad NVARCHAR(60) NOT NULL UNIQUE,
    sorumlu NVARCHAR(100) NULL,
    aktif BIT NOT NULL DEFAULT 1
);
ALTER TABLE masraf ADD departman_id INT NULL CONSTRAINT FK_masraf_departman REFERENCES departman(id);
-- dövizli hesaptaki hareketin işlem anındaki TL karşılığı (döviz alım / satım); NULL: muhasebe kuralına göre
ALTER TABLE finans_hareket ADD tl_tutar DECIMAL(18,2) NULL;
GO
DECLARE @v NVARCHAR(300), @tur INT = 0;
WHILE @tur < 2
BEGIN
    DECLARE g CURSOR LOCAL FAST_FORWARD FOR SELECT QUOTENAME(SCHEMA_NAME(schema_id)) + '.' + QUOTENAME(name) FROM sys.views;
    OPEN g; FETCH NEXT FROM g INTO @v;
    WHILE @@FETCH_STATUS = 0 BEGIN EXEC sp_refreshview @v; FETCH NEXT FROM g INTO @v; END
    CLOSE g; DEALLOCATE g;
    SET @tur += 1;
END
