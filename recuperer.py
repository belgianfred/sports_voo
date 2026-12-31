#!/usr/bin/env python3
"""Programme sport des chaînes VOO (TV de base et option Orange Sports).

VOO ne publie pas de guide lisible par un script. Les émissions viennent donc de :
  - guide       : guide TV Pickx, pour les chaînes que VOO diffuse aussi (DAZN, La Une, TF1...)
  - calendrier  : calendrier Pickx Sports, pour DAZN les semaines suivantes (sans heures)
  - playsports  : calendrier Telenet, pour Play Sports 1 et 2
  - voosport    : mon-programme-tv.be, pour VOOsport World 1 et 2
Les numéros sont ceux de la liste officielle VOO. Écrit programme.js, que index.html affiche.

Aucune dépendance : Python 3.9 ou plus récent suffit.
"""
import html as html_lib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.prod-ntvbe.tvapi-web.pickx.be/AGL/1.5/A/NLD/WEB/PXS/TRAY/"
REGION = 4  # liste de chaînes Proximus utilisée pour retrouver les émissions
OFFRES = "136,145,154,160,193,196,214,217,223,226,232"  # celles que le site public affiche
URL_CALENDRIER = "https://sports.pickx.be/nl/"
URL_PLAYSPORTS = ("https://www2.telenet.be/residential/nl/producten/telenet-tv/"
                  "play-sports/sportkalender.html")
URL_VOOSPORT = "https://www.mon-programme-tv.be/chaine/"
JOURS = 8
SORTIE = Path(__file__).resolve().parent / "programme.js"
PREFIXE = "window.PROGRAMME = "
BRUXELLES = ZoneInfo("Europe/Brussels")
PAUSE = 0.15  # secondes entre deux demandes, pour ménager le site

MOIS = {m: i for i, m in enumerate(
    "januari februari maart april mei juni juli augustus september "
    "oktober november december".split(), 1)}
LANGUES = {"nld": "NL", "dut": "NL", "fra": "FR", "fre": "FR", "eng": "EN", "deu": "DE",
           "ger": "DE", "ita": "IT", "spa": "ES", "por": "PT", "ara": "AR", "tur": "TR"}
RESUMES = re.compile(r"samenvatting|jaaroverzicht|highlights|hoogtepunten|\bbest of\b|matchdag|weekly|"
                     r"match of the day|final score|\bpodcast\b|\br[ée]sum[ée]", re.I)
FITNESS = re.compile(r"nederland in beweging|yoga|fitness|sport [àa] la maison|aerobic|pilates", re.I)
MAGAZINES = "Samenvattingen en magazines"
# Le premier motif trouvé gagne : du plus précis au plus général.
SPORTS = [(re.compile(m, re.I), s) for m, s in [
    (r"american ?football|football ?am[ée]rican|football ?am[ée]ricain|\bnfl\b", "American football"),
    (r"veldrij|cyclo-?\s?cross|superprestige|x[²2]o badkamers", "Veldrijden"),
    (r"zaalvoetbal|futsal", "Zaalvoetbal"),
    (r"mountain ?bik|\bvtt\b|\bbmx\b", "Mountainbike"),
    (r"basket|\bnba\b|\bbnxt\b", "Basketbal"),
    (r"beach.?voll|volley", "Volleybal"),
    (r"handbal", "Handbal"),
    (r"ice ?hockey|ijshockey|hockey sur glace|\bnhl\b", "IJshockey"),
    (r"hockey", "Hockey"),
    (r"padel", "Padel"),
    (r"table ?tennis|tafeltennis|tennis de table", "Tafeltennis"),
    (r"tennis", "Tennis"),
    (r"darts|fl[ée]chettes", "Darts"),
    (r"snooker|billiard|biljart|\bpool\b", "Snooker"),
    (r"formul[ea] ?[1e]|\bf1\b|motor|\bmoto|\brally|\bdtm\b|nascar|\bcar racing|autosport|racing cars|karting|automobil|sports? m[ée]cani|superbike", "Autosport"),
    (r"biathlon|\bski|skiing|skiën|langlauf|snowboard|schansspring|bobsle|\bluge|skeleton|schaats|skating|patinage|bobsleigh|sports? d.hiver|curling|winter ?sport|wintersports", "Wintersport"),
    (r"golf", "Golf"),
    (r"rugby", "Rugby"),
    (r"box(ing|en|e)\b|boks|\bmma\b|\bufc\b|kickbox|wrestl|worstel|judo|karate|martial|\bglory\b", "Vechtsport"),
    (r"horse|equestr|paarden|jumping|ruitersport|hippi|[ée]quitation|jumping", "Paardensport"),
    (r"athleti[ck]s|atletiek|athl[ée]tisme|cross-country|marathon|running|trail run|golden trail|walking", "Atletiek"),
    (r"swim|zwem|natation|voile|aviron|water ?sport|sailing|zeil|surf|rowing|roeien|diving", "Watersport"),
    (r"baseball|\bmlb\b|honkbal", "Honkbal"),
    (r"cricket", "Cricket"),
    (r"triathlon", "Triatlon"),
    (r"gymnast|gymnique|turnen", "Turnen"),
    (r"cycling|wielren|cyclisme|\bronde van\b|\btour de\b", "Wielrennen"),
    (r"soccer|football|voetbal", "Voetbal"),
]]


