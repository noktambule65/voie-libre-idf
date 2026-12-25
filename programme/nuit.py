#!/usr/bin/env python3
"""Horaires prévus des RER et Transilien pour Voie libre : préparés chaque nuit, puis publiés sur GitHub Pages
(branche « pages »), dans le même format que les trains et cars TER du dépôt voie-libre-donnees.

Sources (SNCF, licence ODbL) :
  - « Horaires des lignes Transilien » (GTFS, environ 11 Mo) : RER A à E (parties RATP des RER A et B comprises),
    lignes H, J, K, L, N, P, R, U, V, et leurs cars de remplacement ;
  - la table de transcodification jointe au même jeu de données : elle relie les arrêts du fichier (identifiants
    Île-de-France Mobilités) aux codes UIC à 8 chiffres qu'utilisent Voie libre et le direct.
Les TER du fichier sont laissés de côté : ils sont déjà publiés par voie-libre-donnees.

Publié pour la veille (trains après minuit), aujourd'hui et les 7 jours suivants :
  g/<code UIC>.json : passages prévus dans la gare
     {"v":2, "maj":date, "p":{date:[[arrivée, départ, numéro, origine, terminus, type, mission], …]}, "g":{code: nom}}
     arrivée vide à l'origine, départ vide au terminus ; heures au-delà de 24:00 après minuit ; type « RER B »,
     « Ligne L » (lignes Transilien), « Car RER D »… ; mission : code à 4 lettres des affichages en gare (vide pour
     les RER A et B, dont le numéro est déjà le code de mission, comme KANE18, et pour les cars). Une gare à plusieurs codes
     (Gare du Nord, Gare de Lyon, La Défense…) a le même fichier sous chacun de ses codes.
  t/<date>/<numéro sans ses 2 derniers chiffres>.json : arrêts des trains de ce groupe
     {"v":2, "n":{numéro:[[[code, arrivée, départ], …], …]}, "c":[numéros des cars], "p":{numéro: type},
      "m":{numéro: mission}, "g":{code: nom}, "r":[simples arrêts de car], "a":{autre code: code des arrêts}}
     un train à deux numéros (« 128620-128621 ») figure sous ses deux numéros et sous le numéro double (dans le
     fichier de son premier numéro).
  gares.json : nom de chaque code ; trafic.json : nombre moyen de trains par jour à chaque code, et « a » :
     {autre code d'une gare: son code principal} (une gare à plusieurs codes, pour ne compter ses trains qu'une fois) ;
  etat.json : état de la publication (avec les arrêts restés sans code UIC, s'il y en a).

Quand publier (passages du soir et de la nuit, puis rattrapages) : le fichier Transilien de la SNCF ne change qu'une
fois par semaine. Le jour J est donc publié dès le premier passage après minuit ; si le fichier change ensuite dans la
journée, le passage suivant republie. Garde-fou : un fichier dont un jour de la période (aujourd'hui et les 7 jours
suivants) n'a aucun train ni car n'est jamais publié (fichier qui s'arrête trop tôt ou presque vide) ; la publication
précédente reste en ligne. Une baisse, même très forte (grève longue, intempéries, travaux), est publiée : elle est
seulement signalée dans le journal et sur la page de contrôle (« baisses » dans etat.json).
VLI_FORCER=true (lancement à la main) : publie sans contrôle. État de la publication en ligne :
<dossier d'état>/precedent.json (copié par la tâche de nuit).

Options : --sans-publier (prépare et contrôle seulement) ; essai sans réseau : VLI_GTFS_FICHIER, VLI_TRANS_FICHIER.
"""
import csv, gzip, hashlib, io, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
DEPOT = "noktambule65/voie-libre-idf"
URL_GTFS = "https://eu.ftp.opendatasoft.com/sncf/gtfs/transilien-gtfs.zip"
# table de transcodification (V8) jointe au jeu « Horaires des lignes Transilien » sur data.gouv.fr
URL_TRANS = "https://www.data.gouv.fr/api/1/datasets/r/0d4161e0-2e27-43b3-b52b-a084b3a41caf"
JOURS = 8                       # aujourd'hui + 7 jours (plus la veille)
ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
ETAT = os.environ.get("VLI_ETAT") or "/tmp/voie-libre-idf"
BAISSE_SIGNALEE = 0.10   # jour qui perd plus de 10 % de ses trains : publié quand même, mais signalé


