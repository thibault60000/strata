"""
Support d'écran Thermalright Trofeo Vision 11.3 pour base Moza R9 (à la place de l'écran Moza).

Principe : un seul profil extrudé, fermé en triangle (pied, dossier, jambe arrière), vissé dans les deux trous M3
prévus par Moza pour son écran (entraxe 90 mm). Le haut du dossier forme un rail en C : l'écran y entre par le côté,
les lèvres ne couvrent que le cadre noir. Deux butées en L coulissent dans des glissières au dos et se
verrouillent par une languette à cran, sans vis ; elles le bloquent à gauche et à droite, et leur encoche laisse passer la prise USB-C, qui est au milieu d'un petit côté.
Imprimé couché sur le flanc : les efforts restent dans le plan des couches, aucun support.

Repères. Monde : y = 0 à l'avant du corps de la base, y vers l'arrière ; z = 0 sur le dessus de la base.
Écran (v, w) : v = vers l'arrière (dos de l'écran en v = 0), w = vers le haut (bas de l'écran en w = 0).
"""
import math

from build123d import *  # noqa: F401,F403
from strata import param
from composants import *  # noqa: F401,F403

TITRE = "Support Trofeo 11.3 pour Moza R9"
DESCRIPTION = "Rail en C sur triangle fermé, vissé dans les 2 trous M3 d'origine de la base."

PARAMS = {
    # plan coté Thermalright : 271,84 × 70,38 × 14 mm, zone visible 252,46 × 57,55 mm
    "ecran_l": param(271.84, 240, 300, 0.01, label="Écran : largeur", groupe="Objet"),
    "ecran_h": param(70.38, 55, 90, 0.01, label="Écran : hauteur", groupe="Objet"),
    "ecran_e": param(14, 8, 22, 0.1, label="Écran : épaisseur", groupe="Objet"),
    # plan Moza « R9 Base screen mounting hole size » : 2 × M3, entraxe 90 mm ; recul mesuré sur ce plan
    "entraxe": param(90, 60, 120, 0.1, label="R9 : entraxe des trous M3", groupe="Objet"),
    "recul_trous": param(16, 8, 30, 0.5, label="R9 : trous → avant du corps", groupe="Objet"),
    # Support
    "largeur": param(124, 124, 220, 1, label="Largeur du support", groupe="Support"),
    "inclinaison": param(10, 0, 25, 1, unite="°", label="Inclinaison vers l'arrière", groupe="Support"),
    "garde": param(6, 0, 60, 1, label="Hauteur sous le rail", groupe="Support"),
    "paroi": param(4, 3.2, 6, 0.4, label="Épaisseur des parois", groupe="Support"),
    "pied_e": param(6.4, 5, 10, 0.1, label="Épaisseur du pied", groupe="Support"),
    "pied_arriere": param(48, 34, 90, 1, label="Pied : longueur sur la base", groupe="Support"),
    "levre": param(4, 2, 6, 0.5, label="Hauteur des lèvres", groupe="Support"),
    "jeu": param(0.6, 0.3, 1.5, 0.1, label="Jeu autour de l'écran", groupe="Support"),
    # Options
    "ajours": param(True, label="Ouvertures (aération, poids)", groupe="Options"),
    "butees": param(True, label="Butées latérales", groupe="Options"),
    "encoche": param(16, 12, 24, 0.5, label="Encoche du câble USB-C", groupe="Options"),
}

# Réglages d'impression recommandés pour ce support (surcharge locale appliquée par engine/slicer.py).
IMPRESSION = {
    "parois_min": 4,
    "traitement": {
        "brim_type": "outer_only",
        "brim_width": "6",
    },
    "note": "Imprimer couché sur le flanc, sans supports : 4 parois minimum + bordure 6 mm pour la stabilité en hauteur.",
}

