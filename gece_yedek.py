r"""KALEMRA ERP gece yedeği: Windows Görev Zamanlayıcı'dan, uygulama kapalıyken de çalışır.

Veritabanının tam yedeğini Sistem Parametreleri'ndeki yedek klasörüne (boşsa SQL Server'ın varsayılan klasörüne)
alır, dosyayı doğrular, sonucu İşlem Logları'na ve C:\ProgramData\KALEMRA\gece_yedek.log dosyasına yazar.
Kullanım: pythonw gece_yedek.py  ya da kurulu programda  KALEMRA.exe --gece-yedek
(bağlantı kalemra.ini'den; veritabanı KALEMRA_DB ortam değişkeniyle değiştirilebilir)
Saklama süresinden (Sistem Parametreleri, varsayılan 30 gün) eski otomatik yedekler yedekten sonra silinir; en yeni 7
yedek her durumda kalır.
"""
import sys
import traceback
from datetime import datetime

def yaz(satir):
    from kalemra import db
    db.VERI.mkdir(parents=True, exist_ok=True)
    with (db.VERI / "gece_yedek.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {satir}\n")


def main():
    from kalemra import db, services as sv
    try:
        yol = sv.yedek_al("Gece yedeği alındı (zamanlanmış görev)")
        sv._bitir(db._connect("master", autocommit=True).execute("RESTORE VERIFYONLY FROM DISK = ? WITH CHECKSUM", yol))
    except Exception as e:  # noqa: BLE001 — görevde ekran yok; hata log dosyasına ve çıkış koduna yansır
        yaz(f"HATA {db.DATABASE}: {e}")
        yaz(traceback.format_exc().strip().replace("\n", "\n    "))
        return 1
    yaz(f"OK   {db.DATABASE}: {yol} (doğrulandı)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