def maintenant():
    return datetime.now(PARIS)


def journal(msg):
    print(f"{maintenant():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def telecharger(url, essais=3):
    """Télécharge une adresse (3 essais) ; renvoie les octets décompressés."""
    derniere = None
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip",
                                                       "User-Agent": "voie-libre-idf (+https://github.com/" + DEPOT + ")"})
            with urllib.request.urlopen(req, timeout=90) as r:
                brut = r.read()
                return gzip.decompress(brut) if r.headers.get("Content-Encoding", "") == "gzip" else brut
        except Exception as e:
            derniere = e; time.sleep(5 * (i + 1))
    raise RuntimeError(f"téléchargement impossible ({url.rsplit('/', 1)[-1]}) : {derniere}")


def lire_fichier(var, url):
    f = os.environ.get(var)
    return open(f, "rb").read() if f else telecharger(url)


def precedente():
    """État de la publication en ligne (etat.json copié par la tâche de nuit) ; {} s'il n'y en a pas."""
    try:
        with open(os.path.join(ETAT, "precedent.json"), encoding="utf-8") as f:
            p = json.load(f)
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def decider(prec, auj, empreinte, forcer=False):
    """(« publier » ou « rien », raison). Le fichier Transilien change une fois par semaine : publication du jour dès
    le premier passage, puis republication seulement si le fichier a changé depuis."""
    if forcer: return "publier", "publication demandée à la main (sans contrôle)"
    if not str(prec.get("publie", "")).startswith(auj): return "publier", f"publication du {auj}"
    if prec.get("empreinte") and prec["empreinte"] != empreinte:
        return "publier", f"le fichier Transilien a changé depuis la publication du jour : republication du {auj}"
    return "rien", f"publication du {auj} déjà faite"


def controler(comptes, auj):
    """Garde-fou : raison de refuser le fichier, ou None. Seul cas refusé : un jour de la période (aujourd'hui et les
    7 jours suivants) sans aucun train ni car, signe d'un fichier qui s'arrête trop tôt ou presque vide. Une baisse,
    même très forte (grève longue, intempéries, travaux), n'est jamais refusée (voir baisses)."""
    j0 = datetime.strptime(auj, "%Y-%m-%d").date()
    for i in range(JOURS):
        d = (j0 + timedelta(days=i)).isoformat()
        if not comptes.get(d):
            return f"aucun train ni car le {d} : fichier Transilien incomplet"
    return None


def baisses(prec, comptes, auj):
    """Jours, à partir d'aujourd'hui, qui ont perdu plus de 10 % de leurs trains depuis la publication précédente :
    {date: [avant, après]}. Publiés quand même, seulement signalés."""
    avant = ((prec.get("fichier") or {}).get("trains_par_jour") or {}) if isinstance(prec.get("fichier"), dict) else {}
    return {d: [avant[d], n] for d, n in sorted(comptes.items())
            if d >= auj and isinstance(avant.get(d), int) and avant[d] > 0 and n < (1 - BAISSE_SIGNALEE) * avant[d]}


def texte_baisses(b):
    """« 28/12 : 4039 → 2100 trains (-48 %) » pour chaque jour en baisse."""
    return ", ".join(f"{d[8:]}/{d[5:7]} : {a} → {n} trains ({round(100 * (n - a) / a)} %)" for d, (a, n) in b.items())


def sortie(cle, valeur):
    """Résultat pour les étapes suivantes de la tâche GitHub (rien en dehors de GitHub)."""
    f = os.environ.get("GITHUB_OUTPUT")
    if f:
        with open(f, "a", encoding="utf-8") as fh: fh.write(f"{cle}={valeur}\n")


