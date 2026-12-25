"""UBL-TR 1.2 e-Fatura / e-Arşiv (Invoice) ve e-İrsaliye (DespatchAdvice) XML üretimi ve gönderim adaptörü.
Tutarlar ve iş kuralları services'tadır; burada yalnızca hazırlanmış veri XML'e dökülür.
Mali mühür / imza entegratörde atılır (cac:Signature yalnızca imzacıyı bildirir)."""
import os
import xml.etree.ElementTree as ET

NS = {"cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
      "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
      "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"}
KOK = {"Invoice": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
       "DespatchAdvice": "urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2"}
BIRIM = {"Adet": "C62", "Kutu": "BX", "Kg": "KGM", "Metre": "MTR", "Litre": "LTR", "Koli": "CT", "Paket": "PA",
         "Palet": "PF", "Düzine": "DZN", "Ton": "TNE"}  # UN/ECE Rec 20
for _p, _u in NS.items():
    ET.register_namespace(_p, _u)


def _e(parent, tag, text=None, **attr):
    p, t = tag.split(":")
    el = ET.SubElement(parent, f"{{{NS[p]}}}{t}", {k: str(v) for k, v in attr.items()})
    if text is not None:
        el.text = str(text)
    return el


def _tutar(parent, tag, v, para):
    return _e(parent, tag, f"{v:.2f}", currencyID=para)


def _kimlik(no):
    return "TCKN" if len(no) == 11 else "VKN"


def _taraf(parent, tag, p):
    """p: unvan, vergi_no, vergi_dairesi, adres, sehir, telefon, eposta."""
    party = _e(_e(parent, tag), "cac:Party")
    _e(_e(party, "cac:PartyIdentification"), "cbc:ID", p["vergi_no"], schemeID=_kimlik(p["vergi_no"]))
    if _kimlik(p["vergi_no"]) == "VKN":
        _e(_e(party, "cac:PartyName"), "cbc:Name", p["unvan"])
    adr = _e(party, "cac:PostalAddress")
    _e(adr, "cbc:StreetName", p.get("adres") or "-")
    _e(adr, "cbc:CitySubdivisionName", p.get("ilce") or p.get("sehir") or "-")
    _e(adr, "cbc:CityName", p.get("sehir") or "-")
    _e(_e(adr, "cac:Country"), "cbc:Name", "Türkiye")
    _e(_e(_e(party, "cac:PartyTaxScheme"), "cac:TaxScheme"), "cbc:Name", p.get("vergi_dairesi") or "-")
    if p.get("telefon") or p.get("eposta"):
        c = _e(party, "cac:Contact")
        p.get("telefon") and _e(c, "cbc:Telephone", p["telefon"])
        p.get("eposta") and _e(c, "cbc:ElectronicMail", p["eposta"])
    if _kimlik(p["vergi_no"]) == "TCKN":  # şahıs: ad / soyad ayrı yazılır
        ad, _, soyad = p["unvan"].rpartition(" ")
        per = _e(party, "cac:Person")
        _e(per, "cbc:FirstName", ad or soyad)
        _e(per, "cbc:FamilyName", soyad)


def _bas(kok, m, satici):
    root = ET.Element(f"{{{KOK[kok]}}}{kok}")
    _e(_e(_e(root, "ext:UBLExtensions"), "ext:UBLExtension"), "ext:ExtensionContent")  # imza entegratörde
    _e(root, "cbc:UBLVersionID", "2.1")
    _e(root, "cbc:CustomizationID", "TR1.2" if kok == "Invoice" else "TR1.2.1")
    _e(root, "cbc:ProfileID", m["senaryo"])
    _e(root, "cbc:ID", m["gib_no"])
    _e(root, "cbc:CopyIndicator", "false")
    _e(root, "cbc:UUID", m["ettn"])
    _e(root, "cbc:IssueDate", f"{m['tarih']:%Y-%m-%d}")
    _e(root, "cbc:IssueTime", f"{m['saat']:%H:%M:%S}")
    return root