# ----------------------------------------------------------------- Outils
def telecharger(url):
    for essai in range(3):
        try:
            requete = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (programme sport pour agences)",
                "Accept-Language": "nl-BE,nl;q=0.9",
                "Origin": "https://tv.pickx.be", "Referer": "https://tv.pickx.be/"})
            with urllib.request.urlopen(requete, timeout=40) as reponse:
                return reponse.read().decode("utf-8", "replace")
        except OSError:
            if essai == 2:
                raise
            time.sleep(2 + 3 * essai)


def api(chemin, **parametres):
    time.sleep(PAUSE)
    donnees = json.loads(telecharger(API + chemin + "?" + urllib.parse.urlencode(parametres)))
    if donnees.get("resultCode") != "OK":
        raise ValueError(f"{chemin} : {donnees.get('message') or donnees.get('resultCode')}")
    return donnees["resultObj"]


def propre(texte):
    texte = html_lib.unescape(texte or "").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", texte).strip()


def trouver_sport(*textes):
    for texte in textes:
        for motif, sport in SPORTS:
            if texte and motif.search(texte):
                return sport
    return None


# ------------------------------------------------- Numéros VOO (liste du 11/10/2026)
# (nom dans le guide, langue) -> (nom affiché, numéro, groupe, zone)
# zone : "Bxl" = Bruxelles seulement, "DG" = Communauté germanophone seulement.
VOO = {
    ("DAZN 1", "FR"): ("DAZN 1", 35, "orange", ""),
    ("DAZN 2", "FR"): ("DAZN 2", 36, "orange", ""),
    ("DAZN Pro League 1", "FR"): ("DAZN Pro League 1", 37, "orange", ""),
    ("DAZN Pro League 2", "FR"): ("DAZN Pro League 2", 38, "orange", ""),
    ("DAZN Pro League 1", "NL"): ("DAZN Pro League 1", 156, "orange", "Bxl"),
    ("DAZN Pro League 2", "NL"): ("DAZN Pro League 2", 157, "orange", "Bxl"),
    ("DAZN 1", "NL"): ("DAZN 1", 158, "orange", "Bxl"),
    ("DAZN 2", "NL"): ("DAZN 2", 159, "orange", "Bxl"),
    ("Motorvision+", "EN"): ("Motor Vision +", 39, "sport", ""),
    ("RTBF La Une", "FR"): ("La Une", 1, "algemeen", ""),
    ("RTBF Tipik TV", "FR"): ("Tipik", 2, "algemeen", ""),
    ("RTBF La Trois", "FR"): ("La Trois", 3, "algemeen", ""),
    ("RTL tvi", "FR"): ("RTL tvi", 4, "algemeen", ""),
    ("RTL club", "FR"): ("RTL club", 5, "algemeen", ""),
    ("RTL plug", "FR"): ("RTL plug", 6, "algemeen", ""),
    ("TF1", "FR"): ("TF1", 7, "algemeen", ""),
    ("France 2", "FR"): ("France 2", 8, "algemeen", ""),
    ("France 3", "FR"): ("France 3", 9, "algemeen", ""),
    ("arte Belgique", "FR"): ("Arte Belgique", 10, "algemeen", ""),
    ("AB3", "FR"): ("AB3", 14, "algemeen", ""),
    ("TV5 Monde", "FR"): ("TV5 Monde", 15, "algemeen", ""),
    ("LN24", "FR"): ("LN24", 16, "algemeen", ""),
    ("France 5", "FR"): ("France 5", 17, "algemeen", ""),
    ("TMC", "FR"): ("TMC", 19, "algemeen", ""),
    ("Be1", "FR"): ("Be 1", 21, "algemeen", ""),
    ("Be Séries", "FR"): ("Be Séries", 23, "algemeen", ""),
    ("Be Ciné", "FR"): ("Be Ciné", 24, "algemeen", ""),
    ("RTL district", "FR"): ("RTL district", 88, "algemeen", ""),
    ("TREK", "FR"): ("Trek TV", 89, "algemeen", ""),
    ("National Geographic", "FR"): ("National Geographic", 90, "algemeen", ""),
    ("LCI", "FR"): ("LCI", 140, "algemeen", ""),
    ("Euronews", "FR"): ("Euronews", 141, "algemeen", ""),
    ("France 24", "FR"): ("France 24", 142, "algemeen", ""),
    ("VRT 1", "NL"): ("VRT 1", 150, "algemeen", ""),
    ("VRT Canvas", "NL"): ("VRT Canvas", 151, "algemeen", ""),
    ("Ketnet", "NL"): ("Ketnet", 152, "algemeen", ""),
    ("Play", "NL"): ("Play", 153, "algemeen", "Bxl"),
    ("Play Fictie", "NL"): ("Play Fictie", 154, "algemeen", "Bxl"),
    ("VTM 3", "NL"): ("VTM 3", 155, "algemeen", "Bxl"),
    ("VTM", "NL"): ("VTM", 160, "algemeen", "Bxl"),
    ("VTM 2", "NL"): ("VTM 2", 161, "algemeen", "Bxl"),
    ("VTM Gold", "NL"): ("VTM Gold", 163, "algemeen", "Bxl"),
    ("NPO 1", "NL"): ("NPO 1", 166, "algemeen", ""),
    ("NPO 2", "NL"): ("NPO 2", 167, "algemeen", ""),
    ("NPO 3", "NL"): ("NPO 3", 168, "algemeen", ""),
    ("ARD", "DE"): ("ARD", 170, "algemeen", "DG"),
    ("ZDF", "DE"): ("ZDF", 171, "algemeen", ""),
    ("BRF Fernsehen", "DE"): ("BRF-TV", 178, "algemeen", ""),
    ("BBC One", "EN"): ("BBC One", 180, "algemeen", ""),
    ("BBC Two", "EN"): ("BBC Two", 181, "algemeen", ""),
    ("RAI Uno", "IT"): ("RAI 1", 190, "algemeen", ""),
    ("RAI Tre", "IT"): ("RAI 3", 192, "algemeen", ""),
    ("TVE Internacional", "ES"): ("TVE", 194, "algemeen", ""),
}


