// impression.js — mode « Impression » : imprimante 3D paramétrique / D12, pièces sur le plateau
// et aperçu G-code couche par couche (Orca Slicer en arrière-plan).
import * as THREE from "three";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/addons/lines/LineSegmentsGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { construireImprimante } from "./imprimante3d.js";
import { t, langue } from "./i18n.js";

export const TYPES = {
  "Outer wall": ["Paroi extérieure", "Outer wall", "#ff8a3d"],
  "Inner wall": ["Paroi intérieure", "Inner wall", "#ffe14d"],
  "Overhang wall": ["Paroi en surplomb", "Overhang wall", "#3b5bff"],
  "Sparse infill": ["Remplissage", "Sparse infill", "#c0392b"],
  "Internal solid infill": ["Remplissage plein", "Solid infill", "#9b59d0"],
  "Solid infill": ["Remplissage plein", "Solid infill", "#9b59d0"],
  "Top surface": ["Surface supérieure", "Top surface", "#ff5470"],
  "Bottom surface": ["Surface inférieure", "Bottom surface", "#5f8cff"],
  "Bridge": ["Pont", "Bridge", "#4d9ad6"],
  "Internal Bridge": ["Pont interne", "Internal bridge", "#a7c4e0"],
  "Gap infill": ["Remplissage fin", "Gap infill", "#f2f2f2"],
  "Skirt": ["Jupe", "Skirt", "#18b394"],
  "Brim": ["Bordure", "Brim", "#18b394"],
  "Support": ["Support", "Support", "#3ddc5a"],
  "Support interface": ["Interface support", "Support interface", "#1f8f3a"],
  "Support transition": ["Transition support", "Support transition", "#13612a"],
  "Prime tower": ["Tour de purge", "Prime tower", "#b3e3ab"],
  "Ironing": ["Lissage", "Ironing", "#8c8cff"],
  "Floating vertical shell": ["Paroi flottante", "Floating wall", "#ffb36b"],
  "Custom": ["Personnalisé", "Custom", "#7a7a7a"],
};
const nomType = (k) => (TYPES[k] ? TYPES[k][langue() === "en" ? 1 : 0] : k);
const couleurType = (k) => TYPES[k]?.[2] || "#9aa4b2";

const ouvriers = [];
let idMessage = 0;
function lireGcode(url, prioritaire = true) {
  const k = prioritaire ? 0 : 1;
  let o = ouvriers[k];
  if (!o) {
    o = ouvriers[k] = { w: new Worker(new URL("./gcode-ouvrier.js", import.meta.url)), attente: new Map() };
    o.w.onmessage = (ev) => {
      const p = o.attente.get(ev.data.id); o.attente.delete(ev.data.id);
      if (ev.data.erreur) p?.rej(new Error(ev.data.erreur)); else p?.res(ev.data.gc);
    };
  }
  return new Promise((res, rej) => { const id = ++idMessage; o.attente.set(id, { res, rej }); o.w.postMessage({ id, url }); });
}

const APERCUS_GARDES = 5;
const apercus = new Map();
function apercu(id, prioritaire = true) {
  let p = apercus.get(id);
  if (p) { apercus.delete(id); apercus.set(id, p); return p; }
  p = lireGcode(`/api/gcode?id=${encodeURIComponent(id)}`, prioritaire);
  p.catch(() => apercus.delete(id));
  apercus.set(id, p);
  while (apercus.size > APERCUS_GARDES) apercus.delete(apercus.keys().next().value);
  return p;
}