def _imza(root, satici, gib_no):
    s = _e(root, "cac:Signature")
    _e(s, "cbc:ID", satici["vergi_no"], schemeID="VKN_TCKN")
    sp = _e(s, "cac:SignatoryParty")
    _e(_e(sp, "cac:PartyIdentification"), "cbc:ID", satici["vergi_no"], schemeID=_kimlik(satici["vergi_no"]))
    adr = _e(sp, "cac:PostalAddress")
    _e(adr, "cbc:CitySubdivisionName", satici.get("ilce") or satici.get("sehir") or "-")
    _e(adr, "cbc:CityName", satici.get("sehir") or "-")
    _e(_e(adr, "cac:Country"), "cbc:Name", "Türkiye")
    _e(_e(_e(s, "cac:DigitalSignatureAttachment"), "cac:ExternalReference"), "cbc:URI", f"#Signature_{gib_no}")


def _metin(root):
    ET.indent(root)
    kok = root.tag.split("}")[1]
    ET.register_namespace("", KOK[kok])  # kök belge varsayılan isim alanıyla yazılır: <Invoice xmlns="...">
    try:
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    finally:
        ET._namespace_map.pop(KOK[kok], None)  # Invoice / DespatchAdvice birbirinin önekini almasın


def fatura_xml(m, satici, alici, satirlar, t):
    """m: senaryo, gib_no, ettn, tarih, saat, para, kur, vade, notlar[], tip_kodu.
    satirlar: [{sira, kod, ad, birim, miktar, fiyat, brut, isk, isk_oran, net, kdv, kdv_oran}] (belge para birimiyle).
    t: brut, iskonto, net, kdv, genel, kdv_oranlar {oran: (matrah, kdv)}."""
    p = m["para"]
    root = _bas("Invoice", m, satici)
    _e(root, "cbc:InvoiceTypeCode", m.get("tip_kodu", "SATIS"))
    for n in m.get("notlar", []):
        _e(root, "cbc:Note", n)
    _e(root, "cbc:DocumentCurrencyCode", p)
    _e(root, "cbc:LineCountNumeric", len(satirlar))
    _imza(root, satici, m["gib_no"])
    _taraf(root, "cac:AccountingSupplierParty", satici)
    _taraf(root, "cac:AccountingCustomerParty", alici)
    if m.get("vade"):
        pm = _e(root, "cac:PaymentMeans")
        _e(pm, "cbc:PaymentMeansCode", "1")
        _e(pm, "cbc:PaymentDueDate", f"{m['vade']:%Y-%m-%d}")
    if p != "TRY":
        k = _e(root, "cac:PricingExchangeRate")
        _e(k, "cbc:SourceCurrencyCode", p)
        _e(k, "cbc:TargetCurrencyCode", "TRY")
        _e(k, "cbc:CalculationRate", f"{m['kur']:.4f}")
    _vergi(root, t["kdv"], t["kdv_oranlar"], p)
    lm = _e(root, "cac:LegalMonetaryTotal")
    _tutar(lm, "cbc:LineExtensionAmount", t["net"], p)
    _tutar(lm, "cbc:TaxExclusiveAmount", t["net"], p)
    _tutar(lm, "cbc:TaxInclusiveAmount", t["genel"], p)
    _tutar(lm, "cbc:AllowanceTotalAmount", t["iskonto"], p)
    _tutar(lm, "cbc:PayableAmount", t["genel"], p)
    for s in satirlar:
        ln = _e(root, "cac:InvoiceLine")
        _e(ln, "cbc:ID", s["sira"])
        _e(ln, "cbc:InvoicedQuantity", f"{s['miktar']:.3f}".rstrip("0").rstrip("."),
           unitCode=BIRIM.get(s["birim"], "C62"))
        _tutar(ln, "cbc:LineExtensionAmount", s["net"], p)
        if s["isk"]:
            ac = _e(ln, "cac:AllowanceCharge")
            _e(ac, "cbc:ChargeIndicator", "false")
            _e(ac, "cbc:MultiplierFactorNumeric", f"{s['isk_oran'] / 100:.4f}")
            _tutar(ac, "cbc:Amount", s["isk"], p)
            _tutar(ac, "cbc:BaseAmount", s["brut"], p)
        _vergi(ln, s["kdv"], {s["kdv_oran"]: (s["net"], s["kdv"])}, p)
        it = _e(ln, "cac:Item")
        _e(it, "cbc:Name", s["ad"])
        _e(_e(it, "cac:SellersItemIdentification"), "cbc:ID", s["kod"])
        _e(_e(ln, "cac:Price"), "cbc:PriceAmount", f"{s['fiyat']:.4f}", currencyID=p)
    return _metin(root)