def fiche(n, nr, g="orange", l="FR", r=""):
    return {"n": n, "l": l, "g": g, "nr": nr, "r": r}


PLAYSPORTS = {"Play Sports 1": fiche("Play Sports 1", 33), "Play Sports 2": fiche("Play Sports 2", 34)}
VOOSPORT = {"302/programme-television-voo-sport-world-1": fiche("VOOsport World 1", 30),
            "303/programme-television-voo-sport-world-2": fiche("VOOsport World 2", 31)}


# ---------------------------------------------------------------- Chaînes


def lire_chaines():
    chaines, debut, total = {}, 0, 1
    while debut < total:
        lot = api("LIVECHANNELS", filter_regionId=REGION, filter_technicalPackages=OFFRES,
                  filter_isAdult="false", **{"from": debut, "to": debut + 49, "sortOrder": "asc"})
        total = lot.get("total", 0)
        if not lot.get("containers"):
            break
        debut += len(lot["containers"])
        for c in lot["containers"]:
            m = c["metadata"]
            nom = propre(m["channelName"])
            numeros = [r["regionalChannelNumber"] for r in c.get("regions", [])
                       if r.get("regionId") == REGION and r.get("regionalChannelNumber")]
            cle = (re.sub(r"\s+[NF]$", "", nom), LANGUES.get((m.get("channelLanguage") or "").lower(), "--"))
            if m.get("isAdult") or not numeros or min(numeros) >= 800 or cle not in VOO:  # 800+ = radios
                continue
            n, nr, g, r = VOO[cle]
            chaines[m["channelId"]] = dict(fiche(n, nr, g, cle[1], r), rang=max(numeros))
    if len(chaines) < 20:
        raise ValueError(f"seulement {len(chaines)} chaînes trouvées")
    # La même chaîne existe parfois en plusieurs exemplaires : on garde celui du bloc sport.
    uniques = {}
    for canal, f in sorted(chaines.items(), key=lambda c: -c[1].pop("rang")):
        uniques.setdefault(f["nr"], canal)
    absentes = sorted(v[0] for v in VOO.values() if v[1] not in uniques)
    if absentes:
        print("Note : chaînes VOO absentes du guide :", ", ".join(absentes))
    return {canal: chaines[canal] for canal in uniques.values()}