def noter(texte):
    """Décision de ce passage, en une ligne : la tâche GitHub l'affiche dans le nom de sa dernière étape, que la page de
    contrôle lit sur l'API publique de GitHub (le dernier essai du passage l'emporte)."""
    sortie("note", " ".join(str(texte).split())[:200])


def numero(n):
    """Numéro sans zéros de tête (« 008580 » → « 8580 ») ; les codes de mission (KANE18) restent tels quels."""
    n = (n or "").strip()
    return str(int(n)) if n.isdigit() else n


def cle_fichier(num):
    """Fichier d'un train : numéro sans ses deux derniers caractères (152418 → 1524, KANE18 → KANE) ; un numéro double
    va avec son premier numéro (128620-128621 → 1286)."""
    num = num.split("-")[0]
    return num[:-2] if len(num) > 2 else "0"


def jeton():
    """Clé d'accès GitHub pour publier (GITHUB_TOKEN sur GitHub). Jamais écrite ni affichée."""
    return (os.environ.get("VLI_JETON") or os.environ.get("GITHUB_TOKEN") or "").strip()


def masquer(texte):
    j = jeton()
    return texte.replace(j, "***") if j else texte


# ---------------------------------------------------------------------------------------------------------------
# table de transcodification : zone d'arrêt (ZDLr) ou quai (ZDEr) → codes UIC (lignes de la SNCF seulement : celles
# des autres transporteurs y portent parfois le code d'une autre gare)
def lire_transcodification():
    b = lire_fichier("VLI_TRANS_FICHIER", URL_TRANS)
    try: txt = b.decode("utf-8-sig")
    except UnicodeDecodeError: txt = b.decode("cp1252")
    zone = defaultdict(Counter)
    lignes = 0
    for r in csv.DictReader(io.StringIO(txt), delimiter=";"):
        lignes += 1
        if (r.get("Transporteur Nom") or "").strip() != "SNCF": continue
        u = (r.get("UIC8") or "").strip()
        if not re.fullmatch(r"87\d{6}", u): continue
        for col, pre in (("__ZDLr_ID", "z:"), ("__ZDEr_ID", "q:")):
            v = (r.get(col) or "").strip()
            if v.isdigit(): zone[pre + v][u] += 1
    if not os.environ.get("VLI_TRANS_FICHIER") and (lignes < 1000 or len(zone) < 1000):
        raise RuntimeError(f"table de transcodification incomplète ({lignes} lignes, {len(zone)} codes)")
    return zone


