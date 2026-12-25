-- Kurumsal giriş (SSO): yöneticinin kullanıcıya bağladığı Windows hesabı (ALAN\kullanıcı); o Windows oturumu şifresiz girer.
IF COL_LENGTH('kullanici', 'windows_hesap') IS NULL
    ALTER TABLE kullanici ADD windows_hesap NVARCHAR(256) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_kullanici_windows_hesap')
    CREATE UNIQUE INDEX UX_kullanici_windows_hesap ON kullanici (windows_hesap) WHERE windows_hesap IS NOT NULL;