# ------------------------------------------------------------------ Guide
def lire_lot(ids, debut, fin):
    """Programmes de plusieurs chaînes ; coupe la demande si la réponse est incomplète."""
    r = api("EPG", filter_startTime=debut, filter_endTime=fin,
            filter_channelIds=",".join(map(str, ids)), metasubset="epg_small")
    programmes = [(p.get("channel", {}).get("channelId") or c["metadata"]["channelId"], p["metadata"])
                  for c in r.get("containers", []) for p in c.get("containers", [])]
    if r.get("total", 0) > len(programmes):
        if len(ids) > 1:
            m = len(ids) // 2
            return lire_lot(ids[:m], debut, fin) + lire_lot(ids[m:], debut, fin)
        if fin - debut > 2 * 3600 * 1000:
            m = (debut + fin) // 2
            return lire_lot(ids, debut, m) + lire_lot(ids, m, fin)
    return programmes


def garder(m, chaine):
    """Transforme un programme du guide en ligne de la page, ou None."""
    brut = propre(m.get("title"))
    genres = " ".join(m.get("genres") or [])
    direct = bool(re.match(r"(LIVE|EN DIRECT|DIRECT)\s*:", brut, re.I))
    if "Filler" in genres or not (direct or m.get("subcategory") == "Sports"):
        return None
    if chaine["g"] == "orange" and not direct:
        return None         # rediffusion ou magazine
    titre = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", brut, flags=re.I)
    mots = (m.get("extendedMetadata") or {}).get("keywords", "")
    detail = propre(m.get("episodeTitle")) or propre(m.get("longDescription"))
    detail = re.sub(r"^(LIVE|EN DIRECT|DIRECT)\s*:\s*", "", detail, flags=re.I)
    if FITNESS.search(titre):
        return None
    if not direct and (re.search(r"magazine|documentary|\btalk|news", genres, re.I) or RESUMES.search(titre + " " + detail)):
        sport = MAGAZINES
    elif trouver_sport(titre) == "Veldrijden":
        sport = "Veldrijden"    # Proximus le range parfois dans « Cycling »
    else:
        sport = trouver_sport(genres, titre, mots, detail) or "Andere sport"
    if len(detail) > 110:
        detail = detail[:107].rsplit(" ", 1)[0] + "…"
    if detail.strip(".").lower() in ("", titre.lower(), "sports"):
        detail = ""
    d = datetime.fromtimestamp(m["airingStartTime"] / 1000, BRUXELLES)
    f = datetime.fromtimestamp(m["airingEndTime"] / 1000, BRUXELLES)
    return {"d": d.date().isoformat(), "h": d.strftime("%H:%M"), "f": f.strftime("%H:%M"),
            "s": m["airingStartTime"], "e": m["airingEndTime"], "sport": sport,
            "t": titre, "st": detail, "live": direct, "z": [chaine]}