export function creerImpression(ctx) {
  const { scene, camera, controls, $, toast, esc, purger, demanderRendu } = ctx;
  let dim = [...(ctx.dim || [230, 230, 240])];
  let preset = ctx.preset || "generique";

  const racine = new THREE.Group(); racine.visible = false; scene.add(racine);
  const piecesGrp = new THREE.Group();
  const cheminGrp = new THREE.Group();
  const squeletteGrp = new THREE.Group(); squeletteGrp.visible = false;
  let imprimante = null;

  function monterImprimante(nouvellesDim, nouveauPreset) {
    dim = [...nouvellesDim];
    preset = nouveauPreset || "generique";
    if (imprimante) {
      imprimante.lit.remove(piecesGrp, cheminGrp, squeletteGrp);
      purger(imprimante.grp);
      racine.remove(imprimante.grp);
    }
    imprimante = construireImprimante(dim, ctx.renderer, preset);
    racine.add(imprimante.grp);
    imprimante.lit.add(piecesGrp, cheminGrp, squeletteGrp);
    if (typeof I !== "undefined") {
      imprimante.couleursFilaments(I.options.filaments, +I.options.extrudeurs === 2 ? 2 : 1);
      imprimante.montrer(I.voirImprimante);
    }
  }

  const couleurCss = (v) => new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue(v).trim() || "#3fd0ff");
  const dureesConnues = new Map();
  let zone = null, animation = 0;

  function construireSquelette(boites) {
    for (const g of [...squeletteGrp.children]) { purger(g); squeletteGrp.remove(g); }
    const accent = couleurCss("--accent");
    const [lx, ly] = dim;
    zone = { x0: lx / 2 - 60, y0: ly / 2 - 60, x1: lx / 2 + 60, y1: ly / 2 + 60, z: 40 };
    if (boites?.length) {
      zone = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity, z: 1 };
      for (const b of boites) {
        const [x0, y0, z0, x1, y1, z1] = b;
        zone.x0 = Math.min(zone.x0, x0); zone.y0 = Math.min(zone.y0, y0);
        zone.x1 = Math.max(zone.x1, x1); zone.y1 = Math.max(zone.y1, y1); zone.z = Math.max(zone.z, z1);
        const geo = new THREE.BoxGeometry(x1 - x0, y1 - y0, Math.max(z1 - z0, 0.5));
        const fond = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.05, depthWrite: false }));
        const cadre = new THREE.LineSegments(new THREE.EdgesGeometry(geo),
          new THREE.LineDashedMaterial({ color: accent, dashSize: 3, gapSize: 2.2, transparent: true, opacity: 0.75 }));
        cadre.computeLineDistances();
        const boite = new THREE.Group(); boite.add(fond, cadre);
        boite.position.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
        boite.userData.boite = true;
        squeletteGrp.add(boite);
      }
    }
    const m = 6, w = zone.x1 - zone.x0 + 2 * m, h = zone.y1 - zone.y0 + 2 * m;
    const plan = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }));
    const bord = new THREE.LineSegments(new THREE.EdgesGeometry(plan.geometry), new THREE.LineBasicMaterial({ color: accent, transparent: true, opacity: 0.9 }));
    const tranche = new THREE.Group(); tranche.add(plan, bord);
    tranche.position.set((zone.x0 + zone.x1) / 2, (zone.y0 + zone.y1) / 2, 0);
    tranche.userData.tranche = true;
    squeletteGrp.add(tranche);
  }

  function animer() {
    animation = 0;
    if (!I.phase || !I.actif || !zone) return;
    const now = performance.now() / 1000;
    const k = (now % 2.6) / 2.6, z = zone.z * (k < 0.5 ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k));
    const tranche = squeletteGrp.children.find((g) => g.userData.tranche);
    if (tranche) tranche.position.z = z;
    for (const g of squeletteGrp.children) if (g.userData.boite) g.visible = I.phase !== "lecture";
    const x = zone.x0 + (zone.x1 - zone.x0) * (0.5 + 0.5 * Math.sin(now * 2.3));
    const y = zone.y0 + (zone.y1 - zone.y0) * (0.5 + 0.5 * Math.sin(now * 0.61));
    imprimante.placerTete(x, y, z + 0.3);
    demanderRendu(120);
    animation = requestAnimationFrame(animer);
  }
  function lancerAnimation() { if (!animation && I.phase && I.actif) animation = requestAnimationFrame(animer); }

  let chrono = 0;
  function changerPhase(phase) {
    const avant = I.phase;
    I.phase = phase; I.tPhase = performance.now();
    if (phase && !avant) { I.t0 = I.tPhase; I.finis = new Set(); I.exportCache = false; }
    if (phase && !squeletteGrp.children.length) {
      const anciens = I.resultat?.modele === I.modeleEnCours ? (I.resultat?.pieces_plateau || []).map((p) => p.bbox) : null;
      construireSquelette(anciens);
    }
    if (!phase) { for (const g of [...squeletteGrp.children]) { purger(g); squeletteGrp.remove(g); } zone = null; }
    clearInterval(chrono); chrono = phase ? setInterval(majChrono, 200) : 0;
    majVisibilite(); rendreResultat(); lancerAnimation(); demanderRendu();
  }

  const I = {
    actif: false, resultat: null, gc: null, couche: 0, cacheTypes: new Set(), trajets: false,
    voirImprimante: true, voirPieces: true, enCours: false, relancer: false, perime: true, numero: 0,
    phase: null, t0: 0, tPhase: 0, nbPlateaux: 1, finis: new Set(), exportCache: false, modeleEnCours: null,
    apercu: "type",
    options: {
      couche: 0.2, remplissage: 15, motif: "grid", parois: 2, supports: "aucun", bordure: "aucune", bordure_mm: 5,
      orienter: false, disposer: false,
      couleurs: 1, filaments: ["#3FA7FF", "#FF8A3D"], attribution: {}, purge: 200,
      extrudeurs: (() => { try { return +localStorage.getItem("strata-extrudeurs") === 2 ? 2 : 1; } catch { return 1; } })(),
    },
  };
  monterImprimante(dim, preset);

  const lignes = {};
  const INDEX_CORPS = new THREE.Uint16BufferAttribute([2, 4, 3, 4, 5, 3], 1);
  let traitsPixels = false;
  function formeTraits(geo) { geo.setIndex(traitsPixels ? INDEX_CORPS : geo.userData.indexComplet); }
  let trajetsObj = null, trajetsFins = null;
  const materiaux = [];

  let ecran = [1, 1];
  function largeurEcran(w, h) { ecran = [w, h]; for (const m of materiaux) m.resolution.set(w, h); }
  const LARGEUR_MM = 0.42, LARGEUR_MIN_PX = 1.5;
  function avantRendu() {
    if (!I.actif || !materiaux.length) return;
    const d = camera.position.distanceTo(controls.target);
    const px = LARGEUR_MM / ((2 * d * Math.tan((camera.fov * Math.PI) / 360)) / ecran[1]);
    const enPixels = px < LARGEUR_MIN_PX;
    if (enPixels !== traitsPixels) { traitsPixels = enPixels; for (const l of Object.values(lignes)) formeTraits(l.obj.geometry); }
    for (const m of materiaux) {
      if (m.worldUnits === enPixels) { m.worldUnits = !enPixels; m.needsUpdate = true; }
      m.linewidth = enPixels ? LARGEUR_MIN_PX : LARGEUR_MM;
    }
  }

  const couleurFil = (n) => I.options.filaments[(n || 1) - 1] || "#9aa4b2";
  const nomsPieces = () => (I.resultat?.pieces_plateau || []).map((p) => p.nom);
  function filamentDe(nom) {
    if (+I.options.couleurs !== 2) return 1;
    const choix = I.options.attribution?.[nom];
    if (choix) return +choix;
    const p = (I.resultat?.pieces_plateau || []).find((q) => q.nom === nom);
    return +(p?.filament || 1);
  }

  function afficherPieces(pieces) {
    for (const g of [...piecesGrp.children]) { purger(g); piecesGrp.remove(g); }
    for (const p of pieces || []) {
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(p.maillage.v, 3)); g.setIndex(p.maillage.t);
      if (p.maillage.n && p.maillage.n.length === p.maillage.v.length) g.setAttribute("normal", new THREE.Float32BufferAttribute(p.maillage.n, 3));
      else g.computeVertexNormals();
      const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: couleurFil(filamentDe(p.nom)), metalness: 0.0, roughness: 0.55, transparent: true, opacity: 1 }));
      const pos = []; for (const a of p.maillage.aretes) for (let i = 0; i + 5 < a.length; i += 3) pos.push(a[i], a[i + 1], a[i + 2], a[i + 3], a[i + 4], a[i + 5]);
      const ge = new THREE.BufferGeometry(); ge.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      const ar = new THREE.LineSegments(ge, new THREE.LineBasicMaterial({ color: 0x05080d, transparent: true, opacity: 0.6 }));
      const grp = new THREE.Group(); grp.add(m, ar); grp.userData.nom = p.nom; grp.userData.mat = m.material; piecesGrp.add(grp);
      const og = I.resultat?.objets_gcode?.[p.nom];
      if (og && p.bbox) {
        const dx = (og[0] + og[1]) / 2 - (p.bbox[0] + p.bbox[3]) / 2, dy = (og[2] + og[3]) / 2 - (p.bbox[1] + p.bbox[4]) / 2;
        if (Math.hypot(dx, dy) > 1) grp.position.set(dx, dy, 0);
      }
    }
    majVisibilite();
  }
  function recolorerPieces() {
    for (const g of piecesGrp.children) g.userData.mat?.color.set(couleurFil(filamentDe(g.userData.nom)));
  }

  function couleursSegments(typ, s) {
    const cols = new Float32Array(s.pos.length);
    const parType = new THREE.Color(couleurType(typ));
    const parFil = I.options.filaments.map((c) => new THREE.Color(c));
    for (let i = 0; i < s.couche.length; i++) {
      const base = I.apercu === "filament" ? (parFil[s.outil[i]] || parType) : parType;
      const f = s.couche[i] % 2 ? 0.86 : 1.0;
      for (let j = 0; j < 6; j += 3) { cols[i * 6 + j] = base.r * f; cols[i * 6 + j + 1] = base.g * f; cols[i * 6 + j + 2] = base.b * f; }
    }
    return cols;
  }

  function afficherGcode(gc) {
    for (const k in lignes) { cheminGrp.remove(lignes[k].obj); purger(lignes[k].obj); delete lignes[k]; }
    if (trajetsObj) { cheminGrp.remove(trajetsObj); purger(trajetsObj); trajetsObj = null; }
    materiaux.length = 0;
    I.gc = gc;
    for (const [typ, s] of Object.entries(gc.segs)) {
      const geo = new LineSegmentsGeometry(); geo.setPositions(s.pos);
      geo.setColors(couleursSegments(typ, s));
      geo.userData.indexComplet = geo.index; formeTraits(geo);
      const mat = new LineMaterial({ vertexColors: true, linewidth: LARGEUR_MM, worldUnits: true });
      mat.resolution.set(ecran[0], ecran[1]);
      materiaux.push(mat);
      const obj = new LineSegments2(geo, mat); obj.frustumCulled = false;
      cheminGrp.add(obj);
      lignes[typ] = { obj, fins: s.fins, n: s.couche.length, s };
    }
    if (gc.trajets.length) {
      const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(gc.trajets, 3));
      trajetsObj = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.35 }));
      trajetsFins = gc.trajetsFins; cheminGrp.add(trajetsObj);
    }
    ctx.redim?.();
    const r = $("#couches"); r.max = gc.nCouches; r.value = gc.nCouches;
    regleCouche(gc.nCouches);
    rendreLegende();
  }
  function recolorerGcode() {
    for (const [typ, l] of Object.entries(lignes)) l.obj.geometry.setColors(couleursSegments(typ, l.s));
    rendreLegende();
  }

  function regleCouche(n) {
    if (!I.gc) return;
    n = Math.max(1, Math.min(n, I.gc.nCouches)); I.couche = n;
    for (const [typ, l] of Object.entries(lignes)) {
      l.obj.geometry.instanceCount = l.fins[n - 1];
      l.obj.visible = !I.cacheTypes.has(typ);
    }
    if (trajetsObj) { trajetsObj.geometry.setDrawRange(0, trajetsFins[n - 1] * 2); trajetsObj.visible = I.trajets; }
    const z = I.gc.couchesZ[n - 1] ?? 0;
    $("#couches-v").innerHTML = `<b>${n}</b> / ${I.gc.nCouches}<br><span>${z.toFixed(2)} mm</span>`;
    $("#couches").value = n;
    let p = null;
    for (const l of Object.values(lignes)) {
      const k = l.fins[n - 1]; if (!k) continue;
      const a = l.obj.geometry.attributes.instanceEnd; if (!a) continue;
      const zz = a.getZ(k - 1); if (!p || zz >= p[2]) p = [a.getX(k - 1), a.getY(k - 1), zz];
    }
    if (p) imprimante.placerTete(p[0], p[1], p[2] + 0.2);
  }

  function rendreLegende() {
    const div = $("#legende"); div.innerHTML = "";
    if (!I.gc) { div.innerHTML = `<div class="vide">${esc(t("print.no_preview"))}</div>`; return; }
    if (I.apercu === "filament") {
      const n = I.resultat?.couleurs || 1;
      for (let i = 0; i < n; i++) {
        const el = document.createElement("div"); el.className = "leg";
        const g = I.resultat?.stats?.par_filament_g?.[i];
        el.innerHTML = `<i style="background:${couleurFil(i + 1)}"></i><span>Filament ${i + 1} (T${i})</span><span class="mono">${g != null ? g.toFixed(1) + " g" : ""}</span>`;
        div.appendChild(el);
      }
    }
    for (const [typ] of Object.entries(lignes).sort((a, b) => b[1].n - a[1].n)) {
      const el = document.createElement("label"); el.className = "leg" + (I.cacheTypes.has(typ) ? " off" : "");
      const pastille = I.apercu === "filament" ? "background:transparent;box-shadow:inset 0 0 0 1px var(--texte-doux)" : `background:${couleurType(typ)}`;
      el.innerHTML = `<i style="${pastille}"></i><span>${esc(nomType(typ))}</span><input type="checkbox" ${I.cacheTypes.has(typ) ? "" : "checked"}>`;
      el.querySelector("input").addEventListener("change", (e) => {
        e.target.checked ? I.cacheTypes.delete(typ) : I.cacheTypes.add(typ);
        el.classList.toggle("off", !e.target.checked);
        regleCouche(I.couche);
      });
      div.appendChild(el);
    }
  }

  function htmlPlateaux(r) {
    const pls = r?.plateaux || [];
    if (pls.length < 2) return "";
    const n = r.plateau_num || 1;
    const tot = r.total;
    const total = tot ? `<div class="aide">${esc(t("print.kit_total", { n: tot.plateaux, temps: dureeLisible(tot.temps_s), g: tot.filament_g }))}</div>` : "";
    return `<div class="plateaux"><div class="ctrl"><span>${esc(t("print.plate"))}</span><div class="segment">${pls.map((pl) =>
      `<button data-plateau="${pl.numero}" class="${pl.numero === n ? "actif" : ""}" title="${esc(pl.pieces.join(", "))}">${pl.numero}</button>`).join("")}</div></div>
      <div class="aide">${esc(t("print.on_plate", { pieces: (pls[n - 1]?.pieces || []).join(", ") }))}</div>${total}</div>`;
  }
  function dureeLisible(s) {
    if (s < 60) return `${Math.max(1, Math.round(s))} s`;
    const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
    return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m} min`;
  }
  function lierPlateaux(div) {
    for (const b of div.querySelectorAll("[data-plateau]")) b.addEventListener("click", () => {
      if (+b.dataset.plateau === (I.resultat?.plateau_num || 1) && I.gc) return;
      I.options.plateau = +b.dataset.plateau; decouper(`${t("print.plate")} ${b.dataset.plateau}…`);
    });
  }

  const ETAPES_DECOUPE = [["export", "Export 3MF"], ["orca", "Orca Slicer"], ["lecture", "G-code"]];
  function estimation() {
    const d = dureesConnues.get(I.modeleEnCours);
    return d ? (I.exportCache ? 0 : d.export) + d.orca : null;
  }
  function htmlSquelette(r) {
    const i = ETAPES_DECOUPE.findIndex(([k]) => k === I.phase);
    const est = estimation();
    const etapes = ETAPES_DECOUPE.map(([k, lib], j) => {
      const etat = j < i ? "fait" : j === i ? "encours" : "attente";
      let detail = "";
      if (k === "export" && j < i && I.exportCache) detail = t("status.cached");
      if (k === "orca" && I.nbPlateaux > 1 && j <= i) detail = `${I.finis.size}/${I.nbPlateaux}`;
      return `<li class="${etat}"><i></i><span>${esc(lib)}</span><small class="mono">${detail}${j === i ? '<span data-chrono></span>' : ""}</small></li>`;
    }).join("");
    const s = I.phase === "lecture" ? r?.stats || {} : {};
    const val = (v) => (v != null ? `<b>${v}</b>` : '<b class="sq-bloc"></b>');
    return `<div class="squelette" aria-busy="true">
      <ol class="sq-etapes">${etapes}</ol>
      <div class="sq-barre${est || I.phase === "lecture" ? "" : " indetermine"}"><div data-barre></div></div>
      <div class="aide" data-reste></div>
      <div class="chiffres">
        <div><span>${esc(t("print.time"))}</span>${val(s.temps)}</div>
        <div><span>${esc(t("print.filament"))}</span>${val(s.filament_g != null ? s.filament_g.toFixed(1) + " g" : null)}</div>
        <div><span>${esc(t("print.length"))}</span>${val(s.filament_m != null ? s.filament_m.toFixed(2) + " m" : null)}</div>
        <div><span>${esc(t("print.layers"))}</span>${val(s.couches)}</div>
      </div>
      <div class="sq-ligne"></div><div class="sq-ligne courte"></div>
    </div>`;
  }
  function majChrono() {
    if (!I.phase) return;
    const now = performance.now();
    const ec = $("#resultat [data-chrono]");
    if (ec) ec.textContent = `${I.finis.size && I.nbPlateaux > 1 ? " · " : ""}${Math.floor((now - I.tPhase) / 1000)} s`;
    const barre = $("#resultat [data-barre]");
    const est = estimation();
    const f = I.phase === "lecture" ? 0.97 : est ? Math.min(0.95, (now - I.t0) / 1000 / est) : null;
    if (barre) barre.style.width = f == null ? "" : `${(f * 100).toFixed(1)}%`;
    const reste = $("#resultat [data-reste]");
    if (reste && est && I.phase !== "lecture") {
      const rem = Math.round(est - (now - I.t0) / 1000);
      reste.textContent = rem > 0 ? `≈ ${dureeLisible(rem)}` : "…";
    }
  }

  function rendreResultat() {
    const r = I.resultat, div = $("#resultat");
    if (I.phase) { div.innerHTML = htmlPlateaux(I.phase === "lecture" ? r : null) + htmlSquelette(r); majChrono(); lierPlateaux(div); return; }
    if (I.enCours) { div.innerHTML = htmlPlateaux(r) + `<div class="vide">${esc(I.attente || "Orca Slicer…")}</div>`; lierPlateaux(div); return; }
    if (!r) { div.innerHTML = `<div class="vide">${esc(t("print.click_slice"))}</div>`; return; }
    if (!r.ok) {
      div.innerHTML = htmlPlateaux(r) + `<div class="alerte erreur">${esc(r.erreur || "Error")}</div>` +
        (r.journal ? `<details><summary class="aide">Orca log</summary><pre class="journal">${esc(r.journal)}</pre></details>` : "");
      lierPlateaux(div);
      return;
    }
    const s = r.stats || {};
    const parFil = (s.par_filament_g || []).length > 1
      ? `<div class="fil-stats">${s.par_filament_g.map((g, i) => `<span><i style="background:${(r.filaments || [])[i]}"></i>${g.toFixed(1)} g</span>`).join("")}<span>${s.changements || 0}×</span></div>` : "";
    div.innerHTML = htmlPlateaux(r) + `
      <div class="chiffres">
        <div><span>${esc(t("print.time"))}</span><b>${esc(s.temps || "–")}</b></div>
        <div><span>${esc(t("print.filament"))}</span><b>${s.filament_g != null ? s.filament_g.toFixed(1) + " g" : "–"}</b></div>
        <div><span>${esc(t("print.length"))}</span><b>${s.filament_m != null ? s.filament_m.toFixed(2) + " m" : "–"}</b></div>
        <div><span>${esc(t("print.layers"))}</span><b>${s.couches ?? "–"}</b></div>
      </div>${parFil}
      <div class="aide">${esc(r.profils?.imprimante || "")} · ${esc(r.profils?.filament || "")}</div>` +
      (r.note ? `<div class="alerte info">${esc(r.note)}</div>` : "") +
      (I.perime ? `<div class="alerte attention">${esc(t("print.stale"))}</div>` : "");
    const [lx, ly, lz] = dim;
    for (const p of r.pieces_plateau || []) {
      const b = p.bbox;
      if (b[0] < 0 || b[1] < 0 || b[3] > lx || b[4] > ly || b[5] > lz) {
        div.insertAdjacentHTML("beforeend", `<div class="alerte erreur">${esc(t("print.out_of_bed", { nom: p.nom }))}</div>`);
      }
    }
    lierPlateaux(div);
  }

  function majVisibilite() {
    imprimante.montrer(I.voirImprimante);
    const avecGcode = !!I.gc && I.resultat?.ok;
    const prepa = I.phase === "export" || I.phase === "orca";
    squeletteGrp.visible = !!I.phase && I.actif;
    piecesGrp.visible = I.voirPieces && !prepa && !(avecGcode && I.resultat?.options?.orienter);
    piecesGrp.traverse((o) => { if (o.isMesh) { o.material.opacity = avecGcode ? 0.12 : 1; o.material.depthWrite = !avecGcode; } });
    cheminGrp.visible = avecGcode && !prepa;
    $("#couches-box").style.display = avecGcode && !prepa && I.actif ? "flex" : "none";
    if (I.phase) return;
    if (avecGcode) regleCouche(I.couche); else imprimante.placerTete(dim[0] / 2, dim[1] / 2, Math.min(80, (dim[2] || 240) * 0.35));
  }

  function cadrer() {
    const [cx, cy, cz] = imprimante.cadreCamera.centre;
    const k = (imprimante.cadreCamera.dist || 1200) / 1200;
    controls.target.set(cx, cy, cz);
    camera.position.set(cx + 620 * k, cy - 1150 * k, cz + 600 * k);
    camera.updateProjectionMatrix();
  }

  async function decouper(attente) {
    if (I.enCours) { I.relancer = true; return; }
    I.enCours = true; I.relancer = false; I.attente = typeof attente === "string" ? attente : ""; rendreResultat();
    $("#b-decouper").disabled = true;
    try {
      const r = await (await fetch("/api/decouper", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(I.options) })).json();
      if (!r.ok) toast(`<b style="color:var(--erreur)">Orca</b><br>${esc(r.erreur || "")}`, 7000);
    } catch { toast(t("msg.unreachable")); }
    I.enCours = false; $("#b-decouper").disabled = false; rendreResultat();
    setTimeout(() => { if (!I.enCours && (I.phase === "export" || I.phase === "orca")) changerPhase(null); }, 2000);
    if (I.relancer) decouper();
  }
  let relanceTimer = null;
  function redecouperBientot() { clearTimeout(relanceTimer); relanceTimer = setTimeout(decouper, 700); }

  async function recevoir(m) {
    if (m.event === "decoupe_debut") {
      I.enCours = true; I.attente = ""; I.options = { ...I.options, ...m.options };
      I.modeleEnCours = m.modele || I.resultat?.modele || null;
      for (const g of [...squeletteGrp.children]) { purger(g); squeletteGrp.remove(g); }
      I.nbPlateaux = 1;
      rendreOptions(); changerPhase("export");
    }
    if (m.event === "decoupe_etape") {
      if (m.etape === "export") { I.exportCache = !!m.cache; rendreResultat(); }
      if (m.etape === "orca") {
        I.nbPlateaux = m.plateaux || 1;
        const n = Math.min(+I.options.plateau || 1, I.nbPlateaux);
        construireSquelette((m.pieces || []).filter((p) => (p.plateau || 1) === n).map((p) => p.bbox));
        changerPhase("orca");
      }
      if (m.etape === "plateau_fini") { I.finis.add(m.numero); rendreResultat(); }
    }
    if (m.event === "impression") {
      if (m.ok && !m.depuis_cache && m.duree_s != null && m.modele) {
        const ex = m.export_cache ? dureesConnues.get(m.modele)?.export ?? 0 : m.duree_export_s || 0;
        dureesConnues.set(m.modele, { export: ex, orca: Math.max(1, m.duree_s - (m.duree_export_s || 0)) });
      }
      const phaseAvant = I.phase;
      I.enCours = false; I.resultat = m; I.perime = false; I.numero = m.numero;
      if (m.options) I.options = { ...I.options, ...m.options, plateau: m.plateau_num || 1 };
      if (m.filaments) I.options.filaments = m.filaments;
      if (m.couleurs === 2 && I.apercu === "type" && !I.apercuChoisi) I.apercu = "filament";
      rendreOptions();
      afficherPieces(m.pieces_plateau);
      I.gc = null;
      if (m.ok && phaseAvant) changerPhase("lecture"); else if (phaseAvant) changerPhase(null);
      majVisibilite(); rendreResultat(); demanderRendu();
      if (m.ok) {
        try {
          const gc = await (m.gcode_id ? apercu(m.gcode_id) : lireGcode(`/api/gcode?n=${m.numero}`));
          if (I.numero !== m.numero) return;
          afficherGcode(gc);
        } catch (e) { toast(`G-code: ${esc(e.message)}`); }
        if (I.numero === m.numero && I.phase === "lecture") changerPhase(null);
      }
      majVisibilite(); rendreResultat(); rendreLegende(); rendreCouleurs(); demanderRendu();
      for (const pl of (m.par_plateau || []).slice(0, APERCUS_GARDES - 1)) {
        if (pl.ok && pl.gcode_id && pl.gcode_id !== m.gcode_id) apercu(pl.gcode_id, false).catch(() => {});
      }
    }
  }

  function rendreCouleurs() {
    const o = I.options;
    if (+o.couleurs === 2) o.extrudeurs = 2;
    const ext = +o.extrudeurs === 2 ? 2 : 1, deux = ext === 2 && +o.couleurs === 2;
    for (const b of document.querySelectorAll("#o-extrudeurs button")) b.classList.toggle("actif", +b.dataset.n === ext);
    $("#o-couleurs").hidden = ext === 1; $("#apercu-ligne").hidden = ext === 1;
    for (const b of document.querySelectorAll("#o-couleurs button")) b.classList.toggle("actif", +b.dataset.n === (deux ? 2 : 1));
    for (const b of document.querySelectorAll("#o-apercu button")) b.classList.toggle("actif", b.dataset.v === I.apercu);
    $("#o-fil1").value = o.filaments[0].toLowerCase(); $("#o-fil2").value = o.filaments[1].toLowerCase();
    $("#fil2-ligne").hidden = ext === 1; $("#purge-box").hidden = !deux;
    $("#o-purge").value = o.purge; $("#o-purge-v").textContent = `${o.purge} mm³`;
    imprimante.couleursFilaments(o.filaments, ext);
    const div = $("#attrib"); div.innerHTML = "";
    if (!deux) return;
    const noms = nomsPieces();
    if (!noms.length) { div.innerHTML = `<div class="vide">${esc(t("print.click_slice"))}</div>`; return; }
    for (const nom of noms) {
      const f = filamentDe(nom);
      const el = document.createElement("div"); el.className = "attrib";
      el.innerHTML = `<i style="background:${couleurFil(f)}"></i><span>${esc(nom)}</span>
        <div class="segment mini"><button data-f="1" class="${f === 1 ? "actif" : ""}">1</button><button data-f="2" class="${f === 2 ? "actif" : ""}">2</button></div>`;
      for (const b of el.querySelectorAll("button")) b.addEventListener("click", () => {
        I.options.attribution = { ...I.options.attribution, [nom]: +b.dataset.f };
        rendreCouleurs(); recolorerPieces(); redecouperBientot();
      });
      div.appendChild(el);
    }
  }
  function passerEnCouleurs(n) {
    I.options.couleurs = n;
    if (n === 2) {
      const noms = nomsPieces();
      const dejaChoisi = noms.some((nom) => I.options.attribution?.[nom]) || (I.resultat?.pieces_plateau || []).some((p) => p.filament);
      if (!dejaChoisi && noms.length > 1) I.options.attribution = Object.fromEntries(noms.map((nom, i) => [nom, (i % 2) + 1]));
      I.apercu = "filament";
    } else I.apercu = "type";
    rendreCouleurs(); recolorerPieces(); recolorerGcode(); redecouperBientot();
  }

  for (const b of document.querySelectorAll("#o-couleurs button")) b.addEventListener("click", () => passerEnCouleurs(+b.dataset.n));
  for (const b of document.querySelectorAll("#o-extrudeurs button")) b.addEventListener("click", () => {
    const n = +b.dataset.n;
    I.options.extrudeurs = n;
    try { localStorage.setItem("strata-extrudeurs", String(n)); } catch {}
    if (n === 1 && +I.options.couleurs === 2) passerEnCouleurs(1);
    else rendreCouleurs();
  });
  for (const b of document.querySelectorAll("#o-apercu button")) b.addEventListener("click", () => { I.apercu = b.dataset.v; I.apercuChoisi = true; rendreCouleurs(); recolorerGcode(); });
  for (const [id, i] of [["#o-fil1", 0], ["#o-fil2", 1]]) {
    $(id).addEventListener("input", (e) => {
      I.options.filaments = I.options.filaments.map((c, k) => (k === i ? e.target.value.toUpperCase() : c));
      imprimante.couleursFilaments(I.options.filaments, +I.options.extrudeurs === 2 ? 2 : 1);
      recolorerPieces(); recolorerGcode();
    });
    $(id).addEventListener("change", () => { rendreCouleurs(); redecouperBientot(); });
  }
  $("#o-purge").addEventListener("input", (e) => ($("#o-purge-v").textContent = `${e.target.value} mm³`));
  $("#o-purge").addEventListener("change", (e) => { I.options.purge = +e.target.value; redecouperBientot(); });

  function rendreOptions() {
    const o = I.options;
    $("#o-couche").value = String(o.couche);
    $("#o-remplissage").value = o.remplissage; $("#o-remplissage-v").textContent = `${o.remplissage} %`;
    $("#o-motif").value = o.motif; $("#o-parois").value = o.parois;
    $("#o-supports").value = o.supports; $("#o-bordure").value = o.bordure;
    $("#t-orienter").classList.toggle("on", !!o.orienter); $("#t-disposer").classList.toggle("on", !!o.disposer);
    rendreCouleurs();
  }
  const lier = (id, cle, conv = (v) => v) => $(id).addEventListener("change", (e) => { I.options[cle] = conv(e.target.value); });
  lier("#o-couche", "couche", parseFloat); lier("#o-motif", "motif"); lier("#o-parois", "parois", (v) => parseInt(v, 10));
  lier("#o-supports", "supports"); lier("#o-bordure", "bordure"); lier("#o-remplissage", "remplissage", (v) => parseInt(v, 10));
  $("#o-remplissage").addEventListener("input", (e) => ($("#o-remplissage-v").textContent = `${e.target.value} %`));
  for (const [id, cle] of [["#t-orienter", "orienter"], ["#t-disposer", "disposer"]])
    $(id).addEventListener("click", (e) => { I.options[cle] = !I.options[cle]; e.target.classList.toggle("on", I.options[cle]); });
  $("#b-decouper").addEventListener("click", () => decouper());
  $("#b-gcode").addEventListener("click", async () => {
    if (!I.resultat?.ok) return toast(t("print.click_slice"));
    await fetch("/api/dossier", { method: "POST" });
    toast(`<span class="mono">${esc(I.resultat.gcode)}</span>`, 7000);
  });
  $("#couches").addEventListener("input", (e) => regleCouche(+e.target.value));
  $("#t-trajets").addEventListener("click", (e) => { I.trajets = !I.trajets; e.target.classList.toggle("on", I.trajets); regleCouche(I.couche); });
  $("#t-imprimante").addEventListener("click", (e) => { I.voirImprimante = !I.voirImprimante; e.target.classList.toggle("on", I.voirImprimante); majVisibilite(); });
  $("#t-pieces3d").addEventListener("click", (e) => { I.voirPieces = !I.voirPieces; e.target.classList.toggle("on", I.voirPieces); majVisibilite(); });
  rendreOptions(); rendreResultat(); rendreLegende();

  return {
    I,
    configurer(cfg = {}) {
      const ndim = cfg.plateau?.length === 3 ? cfg.plateau : dim;
      const npreset = cfg.modele_imprimante || preset;
      const change = ndim.some((v, i) => v !== dim[i]) || npreset !== preset;
      $("#imp-profil-nom").textContent = cfg.imprimante || "Generic FDM";
      $("#imp-profil-meta").textContent = `${ndim[0]} × ${ndim[1]} × ${ndim[2]} mm · ${cfg.buse ?? 0.4} mm · ${cfg.filament || "PLA"}`;
      if (change) {
        monterImprimante(ndim, npreset);
        majVisibilite();
        if (I.actif) cadrer();
        demanderRendu();
      }
    },
    rafraichirTextes() { rendreResultat(); rendreLegende(); rendreCouleurs(); },
    activer(on) {
      I.actif = on; racine.visible = on; majVisibilite();
      if (!on) return;
      lancerAnimation();
      cadrer();
      if (I.resultat && !I.perime) return;
      fetch("/api/impression").then((r) => r.json()).then((r) => {
        if (r.options_courantes) { I.options = { ...I.options, ...r.options_courantes }; rendreOptions(); }
      }).catch(() => {}).finally(decouper);
    },
    modeleModifie() { I.perime = true; rendreResultat(); if (I.actif) decouper(); },
    recevoir, cadrer, largeurEcran, avantRendu,
    appliquer(o) {
      if (o.couche != null && I.gc) regleCouche(o.couche < 0 ? I.gc.nCouches + 1 + o.couche : o.couche);
      if (o.deplacements != null) { I.trajets = !!o.deplacements; $("#t-trajets").classList.toggle("on", I.trajets); regleCouche(I.couche); }
      if (o.imprimante != null) { I.voirImprimante = !!o.imprimante; $("#t-imprimante").classList.toggle("on", I.voirImprimante); majVisibilite(); }
      if (o.apercu === "filament" || o.apercu === "type") { I.apercu = o.apercu; rendreCouleurs(); recolorerGcode(); }
    },
    legende() {
      const s = I.resultat?.stats || {};
      const c = I.resultat?.couleurs === 2 ? ` · 2 couleurs (${(s.par_filament_g || []).map((g) => g.toFixed(0) + " g").join(" + ")})` : "";
      return I.gc ? `${t("nav.print")} · ${I.couche}/${I.gc.nCouches} · ${s.temps || ""} · ${s.filament_g ?? "?"} g${c}` : `${t("nav.print")}`;
    },
  };
}