# ---------------------------------------------------------------------------------------------------------------
def horaires(dates, z):
    """Trains RER et Transilien (et cars de remplacement) de chaque date, avec les codes UIC de leurs arrêts."""
    lire = lambda n: (csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig")) if n in z.namelist() else iter(()))
    zone = lire_transcodification()
    agences = {r.get("agency_id", ""): (r.get("agency_name") or "").strip() for r in lire("agency.txt")}
    lignes = {}
    for r in lire("routes.txt"):
        ag, court, ty = agences.get(r.get("agency_id", ""), ""), (r.get("route_short_name") or "").strip(), (r.get("route_type") or "").strip()
        if ag == "TER" or court == "TER": continue                       # déjà dans voie-libre-donnees
        lib = (f"RER {court}" if ag == "RER" else f"Ligne {court}") if court else "Transilien"
        lignes[r["route_id"]] = ("Car " + lib if ty == "3" else lib, ty == "3")
    quais = defaultdict(list)                                           # arrêt → quais (codes complémentaires)
    for r in lire("object_codes_extension.txt"):
        if r.get("object_system") == "netex_zder_quay": quais[r.get("object_id", "")].append((r.get("object_code") or "").strip())
    arrets = {r["stop_id"]: r for r in lire("stops.txt")}
    cles = {d.strftime("%Y%m%d"): d.isoformat() for d in dates}
    services, jsem = defaultdict(set), ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    periode = []
    for r in lire("calendar.txt"):
        periode += [r["start_date"], r["end_date"]]
        for d in dates:
            k = d.strftime("%Y%m%d")
            if r["start_date"] <= k <= r["end_date"] and r.get(jsem[d.weekday()]) == "1": services[r["service_id"]].add(d.isoformat())
    for r in lire("calendar_dates.txt"):
        k = r["date"].strip(); periode.append(k)
        if k in cles:
            if r["exception_type"].strip() == "1": services[r["service_id"]].add(cles[k])
            else: services[r["service_id"]].discard(cles[k])
    trajets, par_jour = {}, Counter()
    for r in lire("trips.txt"):
        ds = services.get(r["service_id"])
        if ds and r["route_id"] in lignes:
            trajets[r["trip_id"]] = ((r.get("trip_short_name") or "").strip(), (r.get("trip_headsign") or "").strip(), r["route_id"], ds)
    pas = defaultdict(list)
    for r in lire("stop_times.txt"):
        if r["trip_id"] in trajets:
            pas[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"], r["arrival_time"][:5], r["departure_time"][:5]))

    sans_code = Counter()
    def poids(sid):
        """Codes UIC d'un arrêt avec leur nombre de lignes dans la table ; à défaut « I » + identifiant Île-de-France Mobilités."""
        m1, m2 = re.fullmatch(r"IDFM:monomodalStopPlace:(\d+)", sid), re.fullmatch(r"IDFM:(\d+)", sid)
        cl = (["z:" + m1.group(1)] if m1 else []) + (["q:" + m2.group(1), "z:" + m2.group(1)] if m2 else []) + ["q:" + q for q in quais.get(sid, [])]
        c = next((zone[k] for k in cl if zone.get(k)), None)
        if c: return Counter(c)
        sans_code[arrets.get(sid, {}).get("stop_name", sid)] += 1
        return Counter({"I" + (re.findall(r"\d+", sid) or ["0"])[-1]: 1})
    # une gare à plusieurs codes (Gare du Nord et Paris Gare du Nord, Gare de Lyon et son hall 2, La Défense…) : tous les
    # codes des arrêts des trains d'une même gare du fichier (« parent_station ») vont ensemble ; le plus courant sert dans
    # les arrêts des trains, les autres en sont les alias (« a » des fichiers de trains). Les arrêts de car restent à part.
    gare_de, codes_gare, poids_de = {}, defaultdict(Counter), {}
    for tid, (num, hs, rid, ds) in trajets.items():
        for _, sid, _, _ in pas.get(tid, []):
            if sid in poids_de: continue
            poids_de[sid] = poids(sid)
            if not lignes[rid][1]:
                gare_de[sid] = arrets.get(sid, {}).get("parent_station") or sid
                codes_gare[gare_de[sid]].update(poids_de[sid])
    codes_de = {}
    def codes(sid):
        """Codes UIC d'un arrêt (ceux de toute sa gare), le principal d'abord."""
        if sid not in codes_de:
            c = codes_gare[gare_de[sid]] if sid in gare_de else poids_de.get(sid) or poids(sid)
            codes_de[sid] = [u for u, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))]
        return codes_de[sid]

    par_date = defaultdict(lambda: defaultdict(list))   # date → numéro → [[ [code, arrivée, départ], … ]]
    infos = {}                                           # numéro → (type, car ?, mission)
    passages = defaultdict(lambda: defaultdict(list))   # code → date → passages
    noms, noms_car, ferre, routier, autres = {}, {}, set(), set(), {}
    for tid, (num, hs, rid, ds) in trajets.items():
        A = sorted(pas.get(tid, []))
        if len(A) < 2 or not num: continue
        lib, car = lignes[rid]
        n = numero(num)
        mission = hs if re.fullmatch(r"[A-Z]{4}", hs or "") and not n.startswith(hs) else ""
        arr = []
        for _, sid, a, d in A:
            cs = codes(sid); arr.append((cs, a, d))
            nm = (arrets.get(arrets.get(sid, {}).get("parent_station", ""), {}).get("stop_name") or arrets.get(sid, {}).get("stop_name") or "").strip()
            for u in cs:
                (noms_car if car else noms).setdefault(u, nm)
                (routier if car else ferre).add(u)
                if u != cs[0]: autres[u] = cs[0]
        L = [[cs[0], a, d] for cs, a, d in arr]
        for j in ds: par_jour[j] += 1
        o, t = arr[0][0][0], arr[-1][0][0]
        for j in ds:
            for i, (cs, a, d) in enumerate(arr):
                x = ["" if i == 0 else a, "" if i == len(arr) - 1 else d, n, o, t, lib, mission]
                for u in cs: passages[u][j].append(x)
            for k in {n, *[numero(p) for p in re.split(r"[-/]", n) if p]}:
                par_date[j][k].append(L); infos[k] = (lib, car, mission)
    for u, nm in noms_car.items(): noms.setdefault(u, nm)
    infos_fichier = {"periode": [min(periode), max(periode)] if periode else [], "trains_par_jour": dict(sorted(par_jour.items()))}
    return par_date, infos, passages, noms, routier - ferre, autres, sans_code, infos_fichier