def regrouper(lignes):
    """Même émission au même moment sur plusieurs chaînes = une seule ligne."""
    lignes.sort(key=lambda x: (x["s"], x["z"][0]["nr"]))
    resultat = []
    for x in lignes:
        for y in reversed(resultat):
            if x["s"] - y["s"] > 30 * 60 * 1000:
                continue
            if (y["t"].lower() == x["t"].lower() and y["live"] == x["live"] and y["sport"] == x["sport"]
                    and x["z"][0]["nr"] not in [z["nr"] for z in y["z"]]):
                y["z"] += x["z"]
                y["e"], y["f"] = max((y["e"], y["f"]), (x["e"], x["f"]))
                break
        else:
            resultat.append(x)
    # Émission découpée en morceaux qui se suivent sur la même chaîne = une seule ligne.
    suite = []
    for y in resultat:
        y["z"].sort(key=lambda z: z["nr"])
        x = next((x for x in suite[-60:] if x["e"] == y["s"] and x["t"] == y["t"] and x["z"] == y["z"]
                  and x["sport"] == y["sport"] and not y["live"]), None)
        if x:
            x["e"], x["f"] = y["e"], y["f"]
        else:
            suite.append(y)
    return suite


def lire_guide(aujourdhui):
    chaines = lire_chaines()
    ids, lignes, vus, rates, demandes = list(chaines), [], set(), 0, 0
    for j in range(JOURS):
        jour = aujourdhui + timedelta(days=j)
        debut, fin = (int(datetime(x.year, x.month, x.day, tzinfo=BRUXELLES).timestamp() * 1000)
                      for x in (jour, jour + timedelta(days=1)))
        for i in range(0, len(ids), 10):
            demandes += 1
            try:
                lot = lire_lot(ids[i:i + 10], debut, fin - 1)
            except (OSError, ValueError, KeyError) as e:
                rates += 1
                print(f"Note : {jour} lot {i // 10 + 1} non lu ({e})")
                continue
            for canal, m in lot:
                cle = (canal, m.get("airingStartTime"))
                if canal not in chaines or not cle[1] or cle in vus:
                    continue
                vus.add(cle)
                ligne = garder(m, chaines[canal])
                if ligne:
                    lignes.append(ligne)
    if rates * 5 > demandes:
        raise ValueError(f"{rates} demandes sur {demandes} ont échoué")
    if not lignes:
        raise ValueError("aucun sport trouvé : le guide a peut-être changé")
    print(f"Guide : {len(chaines)} chaînes, {len(vus)} programmes, {len(lignes)} de sport")
    dernier = max(datetime.fromtimestamp(s / 1000, BRUXELLES).date() for _, s in vus)
    return {"items": regrouper(lignes), "jusqu_au": dernier.isoformat(),
            "chaines": sorted([*chaines.values(), *PLAYSPORTS.values(), *VOOSPORT.values()],
                              key=lambda c: c["nr"])}