COUCHE = (0, 90, 0)          # support imprimé sur le flanc
ACCES = 7.0                  # passage du tournevis à travers la jambe arrière
# Butées clipsées : jeux de la glissière, languette souple (≈ 1 % de déformation au clipsage, admis par le PLA)
JEU_GLISSE = 0.25            # en hauteur, de chaque côté
JEU_PLAT = 0.15              # en épaisseur, devant et derrière
RETOUR, LEVRE_G = 3.0, 2.4   # glissière : débord sur la butée, épaisseur de la lèvre
LANGUETTE = (26.0, 14.0, 2.4)   # longueur, largeur, épaisseur
CRAN = 1.6                   # saillie du cran


def _essai(f, defaut):
    try:
        return f()
    except Exception:
        return defaut


def _bande(points, ep, rayon=None):
    """Tôle d'épaisseur ep autour d'une ligne moyenne (profil 2D)."""
    ligne = FilletPolyline(*points, radius=rayon) if rayon and len(points) > 2 else Polyline(*points)
    return Face(ligne.offset_2d(ep / 2, kind=Kind.ARC, side=Side.BOTH, closed=True))


def _ajour(longueur, haut):
    """Ouverture à pointes à 45° selon X : s'imprime sans support, support couché sur le flanc."""
    a, b = longueur / 2, haut / 2
    d = min(b, a - 4)                              # longueur des pointes (ouverture haute : pointes plus raides, imprimables)
    return Polygon((-a, 0), (-a + d, b), (a - d, b), (a, 0), (a - d, -b), (-a + d, -b), align=None)


# ----------------------------------------------------------------------------- objets de référence
def moza_r9(p):
    """Base R9 (156,8 × 124 mm, manuel Moza) ; silhouette et profondeurs relevées sur les vues Moza."""
    demi = [(0, -8), (29, -8), (36, 0), (67, 0), (78.4, -13), (78.4, -36), (71, -42), (71, -82), (78.4, -88),
            (78.4, -111), (67, -124), (36, -124), (29, -118), (0, -118)]
    contour = demi + [(-x, z) for x, z in reversed(demi[1:-1])]
    corps = extrude(Plane.XZ * Polygon(*contour, align=None), amount=131, dir=(0, 1, 0))
    for i in range(-5, 6):                                              # ailettes du dessus
        corps += Pos(i * 5, 8, -8) * Box(2, 115, 4, align=(Align.CENTER, Align.MIN, Align.MIN))
    for s in (-1, 1):
        corps -= Pos(s * p.entraxe / 2, p.recul_trous, 0) * Cylinder(1.5, 8, align=(Align.CENTER, Align.CENTER, Align.MAX))
        for z in (-16, -108):                                           # vis des coins, en façade
            corps -= Pos(s * 63, 0, z) * Rot(90, 0, 0) * Cylinder(3, 6)

    def tour(r, y0, y1):
        return Pos(0, y0, -62) * Rot(90, 0, 0) * Cylinder(r, y0 - y1, align=(Align.CENTER, Align.CENTER, Align.MIN))
    axe = tour(54, 0, -4) + tour(28, -4, -52) + tour(35, -52, -80) + tour(20, -80, -108)
    return corps, axe


def trofeo(p):
    """Trofeo Vision 11.3 en repère écran, prise USB-C au milieu du petit côté droit."""
    L, H, E = p.ecran_l, p.ecran_h, p.ecran_e
    coque = Pos(0, -E / 2, H / 2) * Box(L, E, H)
    coque = fillet(coque.edges().filter_by(Axis.Y), 8.5)
    coque = _essai(lambda: fillet(coque.edges().group_by(Axis.Y)[0], 0.8), coque)
    coque -= Pos(L / 2, -3.2, H / 2) * Box(12, 3.6, 9.4)
    dalle = Pos(0, -E - 0.05, H / 2) * Box(252.46, 0.1, 57.55)
    dalle = _essai(lambda: fillet(dalle.edges().filter_by(Axis.Y), 5), dalle)
    prise = Pos(L / 2 + 1, -3.4, H / 2) * Box(24, 6.5, 12, align=(Align.MIN, Align.CENTER, Align.CENTER))
    prise += Pos(L / 2 - 4, -3.2, H / 2) * Box(6, 2.6, 8.4, align=(Align.MIN, Align.CENTER, Align.CENTER))
    return coque, dalle, prise