def ecrire(chemin, obj):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def preparer(auj, site, z, empreinte):
    """Prépare la publication dans le dossier site ; renvoie trains du jour, codes de gares, arrêts sans code UIC et
    trains par date (pour le garde-fou)."""
    dates = [datetime.strptime(auj, "%Y-%m-%d").date() + timedelta(days=i) for i in range(-1, JOURS)]
    par_date, infos, passages, noms, car_seul, autres, sans_code, fichier = horaires(dates, z)
    nom = lambda u: noms.get(u, u)
    shutil.rmtree(site, ignore_errors=True); os.makedirs(site)
    shutil.copy(os.path.join(RACINE, "site", "index.html"), site)
    open(os.path.join(site, ".nojekyll"), "w").close()
    for d, trains in par_date.items():
        groupes = defaultdict(dict)
        for num, L in trains.items():
            L.sort(key=lambda arr: arr[0][2]); groupes[cle_fichier(num)][num] = L
        for k, g in groupes.items():
            us = sorted({a[0] for L in g.values() for arr in L for a in arr})
            ecrire(os.path.join(site, "t", d, k + ".json"),
                   {"v": 2, "n": g, "c": sorted(n for n in g if infos[n][1]), "p": {n: infos[n][0] for n in g},
                    "m": {n: infos[n][2] for n in g if infos[n][2]}, "g": {u: nom(u) for u in us},
                    "r": [u for u in us if u in car_seul], "a": {a: b for a, b in autres.items() if b in us}})
    for u, P in passages.items():
        p = {d: sorted(L, key=lambda x: (x[1] or x[0], x[2])) for d, L in sorted(P.items())}
        bouts = sorted({x[k] for L in p.values() for x in L for k in (3, 4)})
        ecrire(os.path.join(site, "g", u + ".json"), {"v": 2, "maj": auj, "p": p, "g": {x: nom(x) for x in bouts}})
    ecrire(os.path.join(site, "gares.json"), {u: nom(u) for u in sorted(passages)})
    jours_t = sorted(dates)[1:]
    ecrire(os.path.join(site, "trafic.json"), {"v": 1, "maj": auj, "t": {
        u: round(sum(len(passages[u].get(d.isoformat(), [])) for d in jours_t) / len(jours_t)) for u in sorted(passages)},
        "a": {a: b for a, b in sorted(autres.items()) if a in passages and b in passages}})
    ntrains = fichier["trains_par_jour"].get(auj, 0)
    ecrire(os.path.join(site, "etat.json"), {"publie": maintenant().strftime("%Y-%m-%d %H:%M"), "trains": ntrains,
                                             "gares": len(passages), "dates": [d.isoformat() for d in dates],
                                             "fichier": fichier, "sans_code": sorted(sans_code), "empreinte": empreinte})
    comptes = {d.isoformat(): fichier["trains_par_jour"].get(d.isoformat(), 0) for d in dates}
    return ntrains, len(passages), sans_code, comptes