# ------------------------------------------------------------- Calendrier
class LecteurCalendrier(HTMLParser):
    """<h2>Zaterdag 26 december</h2> puis des <li> : sport, match, chaîne."""

    def __init__(self):
        super().__init__()
        self.titre = self.ligne = None
        self.jour, self.lignes = "", []

    def handle_starttag(self, tag, attrs):
        if tag == "h2":
            self.titre = []
        elif tag == "li":
            self.ligne = []

    def handle_endtag(self, tag):
        if tag == "h2" and self.titre is not None:
            self.jour, self.titre = propre("".join(self.titre)), None
        elif tag == "li" and self.ligne is not None:
            if len(self.ligne) >= 3:
                self.lignes.append((self.jour, self.ligne))
            self.ligne = None

    def handle_data(self, data):
        if self.titre is not None:
            self.titre.append(data)
        elif self.ligne is not None and propre(data):
            self.ligne.append(propre(data))


def deviner_annee(jour, mois, aujourdhui):
    options = []
    for annee in (aujourdhui.year - 1, aujourdhui.year, aujourdhui.year + 1):
        try:
            options.append(date(annee, mois, jour))
        except ValueError:
            pass
    return min(options, key=lambda d: abs((d - aujourdhui).days))


def lire_calendrier(page, aujourdhui):
    lecteur = LecteurCalendrier()
    lecteur.feed(page)
    items = []
    for titre, morceaux in lecteur.lignes:
        d = re.search(r"(\d{1,2})\s+([a-z]+)", titre.lower())
        intitule = " ".join(morceaux[1:-1])
        if not d or d.group(2) not in MOIS or "podcast" in intitule.lower():
            continue
        m = re.match(r"(.*?)\s*((?:\d+/)+\d+)$", morceaux[-1])   # « DAZN Pro League 1/2 »
        noms = [f"{m.group(1)} {n}" for n in m.group(2).split("/")] if m else [morceaux[-1]]
        competition, sep, reste = intitule.partition(": ")
        items.append({
            "d": deviner_annee(int(d.group(1)), MOIS[d.group(2)], aujourdhui).isoformat(),
            "sport": trouver_sport(morceaux[0]) or morceaux[0],
            "t": reste if sep else intitule, "st": competition if sep else "", "noms": noms})
    if not items:
        raise ValueError("aucune ligne trouvée : la page a peut-être changé")
    return {"items": items}


def completer(calendrier, guide):
    """Jours après la fin du guide TV : pas d'heure, numéros pris dans la liste des chaînes."""
    resultat = []
    for x in calendrier["items"]:
        if x["d"] <= guide["jusqu_au"]:
            continue
        z = [c for nom in x["noms"] for c in guide["chaines"]
             if c["g"] == "orange" and c["n"].lower() == nom.lower()]
        if not z:
            continue        # chaîne que VOO ne diffuse pas
        resultat.append({"d": x["d"], "h": None, "f": None, "s": None, "e": None, "sport": x["sport"],
                         "t": x["t"], "st": x["st"], "live": False, "z": z})
    return sorted(resultat, key=lambda x: x["d"])


