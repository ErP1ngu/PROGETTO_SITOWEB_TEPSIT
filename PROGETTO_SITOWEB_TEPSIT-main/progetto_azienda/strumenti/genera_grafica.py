"""
Genera la grafica del progetto con Pillow:
  - static/logo-email.png  (logo inserito nell'email di verifica)
  - un'illustrazione per ogni prodotto, salvata NEL DATABASE (colonna immagine)

Uso (dalla cartella progetto_azienda):
    python strumenti/genera_grafica.py            # solo i prodotti senza immagine
    python strumenti/genera_grafica.py --tutti    # rigenera tutte le immagini
    python strumenti/genera_grafica.py --anteprima CARTELLA   # salva anche i file .jpg

Le immagini sono disegnate a doppia risoluzione e poi rimpicciolite
(supersampling) per avere bordi morbidi.
"""
import io
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CARTELLA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, CARTELLA)

W, H, S = 1200, 900, 2          # dimensione finale e fattore di supersampling


def R(v):
    return int(round(v * S))


def font(dimensione, grassetto=False):
    nomi = (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if grassetto
            else ["seguisb.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for nome in nomi:
        for cartella in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", ""):
            try:
                return ImageFont.truetype(os.path.join(cartella, nome), R(dimensione))
            except OSError:
                continue
    return ImageFont.load_default()


def esadecimale(c, alfa=255):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (alfa,)


# ---------------------------------------------------------------- sfondo
TEMI = {
    "Sensori":  ("#38bdf8", "#1e3a8a", "#0c1f4d"),
    "Gateway":  ("#818cf8", "#3730a3", "#1e1b4b"),
    "Software": ("#22d3ee", "#0e7490", "#0b1e33"),
    "Servizi":  ("#fbbf24", "#c2410c", "#431407"),
}


def sfondo(tema):
    chiaro, medio, scuro = TEMI.get(tema, TEMI["Sensori"])
    # Gradiente diagonale: immagine 2x2 con i colori agli angoli, ingrandita in modo bilineare
    base = Image.new("RGBA", (2, 2))
    base.putdata([esadecimale(medio), esadecimale(scuro), esadecimale(chiaro), esadecimale(medio)])
    img = base.resize((R(W), R(H)), Image.BILINEAR)
    # Aloni luminosi sfocati
    alone = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(alone)
    d.ellipse([R(-150), R(450), R(650), R(1150)], fill=esadecimale(chiaro, 120))
    d.ellipse([R(750), R(-250), R(1400), R(350)], fill=esadecimale("#ffffff", 40))
    img.alpha_composite(alone.filter(ImageFilter.GaussianBlur(R(110))))
    # Griglia di puntini
    d = ImageDraw.Draw(img)
    for x in range(40, W, 48):
        for y in range(40, H, 48):
            d.ellipse([R(x - 1.6), R(y - 1.6), R(x + 1.6), R(y + 1.6)], fill=(255, 255, 255, 22))
    return img


def ombra(img, box, intensita=110, sfocatura=28):
    strato = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(strato).ellipse([R(v) for v in box], fill=(0, 0, 0, intensita))
    img.alpha_composite(strato.filter(ImageFilter.GaussianBlur(R(sfocatura))))


def rett(d, box, raggio, **kw):
    d.rounded_rectangle([R(v) for v in box], radius=R(raggio), **kw)


def testo_centro(d, cx, cy, testo, f, colore):
    d.text((R(cx), R(cy)), testo, font=f, fill=colore, anchor="mm")


def firma(img):
    d = ImageDraw.Draw(img)
    d.text((R(48), R(H - 44)), "NORDWAVE", font=font(22, True), fill=(255, 255, 255, 120), anchor="lm")


# ---------------------------------------------------------------- oggetti
def sensore(img, valore, unita, colore_led, icona):
    ombra(img, (390, 735, 810, 800))
    d = ImageDraw.Draw(img)
    # antenna
    rett(d, (740, 150, 762, 330), 11, fill=(30, 41, 59, 255))
    d.ellipse([R(733), R(132), R(769), R(168)], fill=(30, 41, 59, 255))
    # corpo
    rett(d, (400, 300, 800, 760), 56, fill=(241, 245, 249, 255))
    rett(d, (400, 300, 800, 380), 56, fill=(255, 255, 255, 255))
    rett(d, (400, 340, 800, 380), 0, fill=(255, 255, 255, 255))
    # display
    rett(d, (445, 420, 755, 610), 26, fill=(15, 23, 42, 255))
    testo_centro(d, 600, 495, valore, font(84, True), (226, 240, 255, 255))
    testo_centro(d, 600, 572, unita, font(30), (125, 211, 252, 255))
    # LED e logo
    d.ellipse([R(450), R(660), R(478), R(688)], fill=esadecimale(colore_led))
    d.text((R(500), R(674)), icona, font=font(26, True), fill=(100, 116, 139, 255), anchor="lm")
    for i in range(4):  # griglia di aerazione
        rett(d, (650 + i * 26, 655, 664 + i * 26, 695), 6, fill=(203, 213, 225, 255))


def gateway(img, antenne, etichetta, porte):
    ombra(img, (230, 690, 970, 770))
    d = ImageDraw.Draw(img)
    xs = [330, 870] if antenne == 2 else [300, 600, 900]
    for x in xs:
        rett(d, (x - 13, 150, x + 13, 470), 13, fill=(15, 23, 42, 255))
        rett(d, (x - 24, 440, x + 24, 490), 10, fill=(51, 65, 85, 255))
    rett(d, (240, 470, 960, 730), 48, fill=(30, 41, 59, 255))
    rett(d, (240, 470, 960, 520), 48, fill=(51, 65, 85, 255))
    rett(d, (240, 500, 960, 520), 0, fill=(30, 41, 59, 255))
    # LED di stato
    for i, c in enumerate(["#22c55e", "#22c55e", "#38bdf8", "#f59e0b"]):
        d.ellipse([R(300 + i * 44), R(580), R(324 + i * 44), R(604)], fill=esadecimale(c))
    d.text((R(300), R(660)), etichetta, font=font(44, True), fill=(226, 232, 240, 255), anchor="lm")
    # porte
    for i in range(porte):
        x = 920 - (i + 1) * 54
        rett(d, (x, 568, x + 40, 616), 8, fill=(15, 23, 42, 255))
        rett(d, (x + 10, 580, x + 30, 604), 4, fill=(71, 85, 105, 255))


def schermo(img, plus):
    ombra(img, (300, 760, 900, 820), 90)
    d = ImageDraw.Draw(img)
    # monitor
    rett(d, (200, 170, 1000, 660), 36, fill=(15, 23, 42, 255))
    rett(d, (226, 196, 974, 634), 20, fill=(248, 250, 252, 255))
    rett(d, (560, 660, 640, 740), 0, fill=(30, 41, 59, 255))
    rett(d, (440, 730, 760, 770), 20, fill=(30, 41, 59, 255))
    # barra superiore e menu laterale della "dashboard"
    rett(d, (226, 196, 974, 250), 20, fill=(226, 232, 240, 255))
    rett(d, (226, 230, 974, 250), 0, fill=(226, 232, 240, 255))
    for i, c in enumerate(["#ef4444", "#f59e0b", "#22c55e"]):
        d.ellipse([R(250 + i * 30), R(214), R(268 + i * 30), R(232)], fill=esadecimale(c))
    for i in range(5):
        rett(d, (250, 280 + i * 40, 360, 296 + i * 40), 8, fill=(203, 213, 225, 255))
    # riquadri numerici
    for i, (num, c) in enumerate([("23.4°", "#0ea5e9"), ("98%", "#22c55e"), ("12", "#6366f1")]):
        x = 390 + i * 190
        rett(d, (x, 275, x + 170, 365), 16, fill=(255, 255, 255, 255), outline=(226, 232, 240, 255), width=R(2))
        d.text((R(x + 20), R(320)), num, font=font(38, True), fill=esadecimale(c), anchor="lm")
    # grafico a linee
    rett(d, (390, 385, 950, 610), 16, fill=(255, 255, 255, 255), outline=(226, 232, 240, 255), width=R(2))
    punti = [(410, 560), (480, 520), (550, 540), (620, 470), (690, 490), (760, 420), (830, 445), (930, 400)]
    area = punti + [(930, 595), (410, 595)]
    strato = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(strato).polygon([(R(x), R(y)) for x, y in area], fill=(14, 165, 233, 60))
    img.alpha_composite(strato)
    d = ImageDraw.Draw(img)
    d.line([(R(x), R(y)) for x, y in punti], fill=(14, 165, 233, 255), width=R(6), joint="curve")
    for x, y in punti:
        d.ellipse([R(x - 7), R(y - 7), R(x + 7), R(y + 7)], fill=(255, 255, 255, 255),
                  outline=(14, 165, 233, 255), width=R(3))
    if plus:
        # campanella di allarme e chip API
        d.ellipse([R(890), R(120), R(1050), R(280)], fill=(239, 68, 68, 255))
        d.pieslice([R(925), R(155), R(1015), R(245)], 180, 360, fill=(255, 255, 255, 255))
        rett(d, (925, 198, 1015, 222), 6, fill=(255, 255, 255, 255))
        d.ellipse([R(958), R(222), R(982), R(246)], fill=(255, 255, 255, 255))
        rett(d, (110, 560, 290, 640), 40, fill=(255, 255, 255, 255))
        testo_centro(d, 200, 600, "API", font(40, True), (14, 116, 144, 255))
        rett(d, (700, 130, 870, 196), 33, fill=(255, 255, 255, 255))
        testo_centro(d, 785, 163, "PLUS", font(34, True), (225, 29, 72, 255))


def ingranaggio(d, cx, cy, r, denti, colore):
    import math
    for i in range(denti):
        a = 2 * math.pi * i / denti
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        d.ellipse([R(x - r * .22), R(y - r * .22), R(x + r * .22), R(y + r * .22)], fill=colore)
    d.ellipse([R(cx - r), R(cy - r), R(cx + r), R(cy + r)], fill=colore)


def installazione(img):
    ombra(img, (330, 740, 870, 810))
    d = ImageDraw.Draw(img)
    ingranaggio(d, 470, 400, 150, 10, (255, 255, 255, 235))
    d.ellipse([R(410), R(340), R(530), R(460)], fill=(194, 65, 12, 255))
    ingranaggio(d, 760, 560, 110, 8, (254, 243, 199, 255))
    d.ellipse([R(715), R(515), R(805), R(605)], fill=(154, 52, 18, 255))
    # chiave inglese
    strato = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(strato)
    rett(ds, (560, 360, 620, 800), 30, fill=(30, 41, 59, 255))
    ds.ellipse([R(515), R(250), R(665), R(400)], fill=(30, 41, 59, 255))
    rett(ds, (565, 230, 615, 330), 10, fill=(0, 0, 0, 0))
    strato = strato.rotate(-35, center=(R(590), R(520)), resample=Image.BICUBIC)
    img.alpha_composite(strato)
    d = ImageDraw.Draw(img)
    rett(d, (760, 170, 1070, 250), 40, fill=(255, 255, 255, 255))
    testo_centro(d, 890, 210, "Collaudo", font(34, True), (21, 128, 61, 255))
    d.line([(R(1000), R(212)), (R(1018), R(230)), (R(1045), R(192))], fill=(21, 128, 61, 255),
           width=R(9), joint="curve")  # segno di spunta disegnato


def assistenza(img):
    ombra(img, (360, 740, 840, 810))
    d = ImageDraw.Draw(img)
    # cuffia
    d.arc([R(380), R(200), R(820), R(640)], 180, 360, fill=(255, 255, 255, 255), width=R(46))
    rett(d, (340, 400, 470, 640), 50, fill=(255, 255, 255, 255))
    rett(d, (730, 400, 860, 640), 50, fill=(255, 255, 255, 255))
    rett(d, (370, 440, 440, 600), 30, fill=(194, 65, 12, 255))
    rett(d, (760, 440, 830, 600), 30, fill=(194, 65, 12, 255))
    d.arc([R(560), R(500), R(830), R(760)], 20, 120, fill=(255, 255, 255, 255), width=R(16))
    rett(d, (520, 700, 640, 750), 25, fill=(255, 255, 255, 255))
    # badge 24/7
    d.ellipse([R(860), R(130), R(1080), R(350)], fill=(255, 255, 255, 255))
    testo_centro(d, 970, 225, "24/7", font(62, True), (194, 65, 12, 255))
    testo_centro(d, 970, 290, "sempre attivi", font(24), (120, 53, 15, 255))


# Disegno per ogni prodotto (per nome); i prodotti nuovi usano quello della categoria
DISEGNI = {
    "Sensore di temperatura T1": lambda i: sensore(i, "23.4", "°C  temperatura", "#22c55e", "T1"),
    "Sensore di umidità H2": lambda i: sensore(i, "58%", "umidità relativa", "#38bdf8", "H2 · IP67"),
    "Sensore di vibrazione V3": lambda i: sensore(i, "2.1", "mm/s  vibrazione", "#f59e0b", "V3"),
    "Gateway Edge G10": lambda i: gateway(i, 2, "EDGE G10", 3),
    "Gateway Edge G20 Pro": lambda i: gateway(i, 3, "EDGE G20 PRO", 6),
    "Nordwave Cloud Base": lambda i: schermo(i, False),
    "Nordwave Cloud Plus": lambda i: schermo(i, True),
    "Installazione e collaudo": installazione,
    "Contratto di assistenza 24/7": assistenza,
}
PER_CATEGORIA = {
    "Sensori": lambda i: sensore(i, "OK", "sensore Nordwave", "#22c55e", "NW"),
    "Gateway": lambda i: gateway(i, 2, "GATEWAY", 4),
    "Software": lambda i: schermo(i, False),
    "Servizi": assistenza,
}


def immagine_prodotto(nome, categoria):
    img = sfondo(categoria)
    disegno = DISEGNI.get(nome) or PER_CATEGORIA.get(categoria) or PER_CATEGORIA["Sensori"]
    disegno(img)
    firma(img)
    finale = img.resize((W, H), Image.LANCZOS).convert("RGB")
    buffer = io.BytesIO()
    finale.save(buffer, "JPEG", quality=88, optimize=True, progressive=True)
    return buffer.getvalue()


def logo_png(lato=192):
    """Marchio Nordwave: quadrato arrotondato blu con tre onde bianche."""
    import math
    k = 4
    img = Image.new("RGBA", (lato * k, lato * k), (0, 0, 0, 0))
    base = Image.new("RGBA", (2, 2))
    base.putdata([esadecimale("#1e40af"), esadecimale("#2563eb"),
                  esadecimale("#2563eb"), esadecimale("#22d3ee")])
    grad = base.resize(img.size, Image.BILINEAR)
    maschera = Image.new("L", img.size, 0)
    ImageDraw.Draw(maschera).rounded_rectangle([0, 0, lato * k - 1, lato * k - 1], radius=int(lato * k * .26), fill=255)
    img.paste(grad, (0, 0), maschera)
    d = ImageDraw.Draw(img)
    L = lato * k
    for j, y0 in enumerate((.36, .52, .68)):
        punti = [(L * .2 + t * L * .6, L * y0 + math.sin(t * 2 * math.pi) * L * .055) for t in [i / 60 for i in range(61)]]
        d.line(punti, fill=(255, 255, 255, 255 - j * 55), width=int(L * .07), joint="curve")
        for p in (punti[0], punti[-1]):
            r = L * .035
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(255, 255, 255, 255 - j * 55))
    return img.resize((lato, lato), Image.LANCZOS)


def main():
    import DB_tool
    tutti = "--tutti" in sys.argv
    anteprima = sys.argv[sys.argv.index("--anteprima") + 1] if "--anteprima" in sys.argv else None

    percorso_logo = os.path.join(CARTELLA, "static", "logo-email.png")
    logo_png().save(percorso_logo, optimize=True)
    print("Logo salvato in", percorso_logo)

    for p in DB_tool.cerca_prodotti():
        if p["ha_immagine"] and not tutti:
            print(f"  = {p['nome']} (ha già un'immagine)")
            continue
        dati = immagine_prodotto(p["nome"], p["categoria"])
        DB_tool.imposta_immagine_prodotto(p["id"], dati, "image/jpeg")
        print(f"  + {p['nome']}: {len(dati) // 1024} KB salvati nel database")
        if anteprima:
            os.makedirs(anteprima, exist_ok=True)
            with open(os.path.join(anteprima, f"{p['id']}.jpg"), "wb") as f:
                f.write(dati)


if __name__ == "__main__":
    main()
