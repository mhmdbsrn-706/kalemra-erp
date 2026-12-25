-- Yıl sonu dönem devri: gelir tablosu kapanışı 690 üzerinden 590 / 591'e yapılır.
IF NOT EXISTS (SELECT 1 FROM hesap WHERE kod = '690') INSERT INTO hesap (kod, ad) VALUES ('690', N'Dönem Kârı veya Zararı');