# ---------------------------------------------------- Play Sports (calendrier Telenet)
class LecteurTelenet(HTMLParser):
    """Transforme la page en lignes : ('h2'|'p'|'autre', texte)."""
    BLOCS = {"div", "section", "table", "tr", "td", "th", "ul", "li", "h1", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.lignes, self.tampon, self.mode, self.muet = [], [], "autre", 0

    def vider(self):
        texte = propre("".join(self.tampon))
        if texte:
            self.lignes.append((self.mode, texte))
        self.tampon = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.muet += 1
        elif tag == "br" or tag in self.BLOCS:
            self.vider()
        elif tag in ("h2", "p"):
            self.vider()
            self.mode = tag

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.muet = max(0, self.muet - 1)
        elif tag in ("h2", "p"):
            self.vider()
            self.mode = "autre"
        elif tag in self.BLOCS:
            self.vider()

    def handle_data(self, data):
        if not self.muet:
            self.tampon.append(data)


LIGNE_TELENET = re.compile(r"^(\d{1,2})/(\d{1,2})\s+(.+?)\s+(\d{1,2})\s*[uUhH:]\s*(\d{2})\s*\|\s*(.+)$")


def ligne(jour, heure, fin, sport, titre, detail, direct, chaine, duree):
    """fin = heure de fin connue (datetime) ou None ; duree = minutes supposées pour savoir quand retirer la ligne."""
    debut = datetime(jour.year, jour.month, jour.day, *heure, tzinfo=BRUXELLES)
    e = fin or debut + timedelta(minutes=duree)
    return {"d": debut.date().isoformat(), "h": debut.strftime("%H:%M"), "f": fin.strftime("%H:%M") if fin else None,
            "s": int(debut.timestamp() * 1000), "e": int(e.timestamp() * 1000), "sport": sport,
            "t": titre, "st": detail, "live": direct, "z": [chaine]}


def lire_playsports(page, aujourdhui):
    lecteur = LecteurTelenet()
    lecteur.feed(page)
    lecteur.vider()
    items, lues, rubrique, competition = [], 0, "", ""
    for mode, texte in lecteur.lignes:
        m = LIGNE_TELENET.match(texte)
        if mode == "h2":
            rubrique, competition = texte, ""
        elif m:
            lues += 1
            jour, mois, titre, h, mn, chaines = m.groups()
            for nom in (propre(c) for c in re.split(r"\s*(?:,|&|\+| en )\s*", chaines)):
                if nom in PLAYSPORTS:
                    items.append(ligne(deviner_annee(int(jour), int(mois), aujourdhui), (int(h), int(mn)), None,
                                       trouver_sport(rubrique) or "Andere sport", titre, competition, True,
                                       PLAYSPORTS[nom], 135))
        elif mode == "autre":
            competition = texte
    if not lues:
        raise ValueError("aucune ligne trouvée : la page a peut-être changé")
    return {"items": items}


# --------------------------------------------- VOOsport World (mon-programme-tv.be)
def lire_voosport_jour(page, jour, chaine):
    """Une journée d'une chaîne. L'affiche exacte et le direct n'y sont pas toujours indiqués."""
    emissions = []
    for bloc in page.partition("day_sublist")[2].split('<div class="box')[1:]:
        champs = {}
        for classe in ("hour", "title", "episode", "type"):
            m = re.search(r'class="%s[ "][^>]*>(.*?)</(?:a|span)>' % classe, bloc, re.S)
            champs[classe] = propre(re.sub(r"<[^>]+>", " ", m.group(1))) if m else ""
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", champs["hour"])
        if not m or not champs["title"]:
            continue
        if emissions and (int(m.group(1)), int(m.group(2))) < emissions[-1][1]:
            jour += timedelta(days=1)       # la grille continue après minuit
        emissions.append((jour, (int(m.group(1)), int(m.group(2))), champs))
    items = []
    for i, (j, heure, c) in enumerate(emissions):
        titre, detail = c["title"], c["episode"]
        if re.search(r"bient[ôo]t sur voo|fin des programmes", titre, re.I):
            continue
        debut = datetime(j.year, j.month, j.day, *heure, tzinfo=BRUXELLES)
        fin = None
        if i + 1 < len(emissions):
            s = emissions[i + 1]
            fin = datetime(s[0].year, s[0].month, s[0].day, *s[1], tzinfo=BRUXELLES)
            if fin - debut > timedelta(hours=4):
                fin = None
        sport = trouver_sport(titre, detail) or "Andere sport"
        if not c["type"].lower().startswith("sport") or RESUMES.search(titre + " " + detail):
            sport = MAGAZINES
        items.append(ligne(j, heure, fin, sport, titre, "" if detail.lower() == titre.lower() else detail,
                           False, chaine, 150))
    return emissions, items


def lire_voosport(aujourdhui):
    items, vus, lues = [], set(), 0
    for site_id, chaine in VOOSPORT.items():
        for j in range(JOURS):
            jour = aujourdhui + timedelta(days=j)
            time.sleep(1)
            page = telecharger(f"{URL_VOOSPORT}{jour:%d%m%Y}/{site_id}.html")
            emissions, lot = lire_voosport_jour(page, jour, chaine)
            lues += len(emissions)
            for x in lot:
                if (chaine["nr"], x["s"]) not in vus:
                    vus.add((chaine["nr"], x["s"]))
                    items.append(x)
    if not lues:
        raise ValueError("aucune émission trouvée : la page a peut-être changé")
    return {"items": items}


# ----------------------------------------------------------------- Écriture
def ancien_programme():
    try:
        texte = SORTIE.read_text(encoding="utf-8").strip()
        return json.loads(texte[len(PREFIXE):].rstrip(";"))
    except (OSError, ValueError):
        return {}


def construire(sources, maintenant, ancien):
    lu, etat, erreurs = {}, {}, []
    for nom, fonction in sources.items():
        try:
            lu[nom] = fonction(maintenant.date())
            etat[nom] = {"ok": True, "lu_le": maintenant.isoformat(timespec="minutes")}
        except Exception as e:  # une source en panne ne doit pas vider la page
            erreurs.append(f"{nom} : {e}")
            etat[nom] = {"ok": False, "lu_le": ancien.get("sources", {}).get(nom, {}).get("lu_le")}

    def anciens(nom):
        return [x for x in ancien.get("items", []) if x.get("src") == nom]

    guide = lu.get("guide") or {
        "items": anciens("guide"), "chaines": ancien.get("chaines", []),
        "jusqu_au": ancien.get("jusqu_au") or (maintenant.date() - timedelta(days=1)).isoformat()}
    lots = {
        "guide": guide["items"],
        "calendrier": completer(lu["calendrier"], guide) if "calendrier" in lu
        else [x for x in anciens("calendrier") if x["d"] > guide["jusqu_au"]],
        "playsports": lu["playsports"]["items"] if "playsports" in lu else anciens("playsports"),
        "voosport": lu["voosport"]["items"] if "voosport" in lu else anciens("voosport"),
    }
    aujourdhui, debut = maintenant.date().isoformat(), int(maintenant.timestamp() * 1000)
    items = [dict(x, src=nom) for nom, lot in lots.items() for x in lot
             if (x["e"] > debut if x["e"] else x["d"] >= aujourdhui)]
    items.sort(key=lambda x: (x["d"], x["h"] or "99:99", x["z"][0]["nr"]))
    return {"sources": etat, "jusqu_au": guide["jusqu_au"], "chaines": guide["chaines"], "items": items}, erreurs


def ecrire(programme):
    SORTIE.write_text(PREFIXE + json.dumps(programme, ensure_ascii=False, separators=(",", ":")) + ";\n",
                      encoding="utf-8")


def main():
    programme, erreurs = construire({
        "guide": lire_guide,
        "calendrier": lambda j: lire_calendrier(telecharger(URL_CALENDRIER), j),
        "playsports": lambda j: lire_playsports(telecharger(URL_PLAYSPORTS), j),
        "voosport": lire_voosport,
    }, datetime.now(BRUXELLES), ancien_programme())
    ecrire(programme)
    for nom, n in Counter(x["src"] for x in programme["items"]).items():
        print(f"{nom} : {n} lignes")
    print(f"{len(programme['items'])} lignes écrites dans {SORTIE.name}")
    for sport, n in Counter(x["sport"] for x in programme["items"]).most_common():
        print(f"  {n:4} {sport}")
    for e in erreurs:
        print("ERREUR", e, file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