def _vergi(parent, kdv, oranlar, p):
    tt = _e(parent, "cac:TaxTotal")
    _tutar(tt, "cbc:TaxAmount", kdv, p)
    for oran, (matrah, tutar) in sorted(oranlar.items()):
        st = _e(tt, "cac:TaxSubtotal")
        _tutar(st, "cbc:TaxableAmount", matrah, p)
        _tutar(st, "cbc:TaxAmount", tutar, p)
        _e(st, "cbc:Percent", oran)
        ts = _e(_e(st, "cac:TaxCategory"), "cac:TaxScheme")
        _e(ts, "cbc:Name", "KDV")
        _e(ts, "cbc:TaxTypeCode", "0015")


def irsaliye_xml(m, satici, alici, satirlar, sevk):
    """sevk: plaka, sofor_ad, sofor_soyad, sofor_tckn, tarih, saat. satirlar: [{sira, kod, ad, birim, miktar}]."""
    root = _bas("DespatchAdvice", m, satici)
    _e(root, "cbc:DespatchAdviceTypeCode", "SEVK")
    for n in m.get("notlar", []):
        _e(root, "cbc:Note", n)
    _e(root, "cbc:LineCountNumeric", len(satirlar))
    _imza(root, satici, m["gib_no"])
    _taraf(root, "cac:DespatchSupplierParty", satici)
    _taraf(root, "cac:DeliveryCustomerParty", alici)
    sh = _e(root, "cac:Shipment")
    _e(sh, "cbc:ID", "1")
    st = _e(sh, "cac:ShipmentStage")
    _e(_e(_e(st, "cac:TransportMeans"), "cac:RoadTransport"), "cbc:LicensePlateID", sevk["plaka"], schemeID="PLAKA")
    dp = _e(st, "cac:DriverPerson")
    _e(dp, "cbc:FirstName", sevk["sofor_ad"])
    _e(dp, "cbc:FamilyName", sevk["sofor_soyad"])
    _e(dp, "cbc:Title", "Şoför")
    _e(dp, "cbc:NationalityID", sevk["sofor_tckn"])
    d = _e(_e(sh, "cac:Delivery"), "cac:Despatch")
    _e(d, "cbc:ActualDespatchDate", f"{sevk['tarih']:%Y-%m-%d}")
    _e(d, "cbc:ActualDespatchTime", f"{sevk['saat']:%H:%M:%S}")
    for s in satirlar:
        ln = _e(root, "cac:DespatchLine")
        _e(ln, "cbc:ID", s["sira"])
        _e(ln, "cbc:DeliveredQuantity", f"{s['miktar']:.3f}".rstrip("0").rstrip("."),
           unitCode=BIRIM.get(s["birim"], "C62"))
        _e(_e(ln, "cac:OrderLineReference"), "cbc:LineID", s["sira"])
        it = _e(ln, "cac:Item")
        _e(it, "cbc:Name", s["ad"])
        _e(_e(it, "cac:SellersItemIdentification"), "cbc:ID", s["kod"])
    return _metin(root)


class DosyaEntegrator:
    """XML'i giden klasörüne yazar; entegratör portalına elle (ya da klasör izleyen aracıyla) yüklenir.
    Yanıt (kabul / red) portaldan bakılıp listeden işlenir."""
    # shortcut: gerçek entegratör (SOAP/REST, mükellef sorgusu, otomatik durum) yok; firma entegratörü seçince
    # aynı gonder(tur, gib_no, xml) -> açıklama arayüzüyle bir sınıf eklenir ve e_entegrator parametresiyle seçilir
    def __init__(self, klasor):
        self.klasor = klasor or os.path.join(os.path.expanduser("~"), "Documents", "KALEMRA e-Belge")

    def gonder(self, tur, gib_no, xml):
        yol = os.path.join(self.klasor, tur.replace("İ", "I").replace("ş", "s"), f"{gib_no}.xml")
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "w", encoding="utf-8") as f:
            f.write(xml)
        return f"Giden klasörüne yazıldı: {yol}"
