"""
Coffret d'exemple : une base, un calage intérieur et un couvercle qui s'emboîte
sur une lèvre, autour d'un objet de référence (Insta360 Ace Pro, cotes approximatives
à remplacer par tes mesures au pied à coulisse).
"""
from build123d import Pos, Cylinder, Rot
from strata import param
from composants import JEU, boite_arrondie, chanfrein_bas

TITRE = "Coffret Insta360 Ace Pro"
DESCRIPTION = "Base + calage + couvercle à lèvre. Cotes de l'objet approximatives."

PARAMS = {
    # objet à ranger
    "objet_l": param(71.9, 30, 200, 0.1, label="Objet : longueur", groupe="Objet"),
    "objet_w": param(52.2, 20, 200, 0.1, label="Objet : largeur", groupe="Objet"),
    "objet_h": param(38.5, 10, 150, 0.1, label="Objet : hauteur", groupe="Objet"),
    "objet_r": param(6.0, 0, 20, 0.5, label="Objet : rayon des coins", groupe="Objet"),
    # coffret
    "jeu_objet": param(0.6, 0.1, 3, 0.05, label="Jeu autour de l'objet", groupe="Coffret"),
    "jeu": param(JEU, 0.05, 1, 0.05, label="Jeu d'emboîtement", groupe="Coffret"),
    "paroi": param(3.2, 1.6, 8, 0.4, label="Épaisseur des parois", groupe="Coffret"),
    "fond": param(2.4, 1.2, 6, 0.2, label="Épaisseur du fond", groupe="Coffret"),
    "rayon": param(6.0, 0, 20, 0.5, label="Rayon des coins", groupe="Coffret"),
    "hauteur_base": param(28.0, 10, 120, 1, label="Hauteur de la base", groupe="Coffret"),
    "levre": param(5.0, 2, 15, 0.5, label="Hauteur de la lèvre", groupe="Coffret"),
    # calage
    "calage": param(True, label="Calage intérieur", groupe="Calage"),
    "calage_paroi": param(2.0, 1.2, 10, 0.2, label="Paroi du calage", groupe="Calage"),
    "calage_fond": param(1.6, 0.8, 6, 0.2, label="Fond du calage", groupe="Calage"),
    "encoche": param(11.0, 0, 25, 0.5, label="Rayon des encoches doigt", groupe="Calage"),
    "chanfrein": param(0.4, 0, 1.5, 0.1, label="Chanfrein 1re couche", groupe="Finition"),
}


def build(p, m):
    # ---- dimensions dérivées
    cav_l, cav_w = p.objet_l + 2 * p.jeu_objet, p.objet_w + 2 * p.jeu_objet
    if p.calage:
        cal_l, cal_w = cav_l + 2 * p.calage_paroi, cav_w + 2 * p.calage_paroi
        in_l, in_w = cal_l + 2 * p.jeu, cal_w + 2 * p.jeu
        z_objet = p.fond + p.calage_fond
    else:
        in_l, in_w = cav_l, cav_w
        z_objet = p.fond
    out_l, out_w = in_l + 2 * p.paroi, in_w + 2 * p.paroi
    r_in = max(0.5, p.rayon - p.paroi)
    t_levre = p.paroi / 2                       # épaisseur de la lèvre (moitié intérieure de la paroi)
    z_epaule = p.hauteur_base - p.levre         # où le couvercle se pose

    # ---- base
    base = boite_arrondie(out_l, out_w, p.hauteur_base, p.rayon)
    m.part("Base", base, couleur="#3fa7ff", eclate=(0, 0, -1.0))
    m.dim((-out_l / 2, -out_w / 2, 0), (out_l / 2, -out_w / 2, 0), decalage=(0, -12, 0), piece="Base")
    m.dim((out_l / 2, -out_w / 2, 0), (out_l / 2, out_w / 2, 0), decalage=(12, 0, 0), piece="Base")
    m.step("Bloc de la base")

    base -= Pos(0, 0, p.fond) * boite_arrondie(in_l, in_w, p.hauteur_base, r_in)
    m.part("Base", base)
    m.step("Cavité")

    anneau = (Pos(0, 0, z_epaule) * boite_arrondie(out_l + 2, out_w + 2, p.levre + 1, 0)
              - Pos(0, 0, z_epaule) * boite_arrondie(in_l + 2 * t_levre, in_w + 2 * t_levre, p.levre + 1, r_in + t_levre))
    base -= anneau
    m.part("Base", base)
    m.dim((out_l / 2, -out_w / 2, z_epaule), (out_l / 2, -out_w / 2, p.hauteur_base), label=f"lèvre {p.levre:g}",
          decalage=(8, -8, 0), piece="Base")
    m.step("Lèvre d'emboîtement")

    # ---- calage
    if p.calage:
        h_cal = z_epaule - p.fond
        cal = Pos(0, 0, p.fond) * boite_arrondie(cal_l, cal_w, h_cal, max(0.5, r_in - p.jeu))
        cal -= Pos(0, 0, p.fond + p.calage_fond) * boite_arrondie(cav_l, cav_w, h_cal, p.objet_r + p.jeu_objet)
        m.part("Calage", cal, couleur="#ff8a3d", eclate=(0, 0, 0.55))
        m.step("Calage")
        if p.encoche > 0:
            for s in (-1, 1):
                cal -= Pos(0, s * cal_w / 2, p.fond + h_cal) * Rot(90, 0, 0) * Cylinder(
                    p.encoche, p.calage_paroi * 2 + 2)
            m.part("Calage", cal)
            m.step("Encoches pour les doigts")

    # ---- objet de référence
    objet = Pos(0, 0, z_objet) * boite_arrondie(p.objet_l, p.objet_w, p.objet_h, p.objet_r)
    m.reference("Objet (Ace Pro)", objet, eclate=(0, 0, 1.15))
    m.step("Objet de référence")

    # ---- couvercle
    dessus = p.fond
    z_haut_int = z_objet + p.objet_h + p.jeu_objet
    h_couv = (z_haut_int - z_epaule) + dessus
    couv = Pos(0, 0, z_epaule) * boite_arrondie(out_l, out_w, h_couv, p.rayon)
    couv -= Pos(0, 0, z_epaule - 1) * boite_arrondie(in_l, in_w, h_couv - dessus + 1, r_in)
    couv -= Pos(0, 0, z_epaule - 1) * boite_arrondie(in_l + 2 * (t_levre + p.jeu), in_w + 2 * (t_levre + p.jeu),
                                                     p.levre + p.jeu + 1, r_in + t_levre + p.jeu)
    m.part("Couvercle", couv, couleur="#7ee081", eclate=(0, 0, 1.9), orientation_impression=(180, 0, 0))
    m.dim((-out_l / 2, out_w / 2, 0), (-out_l / 2, out_w / 2, z_epaule + h_couv), decalage=(-12, 8, 0))
    m.step("Couvercle")

    # ---- finitions
    if p.chanfrein > 0:
        m.part("Base", chanfrein_bas(base, p.chanfrein))
        if p.calage:
            m.part("Calage", chanfrein_bas(cal, min(p.chanfrein, 0.3)))
        m.step("Chanfreins 1re couche")

    m.note(f"Dimensions extérieures : {out_l:.1f} × {out_w:.1f} × {z_epaule + h_couv:.1f} mm")