def publier(site):
    j = jeton()
    if not j: raise RuntimeError("pas de clé d'accès GitHub : rien n'est publié")
    url = f"https://x-access-token:{j}@github.com/{DEPOT}.git"
    g = lambda *a: subprocess.run(["git", "-C", site, *a], check=True, capture_output=True, text=True)
    qui = ["-c", "user.name=voie-libre-idf", "-c", "user.email=voie-libre-idf@users.noreply.github.com"]
    try:
        g("init", "-q"); g("checkout", "-q", "-b", "pages"); g(*qui, "add", "-A")
        g(*qui, "commit", "-q", "-m", f"Données du {maintenant():%d/%m/%Y %H:%M}")
        g("push", "-q", "--force", url, "pages")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(masquer(f"publication impossible : {e.stderr or e}")) from None


def main():
    auj = maintenant().date().isoformat()
    essai_seul = "--sans-publier" in sys.argv
    forcer = os.environ.get("VLI_FORCER", "").strip().lower() == "true"
    prec = precedente()
    site = os.path.join(ETAT, "site")
    try:
        brut = lire_fichier("VLI_GTFS_FICHIER", URL_GTFS)
        z = zipfile.ZipFile(io.BytesIO(brut))
    except Exception as e:
        journal(f"fichier Transilien illisible : {e}"); noter(f"échec : fichier Transilien illisible ({e})"); return 1
    empreinte = hashlib.sha256(brut).hexdigest()[:16]
    journal(f"fichier Transilien de {len(brut) // 1024} Ko, empreinte {empreinte}"
            + (f" (publication en ligne : {prec.get('publie')}, empreinte {prec.get('empreinte') or 'non notée'})" if prec else ""))
    choix, raison = decider(prec, auj, empreinte, forcer)
    journal(raison)
    if choix != "publier" and not essai_seul:
        noter("rien à faire : " + raison)
        sortie("etat", choix); return 0
    try:
        nt, ng, sc, comptes = preparer(auj, site, z, empreinte)
    except Exception as e:
        journal(f"préparation impossible : {e}"); noter(f"échec : préparation impossible ({e})"); return 1
    journal(f"{nt} trains, {ng} codes de gares" + (f" ; arrêts sans code UIC : {', '.join(sorted(sc))}" if sc else ""))
    defaut = None if forcer else controler(comptes, auj)
    if defaut:
        journal(f"fichier Transilien refusé, rien n'est publié (la publication précédente reste en ligne) : {defaut}")
        noter(f"refusé par les garde-fous : {defaut} (la publication précédente reste en ligne)")
        return 2
    signal = baisses(prec, comptes, auj)
    if signal:
        journal("forte baisse du nombre de trains, publiée telle quelle (grève, intempéries, travaux ?) : "
                + texte_baisses(signal))
        p = os.path.join(site, "etat.json")
        with open(p, encoding="utf-8") as f: e = json.load(f)
        e["baisses"] = signal
        ecrire(p, e)
    if essai_seul:
        journal("trains par jour : " + ", ".join(f"{d[5:]} {n}" for d, n in comptes.items()))
        journal(f"essai sans publier, contrôles passés (décision normale : {choix})")
        noter(f"essai sans publier, contrôles passés (décision normale : {choix}) · {comptes.get(auj, 0)} trains RER et Transilien aujourd’hui")
        sortie("etat", "essai"); return 0
    try:
        publier(site); journal("publié")
    except Exception as e:
        journal(str(e)); noter(f"échec de la publication ({e})"); return 1
    noter(("republié (fichier Transilien changé dans la journée)" if "a changé" in raison else "publié")
          + (" à la main" if forcer else "") + f" · {comptes.get(auj, 0)} trains RER et Transilien aujourd’hui"
          + (" · forte baisse signalée" if signal else ""))
    sortie("etat", "publie")
    return 0


if __name__ == "__main__":
    sys.exit(main())