# ----------------------------------------------------------------------------- le support
def build(p, m):
    ang = math.radians(p.inclinaison)
    c, s = math.cos(ang), math.sin(ang)
    e, j = p.paroi, p.jeu
    H, E = p.ecran_h + j, p.ecran_e + j            # intérieur du rail
    demi_l = p.largeur / 2
    z0 = p.pied_e + p.garde + e                    # bas de l'écran
    # le dos du rail reste devant l'axe des vis : le tournevis descend droit
    y0 = min(p.recul_trous - ACCES / 2 - e * c - (H + e) * s, 6)

    def monde(v, w):
        return (y0 + v * c + w * s, z0 + w * c - v * s)

    def place(forme):
        """Repère écran -> monde."""
        return Pos(0, y0, z0) * Rot(-p.inclinaison, 0, 0) * forme

    # --- objets
    corps_r9, axe_r9 = moza_r9(p)
    m.reference("Corps R9", corps_r9, couleur="#3a3f47", opacite=0.55, eclate=(0, 0, -1), groupe="Moza R9")
    m.reference("Axe et attache rapide", axe_r9, couleur="#5a616b", opacite=0.55, groupe="Moza R9")
    m.step("Base Moza R9")

    # --- profil : rail en C + dossier jusqu'au pied + pied + jambe arrière
    h = e / 2
    rail = _bande([monde(-E - h, p.levre - h), monde(-E - h, -h), monde(h, -h), monde(h, H + h),
                   monde(-E - h, H + h), monde(-E - h, H - p.levre + h)], e, rayon=h + 0.4)
    bas_w = -(z0 - p.pied_e / 2) / c
    dossier = _bande([monde(h, H / 2), monde(h, bas_w)], e)
    y_av = monde(0, bas_w)[0] - 3
    haut = monde(h, H - 3)
    hb = p.encoche + 18                            # hauteur des butées
    # la jambe doit passer derrière les butées : on recule le pied si nécessaire
    y_ar = p.pied_arriere
    coin = monde(2 * e + 2 * JEU_PLAT, H / 2 + hb / 2 + JEU_GLISSE)

    def ecart(y):
        dy, dz = y - h - 1 - haut[0], p.pied_e / 2 - haut[1]
        return ((coin[1] - haut[1]) * dy - (coin[0] - haut[0]) * dz) / math.hypot(dy, dz)
    signe = 1 if ecart(400) > 0 else -1
    while p.butees and signe * ecart(y_ar) < h + 0.6 and y_ar < 125:
        y_ar += 1
    pied = Pos((y_av + y_ar) / 2, p.pied_e / 2) * Rectangle(y_ar - y_av, p.pied_e)
    bas = (y_ar - h - 1, p.pied_e / 2)
    profil = Pos(0, 0) * rail + dossier + pied + _bande([haut, bas], e)
    if p.butees:                                   # deux glissières en L au dos du dossier
        v1 = 2 * e + 2 * JEU_PLAT                  # fond de la glissière (face intérieure de la lèvre)
        for k in (-1, 1):
            w0, w1, w2 = (H / 2 + k * d for d in (hb / 2 - RETOUR, hb / 2 + JEU_GLISSE, hb / 2 + JEU_GLISSE + LEVRE_G))
            pts = [monde(*q) for q in ((e - 0.5, w1), (e - 0.5, w2), (v1 + LEVRE_G, w2), (v1 + LEVRE_G, w0), (v1, w0), (v1, w1))]
            profil += Polygon(*pts, align=None)
    profil &= Pos(0, 200) * Rectangle(800, 400)

    support = extrude(Plane.YZ * profil, amount=demi_l, both=True)
    m.part("Support", support, couleur="#ff8a3d", eclate=(0, 0, 0.25), orientation_impression=COUCHE)
    m.step("Profil fermé en triangle")

    # --- congés aux angles intérieurs du triangle (là où ça casserait)
    y_dos = monde(e, bas_w)[0]

    def conges(rayon):
        aretes = [a for a in support.edges().filter_by(Axis.X)
                  if abs(a.center().Z - p.pied_e) < 0.05 and y_dos - 3 < a.center().Y < y_ar - 0.5]
        return fillet(aretes, rayon)
    for rayon in (4, 3, 2):
        essai = _essai(lambda: conges(rayon), None)
        if essai is not None and essai.is_valid:
            support = essai
            break
    m.part("Support", support)
    m.step("Congés de renfort")

    # --- vis de la base : tête noyée dans le pied, passage du tournevis dans la jambe
    for sx in (-1, 1):
        x = sx * p.entraxe / 2
        support -= Pos(x, p.recul_trous, p.pied_e) * trou_vis("M3", p.pied_e + 1, tete="cylindrique")
        support -= Pos(x, p.recul_trous, p.pied_e + 4.5) * Cylinder(ACCES / 2, 200, align=(Align.CENTER, Align.CENTER, Align.MIN))
    m.part("Support", support)
    m.step("Vis de fixation M3")

    # --- ouvertures : aération des ailettes, poids
    if p.ajours:
        lx = p.entraxe - ACCES - 14
        # pied
        y1, y2 = monde(e, bas_w)[0] + 7, bas[0] - h - 7
        if y2 - y1 > 8:
            support -= Pos(0, (y1 + y2) / 2, p.pied_e / 2) * extrude(_ajour(lx, y2 - y1), p.pied_e / 2 + 1, both=True)
        # dossier, derrière l'écran
        support -= place(Pos(0, h, H / 2) * extrude(Plane.XZ * _ajour(lx + 14, H - 26), h + (e + 3.5 if p.butees else 1), both=True))
        # jambe arrière
        dy, dz = bas[0] - haut[0], bas[1] - haut[1]
        lg = math.hypot(dy, dz)
        plan = Plane(origin=(0, (haut[0] + bas[0]) / 2, (haut[1] + bas[1]) / 2), x_dir=(1, 0, 0), z_dir=(0, -dz / lg, dy / lg))
        support -= extrude(plan * _ajour(lx, lg - 34), e, both=True)
        m.part("Support", support)
        m.step("Ouvertures d'aération")

    # --- butées latérales
    if p.butees:
        lg_l, la_l, ep_l = LANGUETTE
        x_int, x_lib = demi_l - 32, demi_l - 24    # bout intérieur de la butée, bout libre de la languette
        x_cran = x_lib + 1.5
        v_av, v_ar = e + JEU_PLAT, 2 * e + JEU_PLAT                     # faces avant et arrière de la butée
        l_in, l_out = CRAN * 1.732, CRAN / 1.732                        # rampes : 30° à l'entrée, 60° à la sortie
        l_cran = l_in + 1.2 + l_out
        for sx in (-1, 1):                                              # logement du cran dans le dossier
            support -= place(Pos(sx * (x_cran + l_cran / 2), e, H / 2)
                             * Box(l_cran + 0.4, 2 * (CRAN + 0.2), la_l - 3, align=(Align.CENTER, Align.CENTER, Align.CENTER)))
        m.part("Support", support)

        x_bout = p.ecran_l / 2 + j / 2
        x_ext = x_bout + e
        plaque = Pos(x_int, v_av, H / 2) * Box(x_ext - x_int, e, hb, align=(Align.MIN, Align.MIN, Align.CENTER))
        paroi = Pos(x_bout, v_ar, H / 2) * Box(e, v_ar + p.ecran_e - 1, hb, align=(Align.MIN, Align.MAX, Align.CENTER))
        butee = plaque + paroi
        butee = _essai(lambda: fillet([a for a in butee.edges().filter_by(Axis.Z)
                                       if abs(a.center().X - x_bout) < 0.01 and abs(a.center().Y - v_av) < 0.01], 3), butee)
        # encoche du câble, ouverte vers l'avant
        butee -= Pos(x_bout - 0.01, v_av, H / 2) * Box(e + 1, 60, p.encoche, align=(Align.MIN, Align.MAX, Align.CENTER))
        # languette souple : amincie côté dossier, détourée sur trois côtés
        butee -= Pos(x_lib - 1.2, v_ar - ep_l, H / 2) * Box(lg_l + 1.2, e, la_l + 2.4, align=(Align.MIN, Align.MAX, Align.CENTER))
        fente = Pos(x_lib - 1.2, v_av, H / 2) * Box(lg_l + 1.2, 2 * e, la_l + 2.4, align=(Align.MIN, Align.MIN, Align.CENTER))
        fente -= Pos(x_lib, v_av, H / 2) * Box(lg_l + 1, 2 * e, la_l, align=(Align.MIN, Align.MIN, Align.CENTER))
        butee -= fente
        # cran : entre en pente douce, tient en pente raide (se retire en tirant franchement)
        v0, vc = v_ar - ep_l + 0.5, v_av - CRAN
        cran = Polygon((x_cran, v0), (x_cran, v_av), (x_cran + l_in, vc), (x_cran + l_in + 1.2, vc),
                       (x_cran + l_cran, v_av), (x_cran + l_cran, v0), align=None)
        butee += Pos(0, 0, H / 2) * extrude(cran, (la_l - 4) / 2, both=True)
        # entrée facile dans la glissière, et patte d'éléphant côté plateau
        coins = butee.edges().filter_by(Axis.Y).group_by(Axis.X)[0]
        butee = _essai(lambda: chamfer(coins, 2), butee)
        dos = butee.faces().filter_by(Axis.Y).sort_by(Axis.Y)[-1]
        butee = _essai(lambda: chamfer(dos.outer_wire().edges(), 0.4), butee)
        a_plat = (p.inclinaison - 90, 0, 0)
        m.part("Butée droite", place(butee), couleur="#7ee081", eclate=(1, 0, 0), orientation_impression=a_plat)
        m.part("Butée gauche", place(mirror(butee, about=Plane.YZ)), couleur="#7ee081", eclate=(-1, 0, 0),
               orientation_impression=a_plat)
        m.step("Butées latérales")

    # --- chanfrein du flanc posé sur le plateau
    support = _essai(lambda: chamfer(support.faces().sort_by(Axis.X)[0].outer_wire().edges(), 0.4), support)
    m.part("Support", support)
    m.step("Chanfrein côté plateau")

    # --- écran
    coque, dalle, prise = trofeo(p)
    def en_place(f):
        return place(Pos(0, -j / 2, j / 2) * f)
    m.reference("Boîtier", en_place(coque), couleur="#23262c", opacite=0.7, eclate=(0, -1, 0.4), groupe="Trofeo 11.3")
    m.reference("Dalle", en_place(dalle), couleur="#3fa7ff", opacite=0.8, groupe="Trofeo 11.3")
    m.reference("Prise USB-C", en_place(prise), couleur="#9aa4b2", opacite=0.8, groupe="Trofeo 11.3")
    m.step("Écran Trofeo 11.3")

    # --- cotes et notes
    if y_ar > p.pied_arriere:
        m.note(f"Pied allongé à {y_ar:g} mm pour laisser la place des butées.")
    a = p.entraxe / 2
    m.dim((-a, p.recul_trous, p.pied_e), (a, p.recul_trous, p.pied_e), decalage=(0, 60, 0), piece="Support")
    m.dim((-demi_l, y_ar, 0), (demi_l, y_ar, 0), decalage=(0, 14, 0), piece="Support")
    ht = support.bounding_box().max.Z
    m.dim((demi_l, y_ar, 0), (demi_l, y_ar, ht), decalage=(10, 6, 0), piece="Support")
    cadre = (p.ecran_h - 57.55) / 2
    if p.levre + j > cadre:
        m.note(f"Les lèvres ({p.levre:g} mm) débordent sur l'image : le cadre noir ne fait que {cadre:.1f} mm.")
    m.note(f"Visserie : seulement 2 vis M3 × 8 dans la base ({8 - (p.pied_e - 3.2):.1f} mm de prise). "
           "Butées clipsées : pousser jusqu'au clic ; pour les retirer, soulever la languette au dos et tirer.")
    m.note("Trous M3 : entraxe 90 mm d'après le plan Moza ; leur recul (16 mm) et la forme de la base sont relevés "
           "sur image : à vérifier au pied à coulisse.")
    m.note("PLA : ne pas laisser en plein soleil ni en voiture, il ramollit vers 55 °C. Vis serrées sans forcer.")
