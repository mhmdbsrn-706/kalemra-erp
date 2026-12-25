"""SQL Server bağlantısı ve küçük sorgu yardımcıları. Bağlantı kalemra.ini'den okunur (ortam değişkeni önceliklidir)."""
import base64
import configparser
import os
import re
from contextlib import contextmanager
from pathlib import Path

import pyodbc

# program klasörü (Program Files) yazılamaz: ayar ve log tüm kullanıcılar için ProgramData'da
VERI = Path(os.getenv("PROGRAMDATA") or Path.home()) / "KALEMRA"
AYAR = VERI / "kalemra.ini"
VARSAYILAN = {"sunucu": r"localhost\SQLEXPRESS", "veritabani": "ERP_GLOBAL_2026", "kimlik": "windows",
              "kullanici": "", "sifre": ""}
_conn = None


def dpapi(veri, coz=False):
    """Windows DPAPI (makine kapsamı): şifre dosyada / veritabanında açık durmaz; yalnız bu bilgisayarda çözülür."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(veri, len(veri))
    giris, cikis = BLOB(len(veri), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    islev = crypt32.CryptUnprotectData if coz else crypt32.CryptProtectData
    if not islev(ctypes.byref(giris), None, None, None, None, 0x4 | 0x1, ctypes.byref(cikis)):  # LOCAL_MACHINE | UI_FORBIDDEN
        raise ValueError("Şifre bu bilgisayarda çözülemedi." if coz else "Şifre şifrelenemedi.")
    try:
        return ctypes.string_at(cikis.pbData, cikis.cbData)
    finally:
        kernel32.LocalFree(cikis.pbData)


def ayar_oku(yol=None):
    """kalemra.ini [baglanti] bölümü; şifre çözülmüş döner. Dosya yoksa varsayılanlar."""
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(yol or AYAR, encoding="utf-8")
    d = {**VARSAYILAN, **(dict(cp["baglanti"]) if cp.has_section("baglanti") else {})}
    try:
        d["sifre"] = dpapi(base64.b64decode(d["sifre"]), coz=True).decode("utf-8") if d["sifre"] else ""
    except ValueError:
        d["sifre"] = ""  # başka bilgisayardan kopyalanan dosya: şifre yeniden girilmeli
    return d


def ayar_kaydet(d, yol=None):
    d = {k: str(d.get(k) or "").strip() for k in VARSAYILAN}
    if not d["sunucu"]:
        raise ValueError("Sunucu adı yazılmalı.")
    if not re.fullmatch(r"\w+", d["veritabani"]):
        raise ValueError("Veritabanı adı yalnız harf, rakam ve _ içerebilir.")
    if d["kimlik"] not in ("windows", "sql"):
        raise ValueError("Kimlik doğrulama 'windows' ya da 'sql' olmalı.")
    if d["kimlik"] == "sql" and not d["kullanici"]:
        raise ValueError("SQL Server kimlik doğrulamasında kullanıcı adı yazılmalı.")
    if d["kimlik"] == "windows":
        d["kullanici"] = d["sifre"] = ""
    cp = configparser.ConfigParser(interpolation=None)
    cp["baglanti"] = {**d, "sifre": base64.b64encode(dpapi(d["sifre"].encode("utf-8"))).decode() if d["sifre"] else ""}
    Path(yol or AYAR).parent.mkdir(parents=True, exist_ok=True)
    with open(yol or AYAR, "w", encoding="utf-8") as f:
        cp.write(f)
    return True


def ayarla(d):
    """Bağlantı ayarlarını bu oturumda uygular; açık bağlantı kapanır, sonraki sorgu yeni ayarla bağlanır."""
    global SERVER, DATABASE, _ayar
    drop_connection()
    _ayar = {**VARSAYILAN, **d}
    SERVER = os.getenv("KALEMRA_SERVER") or _ayar["sunucu"]
    DATABASE = os.getenv("KALEMRA_DB") or _ayar["veritabani"]


def _baglanti_metni(ayar, server, database):
    driver = next(d for d in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server")
                  if d in pyodbc.drivers())
    kimlik = "Trusted_Connection=yes" if ayar["kimlik"] != "sql" else \
        "UID={%s};PWD={%s}" % (ayar["kullanici"].replace("}", "}}"), ayar["sifre"].replace("}", "}}"))
    return f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};{kimlik};TrustServerCertificate=yes"


def _connect(database, autocommit=False):
    return pyodbc.connect(_baglanti_metni(_ayar, SERVER, database), autocommit=autocommit)


def baglanti_dene(d):
    """Ayarlarla sunucuya bağlanmayı dener: (SQL Server sürümü, veritabanı var mı). Bağlanamazsa hata yükseltir."""
    d = {**VARSAYILAN, **d}
    m = pyodbc.connect(_baglanti_metni(d, d["sunucu"], "master"), autocommit=True, timeout=8)
    try:
        surum = m.execute("SELECT SERVERPROPERTY('ProductVersion')").fetchone()[0]
        return surum, m.execute("SELECT DB_ID(?)", d["veritabani"]).fetchone()[0] is not None
    finally:
        m.close()


SERVER = DATABASE = _ayar = None


def conn():
    global _conn
    if _conn is None:
        _conn = _connect(DATABASE)
    return _conn


def init():
    """İlk çalıştırmada veritabanını, şemayı ve örnek verileri oluşturur."""
    if not re.fullmatch(r"\w+", DATABASE):
        raise ValueError("Geçersiz veritabanı adı")
    master = _connect("master", autocommit=True)
    if master.execute("SELECT DB_ID(?)", DATABASE).fetchone()[0] is not None:
        return migrate()
    master.execute(f"CREATE DATABASE [{DATABASE}]")
    try:
        _run_sql(Path(__file__).with_name("schema.sql"))
        conn().commit()
        migrate()
        from . import seed
        seed.run()
    except Exception:
        drop_database(master)  # yarım kalan kurulum bir sonraki açılışta tekrar denensin
        raise


def _run_sql(path):
    for batch in re.split(r"^GO\s*$", path.read_text(encoding="utf-8"), flags=re.M):
        if batch.strip():
            conn().execute(batch)


def migrate():
    """migrations/*.sql dosyalarından uygulanmamış olanları sırayla, her biri tek transaction'da uygular."""
    c = conn()
    c.execute("IF OBJECT_ID('schema_surum') IS NULL CREATE TABLE schema_surum "
              "(ad NVARCHAR(100) PRIMARY KEY, tarih DATETIME2 NOT NULL DEFAULT SYSDATETIME())")
    c.commit()
    yapilan = {r[0] for r in c.execute("SELECT ad FROM schema_surum").fetchall()}
    for f in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
        if f.name not in yapilan:
            with tx():
                _run_sql(f)
                c.execute("INSERT INTO schema_surum (ad) VALUES (?)", f.name)
            if f.name == "009_kapama_taksit_doviz.sql":  # mevcut ödemeler açık kalemlere bir kez eşlenir
                from . import services
                services.eslestir_hepsi()
            if f.name == "013_ortalama_maliyet.sql":  # mevcut hareketler ağırlıklı ortalamayla bir kez değerlenir
                from . import services
                services.maliyet_yenile_hepsi()


def drop_connection():
    """Açık bağlantıyı kapatır; bir sonraki conn() yeniden bağlanır (geri yükleme ve silme öncesi)."""
    global _conn
    if _conn is not None:
        _conn.close()
        _conn = None


def drop_database(master=None):
    drop_connection()
    master = master or _connect("master", autocommit=True)
    master.execute(f"ALTER DATABASE [{DATABASE}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
    master.execute(f"DROP DATABASE [{DATABASE}]")


def q(sql, *params):
    cur = conn().execute(sql, *params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def one(sql, *params):
    rows = q(sql, *params)
    return rows[0] if rows else None


def val(sql, *params):
    return conn().execute(sql, *params).fetchone()[0]


@contextmanager
def tx():
    c = conn()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise


def save(table, data, id=None):
    """Tek tablo insert/update. Tablo ve kolon adları koddan gelir, kullanıcıdan değil."""
    cols = list(data)
    with tx() as c:
        if id:
            c.execute(f"UPDATE {table} SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", *data.values(), id)
            return id
        return c.execute(f"INSERT INTO {table} ({', '.join(cols)}) OUTPUT INSERTED.id "
                         f"VALUES ({', '.join('?' * len(cols))})", *data.values()).fetchone()[0]




def sifreli_mi():
    """Bu bağlantı TLS ile şifreli mi; sunucu durumu görme yetkisi yoksa None."""
    try:
        return val("SELECT encrypt_option FROM sys.dm_exec_connections WHERE session_id = @@SPID") == "TRUE"
    except Exception:  # VIEW SERVER STATE yetkisi yoksa
        return None

ayarla(ayar_oku())
