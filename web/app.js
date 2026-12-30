// app.js — interface 3D de STRATA (Three.js + WebSocket /ws).
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/CSS2DRenderer.js";
import { creerImpression } from "./impression.js";
import { t, langue, appliquerLangue } from "./i18n.js";

const $ = (s) => document.querySelector(s);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const HDR = { "Content-Type": "application/json", "X-STRATA": "1" };

// ------------------------------------------------------------------ état
const S = {
  etapes: [], courante: -1, live: true, spec: null, valeurs: {}, stats: null, alertes: [],
  eclate: 0, coupe: { on: false, axe: "x", pos: 0.5, inverse: false },
  cotes: true, aretes: true, noms: false, plateau: true, transp: 0, fil: false,
  mesure: false, points: [], cachees: new Set(), selection: null, modele: null, titres: {},
  config: {}, dejaCadre: false, enCours: false, mode: "modele",
};
let imp = null;
const couleursPerso = (() => {
  try { return JSON.parse(localStorage.getItem("strata-couleurs") || "{}"); } catch { return {}; }
})();

// ------------------------------------------------------------------ scène Three.js
const canvas = $("#vue");
const main = canvas.parentElement;
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setClearColor(0x000000, 0);
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.localClippingEnabled = true;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
const labels = new CSS2DRenderer({ element: $("#labels") });

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, 0.5, 20000);
camera.up.set(0, 0, 1);
camera.position.set(220, -260, 200);
const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.12;

scene.add(new THREE.HemisphereLight(0xdfefff, 0x1a2230, 1.4));
const soleil = new THREE.DirectionalLight(0xffffff, 1.6);
soleil.position.set(200, -300, 500);
scene.add(soleil);
const contre = new THREE.DirectionalLight(0x88ccff, 0.6);
contre.position.set(-300, 200, 150);
scene.add(contre);

const plateauGrp = new THREE.Group();
scene.add(plateauGrp);
function construirePlateau(dim = S.config.plateau || [230, 230, 240]) {
  vider(plateauGrp);
  const [lx, ly] = dim;
  const grille = new THREE.GridHelper(Math.max(lx, ly), Math.max(lx, ly) / 10, css("--plateau"), css("--plateau"));
  grille.rotation.x = Math.PI / 2;
  grille.material.transparent = true; grille.material.opacity = 0.6;
  plateauGrp.add(grille);
  const cadre = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.PlaneGeometry(lx, ly)),
    new THREE.LineBasicMaterial({ color: css("--accent"), transparent: true, opacity: 0.55 }));
  plateauGrp.add(cadre);
  const axes = new THREE.AxesHelper(20);
  axes.position.set(-lx / 2, -ly / 2, 0.05);
  plateauGrp.add(axes);
  $("#lib-plateau").textContent = t("view.bed", { x: lx, y: ly });
}

const modeleGrp = new THREE.Group(); scene.add(modeleGrp);
const cotesGrp = new THREE.Group(); scene.add(cotesGrp);
const mesureGrp = new THREE.Group(); scene.add(mesureGrp);

const planCoupe = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0);
const plansActifs = [];
const visuCoupe = new THREE.Mesh(
  new THREE.PlaneGeometry(1, 1),
  new THREE.MeshBasicMaterial({ color: css("--coupe"), transparent: true, opacity: 0.06, side: THREE.DoubleSide, depthWrite: false }));
const visuCoupeBord = new THREE.LineSegments(
  new THREE.EdgesGeometry(new THREE.PlaneGeometry(1, 1)),
  new THREE.LineBasicMaterial({ color: css("--coupe"), transparent: true, opacity: 0.6 }));
visuCoupe.add(visuCoupeBord); visuCoupe.visible = false; scene.add(visuCoupe);

function purger(obj) {
  obj.traverse((x) => {
    if (x.isCSS2DObject) x.element.remove();
    x.geometry?.dispose();
    for (const m of [x.material].flat()) m?.dispose?.();
  });
}
function vider(grp) { for (const c of [...grp.children]) { purger(c); grp.remove(c); } }

// ------------------------------------------------------------------ pièces
const objets = new Map();
let boiteModele = new THREE.Box3(new THREE.Vector3(-50, -50, 0), new THREE.Vector3(50, 50, 50));

function materiauPiece(p) {
  const couleur = couleursPerso[`${S.modele}/${p.nom}`] || p.couleur;
  const m = new THREE.MeshStandardMaterial({
    color: couleur, metalness: 0.08, roughness: 0.55, side: THREE.DoubleSide,
    clippingPlanes: plansActifs, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  });
  const capColor = new THREE.Color(css("--coupe"));
  m.userData.cap = { value: p.fantome ? 0 : 1 };
  m.onBeforeCompile = (sh) => {
    sh.uniforms.uCapCol = { value: capColor };
    sh.uniforms.uCap = m.userData.cap;
    sh.fragmentShader = sh.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform vec3 uCapCol; uniform float uCap;")
      .replace("#include <color_fragment>", "#include <color_fragment>\nif (!gl_FrontFacing && uCap > 0.5) { diffuseColor.rgb = uCapCol; }");
  };
  if (p.fantome || p.opacite != null) {
    m.transparent = true; m.opacity = p.opacite ?? 0.35; m.depthWrite = false;
  }
  return m;
}

function creerPiece(p) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(p.maillage.v, 3));
  g.setIndex(p.maillage.t);
  if (p.maillage.n && p.maillage.n.length === p.maillage.v.length) g.setAttribute("normal", new THREE.Float32BufferAttribute(p.maillage.n, 3));
  else g.computeVertexNormals();
  g.computeBoundingBox();
  const mesh = new THREE.Mesh(g, materiauPiece(p));
  mesh.userData.nom = p.nom;
  mesh.renderOrder = p.fantome ? 2 : 1;

  const pos = [];
  for (const a of p.maillage.aretes) for (let i = 0; i + 5 < a.length; i += 3) pos.push(a[i], a[i + 1], a[i + 2], a[i + 3], a[i + 4], a[i + 5]);
  const ge = new THREE.BufferGeometry(); ge.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  const aretes = new THREE.LineSegments(ge, new THREE.LineBasicMaterial({
    color: p.fantome ? 0x9aa4b2 : 0x05080d, transparent: true, opacity: p.fantome ? 0.5 : 0.85, clippingPlanes: plansActifs }));

  const fil = new THREE.Mesh(g, new THREE.MeshBasicMaterial({
    color: couleursPerso[`${S.modele}/${p.nom}`] || p.couleur, wireframe: true, transparent: true,
    opacity: p.fantome ? 0.3 : 0.75, depthWrite: false, clippingPlanes: plansActifs }));
  fil.visible = false; fil.renderOrder = 3;

  const grp = new THREE.Group(); grp.add(mesh, aretes, fil);
  const el = document.createElement("div"); el.className = "nom-label"; el.textContent = p.nom;
  const lab = new CSS2DObject(el); const c = new THREE.Vector3(); g.boundingBox.getCenter(c);
  lab.position.set(c.x, c.y, g.boundingBox.max.z + 3); grp.add(lab); grp.userData.label = lab;
  return { grp, mesh, aretes, fil, data: p, cible: new THREE.Vector3() };
}

function afficherEtape(i) {
  const e = S.etapes[i]; if (!e) return;
  S.courante = i;
  const noms = new Set(e.pieces.map((p) => p.nom));
  for (const [nom, o] of objets) if (!noms.has(nom)) { purger(o.grp); modeleGrp.remove(o.grp); objets.delete(nom); }
  for (const p of e.pieces) {
    const o = objets.get(p.nom);
    if (o && o.data === p) continue;
    if (o && o.data.maillage === p.maillage && ["couleur", "fantome", "opacite"].every((k) => o.data[k] === p[k])) { o.data = p; continue; }
    const neuf = creerPiece(p);
    if (o) { neuf.grp.position.copy(o.grp.position); purger(o.grp); modeleGrp.remove(o.grp); }
    objets.set(p.nom, neuf); modeleGrp.add(neuf.grp);
  }
  boiteModele = new THREE.Box3();
  for (const p of e.pieces) boiteModele.union(new THREE.Box3(new THREE.Vector3(...p.bbox.slice(0, 3)), new THREE.Vector3(...p.bbox.slice(3))));
  calculerDirections();
  dessinerCotes(e.cotes);
  appliquerVisibilite();
  majCoupe();
  rendreEtapes();
  rendrePieces();
  if (!S.dejaCadre) { cadrer(); S.dejaCadre = true; }
}

function calculerDirections() {
  const centre = new THREE.Vector3(); boiteModele.getCenter(centre);
  const taille = boiteModele.getSize(new THREE.Vector3()).length() || 100;
  const blocs = new Map();
  for (const [nom, o] of objets) {
    const cle = o.data.groupe ? "groupe:" + o.data.groupe : "piece:" + nom;
    if (!blocs.has(cle)) blocs.set(cle, []);
    blocs.get(cle).push(o);
  }
  for (const membres of blocs.values()) {
    const avecSens = membres.find((o) => o.data.eclate);
    let d;
    if (avecSens) d = new THREE.Vector3(...avecSens.data.eclate);
    else {
      const b = new THREE.Box3(); for (const o of membres) b.union(o.mesh.geometry.boundingBox);
      d = b.getCenter(new THREE.Vector3()).sub(centre); if (d.length() < 1e-3) d.set(0, 0, 0); else d.normalize();
    }
    d.multiplyScalar(taille * 0.32);
    for (const o of membres) o.dir = d.clone();
  }
}

function piecesDe(nom) {
  const e = S.etapes[S.courante];
  const membres = (e?.pieces || []).filter((p) => p.groupe === nom).map((p) => p.nom);
  return membres.length ? membres : [nom];
}

function appliquerVisibilite() {
  for (const [nom, o] of objets) {
    o.grp.visible = !S.cachees.has(nom);
    o.aretes.visible = S.aretes;
    o.fil.visible = S.fil;
    o.grp.userData.label.visible = S.noms;
    const m = o.mesh.material;
    if (!o.data.fantome) {
      const tr = S.transp;
      m.transparent = tr > 0 || o.data.opacite != null;
      m.opacity = tr > 0 ? 1 - tr : (o.data.opacite ?? 1);
      m.depthWrite = tr === 0; m.needsUpdate = true;
      m.colorWrite = !(S.fil && tr === 0);
    }
    m.emissive = new THREE.Color(S.selection === nom ? 0x0d3a4a : 0x000000);
  }
  cotesGrp.visible = S.cotes && S.mode === "modele";
  for (const o of objets.values()) o.grp.traverse((x) => { if (x.userData.estCote) x.visible = S.cotes; });
  plateauGrp.visible = S.plateau && S.mode === "modele";
}

// ------------------------------------------------------------------ modes Modèle / Impression
function majTitresPanneaux() {
  const imp_ = S.mode === "impression";
  $("#titre-gauche").textContent = t(imp_ ? "panel.print" : "panel.settings");
  $("#titre-droite").textContent = t(imp_ ? "panel.preview" : "panel.view");
}
function changerMode(mode) {
  if (mode === S.mode) return;
  arreterLecture();
  S.mode = mode;
  const imp_ = mode === "impression";
  document.body.classList.toggle("impression", imp_);
  $("#m-modele").classList.toggle("actif", !imp_); $("#m-impression").classList.toggle("actif", imp_);
  $("#g-modele").hidden = imp_; $("#d-modele").hidden = imp_;
  $("#g-impression").hidden = !imp_; $("#d-impression").hidden = !imp_;
  majTitresPanneaux();
  for (const g of [modeleGrp, cotesGrp, mesureGrp]) g.visible = !imp_;
  if (imp_) visuCoupe.visible = false; else majCoupe();
  appliquerVisibilite();
  imp.activer(imp_);
  if (!imp_) cadrer();
}

// ------------------------------------------------------------------ cotes
function texteLabel(cls, txt) { const el = document.createElement("div"); el.className = cls; el.textContent = txt; return new CSS2DObject(el); }

function dessinerCote(c) {
  const a = new THREE.Vector3(...c.a), b = new THREE.Vector3(...c.b), d = new THREE.Vector3(...c.decalage);
  const a2 = a.clone().add(d), b2 = b.clone().add(d);
  const col = css("--cote");
  const grp = new THREE.Group(); grp.userData.estCote = true;
  const mat = new THREE.LineBasicMaterial({ color: col, depthTest: false, transparent: true });
  const lignes = [a, a2, b, b2, a2, b2].flatMap((v) => [v.x, v.y, v.z]);
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(lignes, 3));
  const ls = new THREE.LineSegments(g, mat); ls.renderOrder = 10; grp.add(ls);
  const dir = b2.clone().sub(a2); const L = dir.length(); dir.normalize();
  const fl = Math.min(3, L / 5);
  for (const [p, s] of [[a2, 1], [b2, -1]]) {
    const cone = new THREE.Mesh(new THREE.ConeGeometry(fl * 0.35, fl, 10), new THREE.MeshBasicMaterial({ color: col, depthTest: false }));
    cone.position.copy(p).addScaledVector(dir, (s * fl) / 2);
    cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().multiplyScalar(-s));
    cone.renderOrder = 10; grp.add(cone);
  }
  const lab = texteLabel("cote-label", c.label ?? `${(+a.distanceTo(b).toFixed(2))}`);
  lab.position.copy(a2.clone().add(b2).multiplyScalar(0.5)); grp.add(lab);
  return grp;
}

function dessinerCotes(cotes) {
  vider(cotesGrp);
  for (const o of objets.values()) for (const x of [...o.grp.children]) if (x.userData.estCote) { purger(x); o.grp.remove(x); }
  for (const c of cotes || []) {
    const g = dessinerCote(c);
    const o = c.piece && objets.get(c.piece);
    (o ? o.grp : cotesGrp).add(g);
  }
}

// ------------------------------------------------------------------ coupe & caméra
function majCoupe() {
  plansActifs.length = 0;
  visuCoupe.visible = S.coupe.on;
  if (!S.coupe.on) { $("#pos-coupe-v").textContent = "–"; return; }
  const axe = { x: 0, y: 1, z: 2 }[S.coupe.axe];
  const min = boiteModele.min.getComponent(axe) - 1, max = boiteModele.max.getComponent(axe) + 1;
  const v = min + (max - min) * S.coupe.pos;
  const signe = (S.coupe.axe === "y" ? 1 : -1) * (S.coupe.inverse ? -1 : 1);
  planCoupe.normal.set(0, 0, 0).setComponent(axe, signe); planCoupe.constant = -signe * v;
  plansActifs.push(planCoupe);
  $("#pos-coupe-v").textContent = `${v.toFixed(1)}`;
  const sz = boiteModele.getSize(new THREE.Vector3()); const c = boiteModele.getCenter(new THREE.Vector3());
  visuCoupe.position.copy(c); visuCoupe.position.setComponent(axe, v);
  visuCoupe.rotation.set(0, 0, 0);
  const marge = 1.25;
  if (S.coupe.axe === "x") { visuCoupe.rotation.y = Math.PI / 2; visuCoupe.scale.set(sz.z * marge, sz.y * marge, 1); }
  if (S.coupe.axe === "y") { visuCoupe.rotation.x = Math.PI / 2; visuCoupe.scale.set(sz.x * marge, sz.z * marge, 1); }
  if (S.coupe.axe === "z") { visuCoupe.scale.set(sz.x * marge, sz.y * marge, 1); }
  for (const o of objets.values()) { o.mesh.material.needsUpdate = true; o.aretes.material.needsUpdate = true; }
}

function boiteVisible() {
  const b = new THREE.Box3();
  for (const o of objets.values()) {
    if (!o.grp.visible) continue;
    b.union(o.mesh.geometry.boundingBox.clone().translate(o.dir ? o.dir.clone().multiplyScalar(S.eclate) : new THREE.Vector3()));
  }
  return b.isEmpty() ? boiteModele.clone() : b;
}
function ajusterProfondeur() {
  const d = camera.position.distanceTo(controls.target);
  const near = THREE.MathUtils.clamp(d / 150, 0.5, 40), far = Math.max(5000, d * 30);
  if (Math.abs(near - camera.near) > near * 0.05 || Math.abs(far - camera.far) > far * 0.05) {
    camera.near = near; camera.far = far; camera.updateProjectionMatrix();
  }
}
function cadrer(vue = "iso") {
  const bx = boiteVisible();
  const c = bx.getCenter(new THREE.Vector3());
  const r = Math.max(bx.getSize(new THREE.Vector3()).length(), 40);
  const dist = r / (2 * Math.tan((camera.fov * Math.PI) / 360)) * 1.45;
  const dirs = { iso: [0.62, -0.72, 0.55], dessus: [0, -0.0001, 1], face: [0, -1, 0.0001], cote: [1, 0, 0.0001] };
  const d = new THREE.Vector3(...dirs[vue]).normalize();
  controls.target.copy(c);
  camera.position.copy(c).addScaledVector(d, dist);
  camera.updateProjectionMatrix();
}

// ------------------------------------------------------------------ mesure
const ray = new THREE.Raycaster();
function pointSous(ev) {
  const r = canvas.getBoundingClientRect();
  const v = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(v, camera);
  const meshes = [...objets.values()].filter((o) => o.grp.visible).map((o) => o.mesh);
  return ray.intersectObjects(meshes, false).filter((h) => !S.coupe.on || planCoupe.distanceToPoint(h.point) >= -1e-3)[0];
}
function aimanter(hit) {
  const p = hit.point.clone();
  const geo = hit.object.geometry, pos = geo.attributes.position, m = hit.object.matrixWorld;
  let best = null, bd = Infinity;
  for (const i of [hit.face.a, hit.face.b, hit.face.c]) {
    const v = new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(m);
    const d = v.distanceTo(p); if (d < bd) { bd = d; best = v; }
  }
  return bd < Math.max(1.0, boiteModele.getSize(new THREE.Vector3()).length() * 0.012) ? best : p;
}
function majMesure() {
  vider(mesureGrp);
  const col = css("--mesure");
  for (const p of S.points) {
    const s = new THREE.Mesh(new THREE.SphereGeometry(0.9, 16, 12), new THREE.MeshBasicMaterial({ color: col, depthTest: false }));
    s.position.copy(p); s.renderOrder = 11; mesureGrp.add(s);
  }
  if (S.points.length === 2) {
    const [a, b] = S.points;
    const g = new THREE.BufferGeometry().setFromPoints([a, b]);
    const l = new THREE.Line(g, new THREE.LineBasicMaterial({ color: col, depthTest: false })); l.renderOrder = 11; mesureGrp.add(l);
    const d = b.clone().sub(a);
    const txt = `${a.distanceTo(b).toFixed(2)} mm\nΔx ${d.x.toFixed(2)}  Δy ${d.y.toFixed(2)}  Δz ${d.z.toFixed(2)}`;
    const lab = texteLabel("mesure-label", txt); lab.position.copy(a).add(b).multiplyScalar(0.5); mesureGrp.add(lab);
    $("#mesure-res").textContent = txt;
  } else $("#mesure-res").textContent = S.points.length ? t("measure.second") : "";
}

let downPos = null;
canvas.addEventListener("pointerdown", (e) => { downPos = [e.clientX, e.clientY]; });
canvas.addEventListener("pointerup", (e) => {
  if (!downPos || Math.hypot(e.clientX - downPos[0], e.clientY - downPos[1]) > 4) return;
  const hit = pointSous(e);
  if (S.mesure) {
    if (!hit) return;
    if (S.points.length >= 2) S.points = [];
    S.points.push(aimanter(hit)); majMesure();
  } else {
    S.selection = hit ? hit.object.userData.nom : null;
    appliquerVisibilite(); rendrePieces();
  }
});

// ------------------------------------------------------------------ panneaux
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]); }
function fmt(n, d = 1) { return Number(n).toLocaleString(langue() === "en" ? "en-US" : "fr-FR", { maximumFractionDigits: d }); }

function isolerPiece(nom) {
  const e = S.etapes[S.courante]; if (!e) return;
  const autres = e.pieces.map((p) => p.nom).filter((n) => n !== nom);
  const dejaIsole = !S.cachees.has(nom) && autres.every((n) => S.cachees.has(n));
  S.cachees.clear();
  if (!dejaIsole) for (const n of autres) S.cachees.add(n);
  appliquerVisibilite(); rendrePieces();
}

function rendrePieces() {
  const e = S.etapes[S.courante]; const div = $("#pieces");
  if (!e) { div.innerHTML = `<div class="vide">${esc(t("parts.waiting"))}</div>`; $("#piece-dims").hidden = true; return; }
  const stats = Object.fromEntries((S.stats?.pieces || []).map((x) => [x.nom, x]));
  div.innerHTML = "";
  const faits = new Set(), lignes = [];
  for (const p of e.pieces) {
    if (!p.groupe) { lignes.push(p); continue; }
    if (faits.has(p.groupe)) continue;
    faits.add(p.groupe);
    lignes.push({ entete: p.groupe }, ...e.pieces.filter((q) => q.groupe === p.groupe));
  }
  for (const p of lignes) {
    if (p.entete) {
      const membres = e.pieces.filter((q) => q.groupe === p.entete).map((q) => q.nom);
      const toutCache = membres.every((n) => S.cachees.has(n));
      const row = document.createElement("div");
      row.className = "piece groupe" + (toutCache ? " cache" : "");
      row.innerHTML = `<div class="pastille-c groupe-c">▾</div><div>${esc(p.entete)}<span class="tag">${esc(t("parts.group", { n: membres.length }))}</span></div>
        <div class="infos"></div><div class="oeil" title="${esc(t("parts.toggle_group"))}">${toutCache ? "◌" : "◉"}</div>`;
      row.querySelector(".oeil").addEventListener("click", (ev) => {
        ev.stopPropagation();
        for (const n of membres) toutCache ? S.cachees.delete(n) : S.cachees.add(n);
        appliquerVisibilite(); rendrePieces();
      });
      div.appendChild(row);
      continue;
    }
    const coul = couleursPerso[`${S.modele}/${p.nom}`] || p.couleur;
    const st = stats[p.nom];
    const row = document.createElement("div");
    row.className = "piece" + (p.groupe ? " membre" : "") + (S.selection === p.nom ? " sel" : "") + (S.cachees.has(p.nom) ? " cache" : "");
    row.innerHTML = `<div class="pastille-c" style="background:${coul}"><input type="color" value="${coul}"></div>
      <div>${esc(p.nom)}${p.fantome ? `<span class="tag">${esc(t("parts.ref"))}</span>` : ""}</div>
      <div class="infos">${st ? `${fmt(st.masse_g)} g` : p.fantome ? "" : `${fmt(p.volume / 1000, 2)} cm³`}</div>
      <div class="isoler" title="${esc(t("parts.isolate"))}">◎</div>
      <div class="oeil" title="${esc(t("parts.toggle"))}">${S.cachees.has(p.nom) ? "◌" : "◉"}</div>`;
    row.querySelector("input").addEventListener("input", (ev) => {
      couleursPerso[`${S.modele}/${p.nom}`] = ev.target.value;
      try { localStorage.setItem("strata-couleurs", JSON.stringify(couleursPerso)); } catch {}
      const o = objets.get(p.nom); if (o) { o.mesh.material.color.set(ev.target.value); o.fil.material.color.set(ev.target.value); }
      row.querySelector(".pastille-c").style.background = ev.target.value;
    });
    row.querySelector(".isoler").addEventListener("click", (ev) => { ev.stopPropagation(); isolerPiece(p.nom); });
    row.querySelector(".oeil").addEventListener("click", (ev) => {
      ev.stopPropagation(); S.cachees.has(p.nom) ? S.cachees.delete(p.nom) : S.cachees.add(p.nom);
      appliquerVisibilite(); rendrePieces();
    });
    row.addEventListener("click", (ev) => {
      if (ev.target.tagName === "INPUT") return;
      S.selection = S.selection === p.nom ? null : p.nom;
      appliquerVisibilite(); rendrePieces();
    });
    div.appendChild(row);
  }
  const selPiece = S.selection && e.pieces.find((p) => p.nom === S.selection);
  const dimsBox = $("#piece-dims");
  if (selPiece?.bbox) {
    const b = selPiece.bbox;
    dimsBox.hidden = false;
    dimsBox.innerHTML = `<span>${esc(selPiece.nom)}</span><span>${fmt(b[3] - b[0])} × ${fmt(b[4] - b[1])} × ${fmt(b[5] - b[2])} mm</span>`;
  } else dimsBox.hidden = true;
  $("#total").innerHTML = S.stats ? `<span>${esc(t("parts.total"))}</span><span>${fmt(S.stats.masse_totale_g)} g</span>` : "";
}

let envoiTimer = null, enAttente = {};
function rendreParams() {
  const div = $("#params"); div.innerHTML = "";
  if (!S.spec?.params?.length) { div.innerHTML = `<div class="vide">${esc(t("params.empty"))}</div>`; return; }
  let groupe = null;
  for (const p of S.spec.params) {
    if (p.groupe !== groupe) { groupe = p.groupe; const g = document.createElement("div"); g.className = "groupe-p"; g.textContent = groupe; div.appendChild(g); }
    const v = S.valeurs[p.nom] ?? p.defaut;
    const el = document.createElement("div"); el.className = "param";
    if (p.type === "bool") {
      el.innerHTML = `<div class="ligne"><label>${esc(p.label)}</label><div class="bascule ${v ? "on" : ""}"></div></div>`;
      el.querySelector(".bascule").addEventListener("click", (ev) => { ev.target.classList.toggle("on"); changer(p.nom, ev.target.classList.contains("on")); });
    } else {
      const min = p.min ?? 0, max = p.max ?? Math.max(100, v * 2), pas = p.pas ?? 0.1;
      el.innerHTML = `<div class="ligne"><label>${esc(p.label)}</label><span><input type="number" value="${v}" step="${pas}" min="${min}" max="${max}"><span class="unite">${esc(p.unite)}</span></span></div>
        <input type="range" value="${v}" step="${pas}" min="${min}" max="${max}">`;
      const [num, rng] = el.querySelectorAll("input");
      rng.addEventListener("input", () => { num.value = rng.value; changer(p.nom, +rng.value); });
      num.addEventListener("change", () => { rng.value = num.value; changer(p.nom, +num.value); });
    }
    div.appendChild(el);
  }
}
function changer(nom, val) {
  S.valeurs[nom] = val; enAttente[nom] = val;
  clearTimeout(envoiTimer);
  envoiTimer = setTimeout(() => {
    const defauts = Object.fromEntries((S.spec?.params || []).map((p) => [p.nom, p.defaut]));
    const valeurs = Object.fromEntries(Object.entries(S.valeurs).filter(([k, v]) => k in defauts && v !== defauts[k]));
    if (envoyer({ type: "valeurs", valeurs })) enAttente = {};
  }, 350);
}

// ---- Barre d'étapes + lecture animée
let lectureTimer = null;
function arreterLecture() {
  if (!lectureTimer) return;
  clearInterval(lectureTimer); lectureTimer = null;
  $("#b-play").textContent = "▶";
  $("#b-play").title = t("steps.play");
}
$("#b-play").addEventListener("click", () => {
  if (lectureTimer) return arreterLecture();
  if (S.etapes.length < 2) return;
  S.live = false; majLive();
  let idx = S.courante >= S.etapes.length - 1 ? 0 : S.courante;
  afficherEtape(idx);
  $("#b-play").textContent = "⏸";
  $("#b-play").title = t("steps.pause");
  lectureTimer = setInterval(() => {
    idx++;
    if (idx >= S.etapes.length) return arreterLecture();
    afficherEtape(idx);
  }, 850);
});

function rendreEtapes() {
  const div = $("#liste-etapes");
  if (div.children.length > S.etapes.length) div.innerHTML = "";
  S.etapes.forEach((e, i) => {
    let el = div.children[i];
    if (!el) {
      el = document.createElement("div"); el.className = "etape nouvelle";
      el.innerHTML = `<b>${String(i + 1).padStart(2, "0")}</b>${esc(e.label)}`;
      el.addEventListener("click", () => { arreterLecture(); S.live = false; majLive(); afficherEtape(i); });
      div.appendChild(el);
    }
    el.classList.toggle("active", i === S.courante);
  });
  $("#etapes-compteur").textContent = S.etapes.length ? `${S.courante + 1}/${S.etapes.length}` : "";
  div.children[S.courante]?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
function majLive() { $("#live").classList.toggle("on", S.live); }

function rendreAlertes() {
  const div = $("#alertes");
  if (!S.alertes.length) { div.innerHTML = `<div class="vide">${esc(t("alerts.none"))}</div>`; return; }
  div.innerHTML = "";
  const ordre = { erreur: 0, attention: 1, info: 2 };
  for (const a of [...S.alertes].sort((x, y) => ordre[x.niveau] - ordre[y.niveau])) {
    const el = document.createElement("div"); el.className = `alerte ${a.niveau}`; el.textContent = a.texte;
    const cibles = a.pieces || (a.piece ? [a.piece] : []);
    if (cibles.length) el.addEventListener("click", () => { S.selection = cibles[0]; appliquerVisibilite(); rendrePieces(); });
    div.appendChild(el);
  }
}

// texte : fonction, pour pouvoir le réécrire quand la langue change
let statutTexte = () => t("status.connecting");
function statut(classe, texte) { statutTexte = texte; $("#statut").className = "pastille " + classe; $("#statut").title = ""; majStatut(); }
function majStatut() { $("#statut span").textContent = statutTexte(); }
function toast(html, ms = 4000, actions = []) {
  const el = $("#toast"); el.innerHTML = html; el.style.display = "block";
  if (actions.length) {
    const l = document.createElement("div"); l.className = "toast-actions";
    for (const [lib, action] of actions) {
      const bt = document.createElement("button"); bt.className = "btn"; bt.type = "button"; bt.textContent = lib;
      bt.addEventListener("click", () => { el.style.display = "none"; action(); });
      l.append(bt);
    }
    el.append(l);
  }
  clearTimeout(el._t); el._t = setTimeout(() => (el.style.display = "none"), ms);
}
function erreur(msg) {
  const e = $("#erreur");
  if (!msg) { e.style.display = "none"; return; }
  $("#erreur-titre").textContent = (msg.ligne ? `L${msg.ligne} · ` : "") + msg.message;
  $("#erreur-texte").textContent = msg.traceback || ""; e.style.display = "block";
}

// ------------------------------------------------------------------ WebSocket
let ws = null;
function envoyer(o) { if (ws?.readyState !== 1) return false; ws.send(JSON.stringify(o)); return true; }
function connecter() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => statut("ok", () => t("status.connected"));
  ws.onclose = () => { statut("erreur", () => t("status.disconnected")); setTimeout(connecter, 1500); };
  ws.onmessage = (ev) => recevoir(JSON.parse(ev.data));
}
function remplirModeles(liste, courant, titres) {
  if (titres) S.titres = { ...S.titres, ...titres };
  const sel = $("#choix-modele"); sel.innerHTML = "";
  for (const m of liste) {
    const o = document.createElement("option");
    o.value = m;
    o.textContent = S.titres[m] || m;
    o.selected = m === courant;
    sel.appendChild(o);
  }
}
function appliquerConfig(cfg) {
  S.config = cfg || {};
  construirePlateau(S.config.plateau);
  imp?.configurer(S.config);
  remplirFormReglages();
}

function recevoir(m) {
  demanderRendu();
  switch (m.event) {
    case "hello":
      appliquerConfig(m.config);
      remplirModeles(m.modeles, m.modele, m.titres);
      disc.vider();
      break;
    case "config":
      appliquerConfig(m.config);
      break;
    case "modeles":
      remplirModeles(m.modeles, m.modele, m.titres);
      break;
    case "start":
      arreterLecture();
      if (m.modele !== S.modele) { S.dejaCadre = false; S.cachees.clear(); S.selection = null; }
      S.modele = m.modele; S.enCours = true; S.courante = -1; S.depuisCache = !!m.cache;
      S.etapes = []; S.alertes = []; S.stats = null; $("#liste-etapes").innerHTML = "";
      remplirModeles(m.modeles, m.modele, m.titres); erreur(null);
      statut("encours", () => t("status.building")); $("#chargement").style.width = "30%";
      break;
    case "spec":
      S.spec = m; S.valeurs = { ...m.valeurs, ...enAttente };
      $("#titre").textContent = m.titre; $("#desc").textContent = m.description || "";
      if (!document.activeElement?.closest?.("#params")) rendreParams();
      break;
    case "step": {
      const avant = new Map((S.etapes[S.etapes.length - 1]?.pieces || []).map((p) => [p.nom, p]));
      m.pieces = m.pieces.filter((p) => !p.meme || (p.maillage = avant.get(p.nom)?.maillage));
      S.etapes.push(m);
      statut("encours", () => t("status.step", { n: m.index + 1, label: m.label }));
      $("#chargement").style.width = `${Math.min(90, 30 + S.etapes.length * 8)}%`;
      if (!S.depuisCache && (S.live || S.courante < 0 || S.courante >= S.etapes.length - 1)) afficherEtape(S.etapes.length - 1);
      else rendreEtapes();
      break;
    }
    case "done": {
      S.enCours = false; S.alertes = m.alertes || []; S.stats = m.stats;
      const nErr = S.alertes.filter((a) => a.niveau === "erreur").length;
      const cache = S.depuisCache;
      statut(nErr ? "erreur" : "ok", () => {
        const duree = cache ? t("status.cached") : `${m.duree} s`;
        $("#statut").title = `${m.duree} s`;
        return nErr ? `${t("status.issues", { n: nErr })} · ${duree}` : `${t("status.ready")} · ${t("status.steps", { n: m.etapes })} · ${duree}`;
      });
      $("#chargement").style.width = "100%"; setTimeout(() => ($("#chargement").style.width = "0"), 400);
      if (S.live || S.depuisCache) afficherEtape(S.etapes.length - 1);
      rendreAlertes(); rendrePieces(); imp.modeleModifie();
      break;
    }
    case "error":
      S.enCours = false; statut("erreur", () => t("status.error")); erreur(m); $("#chargement").style.width = "0";
      break;
    case "log": console.log("[model]", m.texte); break;
    case "vue": appliquerOptions(m.options || {}); break;
    case "decoupe_debut": case "decoupe_etape": case "impression": imp.recevoir(m); break;
    case "claude": messageClaude(m.texte, m.niveau); disc.annonce(m.texte, m.niveau); break;
    case "claude_etat": case "claude_init": case "claude_moi": case "claude_texte": case "claude_outil":
    case "claude_resultat": case "claude_fin": case "claude_erreur": case "claude_info": case "claude_nouveau":
      disc.recevoir(m); break;
    case "capture": capturer(m.id, m.options || {}); break;
    case "recherche": trouver.afficher(m); trouver.ouvrir(true); break;
    case "recuperation": trouver.progression(m); break;
  }
}

// ------------------------------------------------------------------ commandes & menus
function bascule(id, cle, apres) {
  const el = $(id);
  el.addEventListener("click", () => { S[cle] = !S[cle]; el.classList.toggle("on", S[cle]); apres?.(); });
}
bascule("#t-cotes", "cotes", appliquerVisibilite);
bascule("#t-aretes", "aretes", appliquerVisibilite);
bascule("#t-fil", "fil", appliquerVisibilite);
bascule("#t-noms", "noms", appliquerVisibilite);
bascule("#t-plateau", "plateau", appliquerVisibilite);
bascule("#t-mesure", "mesure", () => { S.points = []; majMesure(); canvas.style.cursor = S.mesure ? "crosshair" : ""; });
$("#t-coupe").addEventListener("click", (e) => { S.coupe.on = !S.coupe.on; e.target.classList.toggle("on", S.coupe.on); majCoupe(); });
$("#axe-coupe").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "inverser") S.coupe.inverse = !S.coupe.inverse;
  else { S.coupe.axe = b.dataset.axe; document.querySelectorAll("#axe-coupe [data-axe]").forEach((x) => x.classList.toggle("actif", x === b)); }
  if (!S.coupe.on) { S.coupe.on = true; $("#t-coupe").classList.add("on"); }
  majCoupe();
});
$("#pos-coupe").addEventListener("input", (e) => { S.coupe.pos = +e.target.value; majCoupe(); });
$("#eclate").addEventListener("input", (e) => { S.eclate = +e.target.value; $("#eclate-v").textContent = `${Math.round(S.eclate * 100)} %`; });
$("#eclate").addEventListener("change", () => cadrer());
$("#transp").addEventListener("input", (e) => { S.transp = +e.target.value; appliquerVisibilite(); });
$("#live").addEventListener("click", () => { arreterLecture(); S.live = !S.live; majLive(); if (S.live) afficherEtape(S.etapes.length - 1); });
$("#choix-modele").addEventListener("change", (e) => envoyer({ type: "modele", nom: e.target.value }));
$("#b-reset").addEventListener("click", () => envoyer({ type: "reinitialiser" }));
document.querySelectorAll("[data-vue]").forEach((b) => b.addEventListener("click", () => cadrer(b.dataset.vue)));

async function appel(url, attente) {
  toast(attente, 60000);
  try {
    const r = await (await fetch(url, { method: "POST" })).json();
    if (!r.ok) toast(`<b style="color:var(--erreur)">${esc(t("msg.error"))}</b><br><span class="mono">${esc((r.erreur || "").slice(-400))}</span>`, 8000);
    return r;
  } catch { toast(t("msg.unreachable")); }
}
const ouvrirDossier = (quoi = "exports") =>
  fetch("/api/dossier", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ quoi }) });
async function exporter() {
  const r = await appel("/api/export", "Export…");
  if (r?.ok) {
    const n = r.fichiers.filter((f) => !f.startsWith("STEP non")).length;
    toast(`<span class="mono">${esc(r.dossier)}</span><br>${esc(t("msg.files", { n }))}`,
      8000, [[t("menu.open_exports"), () => ouvrirDossier("exports")]]);
  }
}
$("#b-orca").addEventListener("click", async () => {
  const r = await appel("/api/orca", "Orca Slicer…");
  if (r?.orca) toast("Orca Slicer ✔", 4000);
});

async function imageVers(action) {
  const { data } = await imageVue();
  try {
    const r = await (await fetch("/api/image", { method: "POST", headers: HDR, body: JSON.stringify({ action, data }) })).json();
    if (!r.ok) throw new Error(r.erreur || "refused");
    if (action === "copier") toast(t("msg.copied"), 4000);
    else toast(`<span class="mono">captures/${esc(r.nom)}</span>`, 8000, [[t("menu.open_captures"), () => ouvrirDossier("captures")]]);
  } catch (e) {
    if (action === "copier") {
      try { await navigator.clipboard.write([new ClipboardItem({ "image/png": await (await fetch(data)).blob() })]); toast(t("msg.copied")); return; } catch {}
    }
    toast(`<b style="color:var(--erreur)">${esc(t("msg.error"))}</b> : ${esc(e.message)}`, 6000);
  }
}

const ICONES = {
  fichiers: '<path d="M10 2.5l6.5 3.7v7.6L10 17.5l-6.5-3.7V6.2z"/><path d="M3.5 6.2L10 10l6.5-3.8M10 10v7.5"/>',
  dossier: '<path d="M2.5 5.5a1 1 0 0 1 1-1h4l1.5 2h7.5a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-13a1 1 0 0 1-1-1z"/>',
  photo: '<path d="M2.5 7a1 1 0 0 1 1-1h2.5l1.5-2h5l1.5 2h2.5a1 1 0 0 1 1 1v8.5a1 1 0 0 1-1 1h-13a1 1 0 0 1-1-1z"/><circle cx="10" cy="11" r="3"/>',
  copier: '<rect x="6.5" y="6.5" width="10" height="10" rx="1.5"/><path d="M3.5 13V4.5a1 1 0 0 1 1-1H13"/>',
  code: '<path d="M7 5.5L2.5 10 7 14.5M13 5.5l4.5 4.5-4.5 4.5"/>',
  refaire: '<path d="M16.5 10a6.5 6.5 0 1 1-1.9-4.6"/><path d="M16.5 3v3.5H13"/>',
  defaut: '<path d="M3.5 10a6.5 6.5 0 1 0 1.9-4.6"/><path d="M3.5 3v3.5H7"/>',
};
let menuOuvert = null;
function fermerMenuEntete() {
  if (!menuOuvert) return;
  menuOuvert.menu.remove(); menuOuvert.bouton.classList.remove("ouvert"); menuOuvert.bouton.setAttribute("aria-expanded", "false");
  menuOuvert = null;
}
function menuEntete(bouton, entrees) {
  bouton.setAttribute("aria-expanded", "false");
  bouton.addEventListener("click", (e) => {
    e.stopPropagation();
    if (menuOuvert?.bouton === bouton) return fermerMenuEntete();
    fermerMenuEntete();
    const menu = document.createElement("div"); menu.className = "menu-ctx menu-deroulant"; menu.setAttribute("role", "menu");
    for (const x of typeof entrees === "function" ? entrees() : entrees) {
      if (x === "-") { menu.append(Object.assign(document.createElement("div"), { className: "menu-sep" })); continue; }
      if (x.titre) { menu.append(Object.assign(document.createElement("div"), { className: "menu-titre", textContent: x.titre })); continue; }
      const [icone, lib, action] = x;
      const b = document.createElement("button"); b.type = "button"; b.setAttribute("role", "menuitem");
      b.innerHTML = `<svg viewBox="0 0 20 20">${ICONES[icone]}</svg><span>${esc(lib)}</span>`;
      b.addEventListener("click", () => { fermerMenuEntete(); action(); });
      menu.append(b);
    }
    document.body.append(menu);
    const r = bouton.getBoundingClientRect(), mm = menu.getBoundingClientRect();
    menu.style.top = `${r.bottom + 6}px`;
    menu.style.left = `${Math.max(6, Math.min(r.left, innerWidth - mm.width - 6))}px`;
    bouton.classList.add("ouvert"); bouton.setAttribute("aria-expanded", "true");
    menuOuvert = { bouton, menu };
    menu.querySelector("button")?.focus({ preventScroll: true });
  });
}
addEventListener("pointerdown", (e) => { if (menuOuvert && !menuOuvert.menu.contains(e.target) && !menuOuvert.bouton.contains(e.target)) fermerMenuEntete(); }, true);
addEventListener("blur", fermerMenuEntete);
addEventListener("resize", fermerMenuEntete);
menuEntete($("#b-menu-export"), () => [
  { titre: t("menu.print_files") },
  ["fichiers", t("menu.export_all"), exporter],
  ["dossier", t("menu.open_exports"), () => ouvrirDossier("exports")],
  "-",
  { titre: t("menu.viewport_img") },
  ["photo", t("menu.save_png"), () => imageVers("enregistrer")],
  ["copier", t("menu.copy_img"), () => imageVers("copier")],
  ["dossier", t("menu.open_captures"), () => ouvrirDossier("captures")],
]);
menuEntete($("#b-menu-modele"), () => [
  { titre: S.modele ? `models/${S.modele}.py` : "Model" },
  ["code", t("menu.open_code"), async () => {
    const r = await (await fetch("/api/code", { method: "POST" })).json().catch(() => ({}));
    toast(r.ok ? `${esc(r.editeur)}…` : `<b style="color:var(--erreur)">${esc(t("msg.error"))}</b> : ${esc(r.erreur || "")}`, 4000);
  }],
  ["refaire", t("menu.rebuild"), () => fetch("/api/reconstruire", { method: "POST" })],
  ["defaut", t("menu.reset_params"), () => envoyer({ type: "reinitialiser" })],
  "-",
  ["dossier", t("menu.open_models"), () => ouvrirDossier("modeles")],
]);

// ------------------------------------------------------------------ Réglages, Thèmes & Langue
const PRESETS_IMP = {
  generic220: { imprimante: "Generic FDM 220", modele_imprimante: "generique", plateau: [220, 220, 250], buse: 0.4 },
  d12: { imprimante: "Wanhao D12 230 PRO", modele_imprimante: "d12", plateau: [230, 230, 240], buse: 0.4 },
  bambu256: { imprimante: "Bambu A1 / P1S", modele_imprimante: "generique", plateau: [256, 256, 256], buse: 0.4 },
  prusa250: { imprimante: "Prusa MK4", modele_imprimante: "generique", plateau: [250, 210, 220], buse: 0.4 },
  voron300: { imprimante: "Voron 300", modele_imprimante: "generique", plateau: [300, 300, 300], buse: 0.4 },
};

function appliquerTheme(theme, accentPerso) {
  document.documentElement.dataset.theme = theme || "obsidian";
  if (accentPerso) document.documentElement.style.setProperty("--accent", accentPerso);
  else document.documentElement.style.removeProperty("--accent");
  for (const b of document.querySelectorAll("#choix-themes button")) b.classList.toggle("actif", b.dataset.themeVal === (theme || "obsidian"));
  $("#cfg-accent").value = css("--accent") || "#3fd0ff";
  construirePlateau();
  demanderRendu();
}
function initApparence() {
  let th = "obsidian", acc = "";
  try { th = localStorage.getItem("strata-theme") || "obsidian"; acc = localStorage.getItem("strata-accent") || ""; } catch {}
  appliquerTheme(th, acc);
  appliquerLangue(langue());
  for (const b of document.querySelectorAll("#cfg-lang button")) b.classList.toggle("actif", b.dataset.lang === langue());
}
function remplirFormReglages() {
  const c = S.config || {};
  const pl = c.plateau || [230, 230, 240];
  $("#cfg-imprimante").value = c.imprimante || "Generic FDM 230";
  $("#cfg-chassis").value = c.modele_imprimante || "generique";
  $("#cfg-bx").value = pl[0]; $("#cfg-by").value = pl[1]; $("#cfg-bz").value = pl[2];
  $("#cfg-buse").value = c.buse ?? 0.4;
  $("#cfg-filament").value = c.filament || "PLA";
  $("#cfg-orca").value = c.orca || "";
  $("#cfg-preset-rapide").value = "";
}
function ouvrirReglages(oui = $("#reglages").hidden) {
  $("#reglages").hidden = !oui;
  if (oui) remplirFormReglages();
}
$("#b-reglages").addEventListener("click", () => ouvrirReglages());
$("#b-editer-imp").addEventListener("click", () => ouvrirReglages(true));
$("#b-reglages-fermer").addEventListener("click", () => ouvrirReglages(false));
$("#reglages").addEventListener("pointerdown", (e) => { if (e.target === $("#reglages")) ouvrirReglages(false); });

for (const b of document.querySelectorAll("#choix-themes button")) {
  b.addEventListener("click", () => {
    const val = b.dataset.themeVal;
    try { localStorage.setItem("strata-theme", val); localStorage.removeItem("strata-accent"); } catch {}
    appliquerTheme(val, "");
  });
}
$("#cfg-accent").addEventListener("input", (e) => {
  try { localStorage.setItem("strata-accent", e.target.value); } catch {}
  appliquerTheme(document.documentElement.dataset.theme, e.target.value);
});
$("#cfg-accent-reset").addEventListener("click", () => {
  try { localStorage.removeItem("strata-accent"); } catch {}
  appliquerTheme(document.documentElement.dataset.theme, "");
});
for (const b of document.querySelectorAll("#cfg-lang button")) {
  b.addEventListener("click", () => {
    appliquerLangue(b.dataset.lang);
    for (const x of document.querySelectorAll("#cfg-lang button")) x.classList.toggle("actif", x === b);
    majStatut(); majTitresPanneaux(); construirePlateau(); rendrePieces(); rendreParams(); rendreAlertes(); imp?.rafraichirTextes();
  });
}
$("#cfg-preset-rapide").addEventListener("change", (e) => {
  const pr = PRESETS_IMP[e.target.value]; if (!pr) return;
  $("#cfg-imprimante").value = pr.imprimante;
  $("#cfg-chassis").value = pr.modele_imprimante;
  [$("#cfg-bx").value, $("#cfg-by").value, $("#cfg-bz").value] = pr.plateau;
  $("#cfg-buse").value = pr.buse;
});
$("#b-cfg-sauver").addEventListener("click", async () => {
  const payload = {
    imprimante: $("#cfg-imprimante").value.trim(),
    modele_imprimante: $("#cfg-chassis").value,
    plateau: [+$("#cfg-bx").value || 230, +$("#cfg-by").value || 230, +$("#cfg-bz").value || 240],
    buse: +$("#cfg-buse").value || 0.4,
    filament: $("#cfg-filament").value,
    orca: $("#cfg-orca").value.trim(),
  };
  try {
    const r = await (await fetch("/api/config", { method: "POST", headers: HDR, body: JSON.stringify(payload) })).json();
    if (r.ok) { appliquerConfig(r.config); ouvrirReglages(false); toast(t("settings.saved"), 3500); }
  } catch { toast(t("msg.unreachable")); }
});

// ------------------------------------------------------------------ trouver / importer un modèle
const trouver = (() => {
  const boite = $("#trouver"), grille = $("#trouver-resultats"), etatEl = $("#trouver-etat");
  let occupe = false;
  const json = (url, corps) => fetch(url, corps === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) }).then((r) => r.json());
  const mo = (o) => (o >= 1e6 ? `${(o / 1e6).toFixed(o >= 1e7 ? 0 : 1)} MB` : `${Math.max(1, Math.round(o / 1e3))} KB`);
  const nombre = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 1e4 ? 0 : 1)}k` : `${n}`);
  function licence(txt) {
    if (!/creative commons/i.test(txt || "")) return txt || "";
    const m = [[/attribution/i, "BY"], [/noncommercial/i, "NC"], [/no ?deriv/i, "ND"], [/share ?alike/i, "SA"]];
    return /public domain|cc0/i.test(txt) ? "CC0" : "CC " + m.filter(([r]) => r.test(txt)).map(([, c]) => c).join("-");
  }
  function dire(texte, classe = "") { etatEl.hidden = !texte; etatEl.className = "trouver-etat " + classe; etatEl.textContent = texte || ""; }
  function ouvrir(oui = boite.hidden) { boite.hidden = !oui; if (oui) { $("#trouver-texte").focus({ preventScroll: true }); majDl(); } }
  const lien = (url) => json("/api/lien", { url });
  function afficher(r) {
    $("#trouver-texte").value = r.texte || "";
    grille.innerHTML = "";
    if (r.erreurs?.length) dire(r.erreurs.join(" · "), "erreur");
    else if (r.texte && !r.resultats.length) dire(t("find.none", { q: r.texte }));
    else dire(r.texte ? t("find.count", { n: r.resultats.length }) : "");
    for (const x of r.resultats || []) {
      const c = document.createElement("article"); c.className = "carte-modele";
      c.innerHTML = `<button type="button" class="vignette">${x.image ? `<img loading="lazy" alt="" src="${esc(x.image)}">` : ""}</button>
        <div class="carte-corps"><h4 title="${esc(x.titre)}">${esc(x.titre)}</h4>
          <div class="carte-meta">${x.auteur ? `${esc(x.auteur)} · ` : ""}<span class="source">Printables</span></div>
          <div class="carte-chiffres"><span>♥ ${nombre(x.aime)}</span><span>⤓ ${nombre(x.telechargements)}</span><span>${x.fichiers} · ${mo(x.taille)}</span></div>
          <div class="carte-licence" title="${esc(x.licence)}">${esc(licence(x.licence))}</div></div>
        <div class="carte-actions"><span class="prix">${x.prix ? `${x.prix.toFixed(2)} €` : esc(t("find.free"))}</span>
          <button type="button" class="btn" data-voir>↗</button><button type="button" class="btn principal" data-recuperer>Import</button></div>`;
      c.querySelector(".vignette").addEventListener("click", () => lien(x.lien));
      c.querySelector("[data-voir]").addEventListener("click", () => lien(x.lien));
      c.querySelector("[data-recuperer]").addEventListener("click", (e) => travail(e.currentTarget, "/api/recuperer", { source: x.source, id: x.id }));
      grille.append(c);
    }
    const l = $("#trouver-liens"); l.innerHTML = "";
    for (const s of r.liens || []) {
      const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = `${s.site} ↗`;
      b.addEventListener("click", () => lien(s.url)); l.append(b);
    }
    if (r.telechargements) afficherDl(r.telechargements);
  }
  async function chercher(texte) {
    texte = texte.trim(); if (!texte) return;
    dire(t("find.searching", { q: texte }), "encours"); grille.innerHTML = "";
    try { afficher(await json("/api/recherche", { texte })); } catch { dire(t("msg.unreachable"), "erreur"); }
  }
  function afficherDl(liste) {
    const d = $("#trouver-dl"); d.innerHTML = "";
    if (!liste.length) { d.innerHTML = `<p class="aide">—</p>`; return; }
    for (const f of liste) {
      const l = document.createElement("div"); l.className = "ligne-dl";
      l.innerHTML = `<span class="nom" title="${esc(f.chemin)}">${esc(f.nom)}</span><small>${f.fichiers} · ${esc(f.date)}</small><button type="button" class="btn">${esc(t("find.import"))}</button>`;
      l.querySelector("button").addEventListener("click", (e) => travail(e.currentTarget, "/api/importer", { chemin: f.chemin }));
      d.append(l);
    }
  }
  async function majDl() { try { afficherDl((await json("/api/telechargements")).telechargements || []); } catch {} }
  async function travail(bouton, url, corps, options) {
    if (occupe) return;
    occupe = true; boite.classList.add("occupe"); bouton?.classList.add("encours");
    try {
      const r = await (options ? fetch(url, options).then((x) => x.json()) : json(url, corps));
      if (!r.ok) throw new Error(r.erreur || "error");
      ouvrir(false);
      toast(`<b>${esc(r.fiche.titre)}</b> (models/${esc(r.modele)}.py)`, 7000);
    } catch (e) { dire(`${t("msg.error")} : ${e.message}`, "erreur"); }
    finally { occupe = false; boite.classList.remove("occupe"); bouton?.classList.remove("encours"); }
  }
  function envoyerFichier(f) {
    if (!/\.(stl|3mf|obj|zip)$/i.test(f.name)) return toast("STL, 3MF, OBJ, ZIP", 5000);
    toast(`Import <span class="mono">${esc(f.name)}</span>…`, 60000);
    travail(null, "/api/importer-fichier", null, {
      method: "POST", body: f,
      headers: { "X-STRATA": "1", "X-Nom": encodeURIComponent(f.name), "Content-Type": "application/octet-stream" },
    });
  }
  function progression(m) {
    if (m.fin && m.ok && !boite.hidden) { ouvrir(false); toast(`${esc(m.texte)} ✔`, 5000); return; }
    if (!boite.hidden) dire(m.texte, m.fin ? (m.ok ? "ok" : "erreur") : "encours");
    else toast(m.fin && !m.ok ? `<b style="color:var(--erreur)">${esc(m.texte)}</b>` : esc(m.texte), m.fin ? 5000 : 60000);
  }
  $("#b-trouver").addEventListener("click", () => ouvrir());
  $("#b-trouver-fermer").addEventListener("click", () => ouvrir(false));
  boite.addEventListener("pointerdown", (e) => { if (e.target === boite) ouvrir(false); });
  $("#trouver-form").addEventListener("submit", (e) => { e.preventDefault(); chercher($("#trouver-texte").value); });
  $("#b-trouver-actualiser").addEventListener("click", majDl);
  $("#b-trouver-fichier").addEventListener("click", () => $("#trouver-fichier").click());
  $("#trouver-fichier").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) envoyerFichier(f); });
  let profondeur = 0;
  const avecFichier = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  addEventListener("dragenter", (e) => { if (!avecFichier(e)) return; e.preventDefault(); profondeur++; $("#depot").hidden = false; });
  addEventListener("dragover", (e) => { if (avecFichier(e)) e.preventDefault(); });
  addEventListener("dragleave", (e) => { if (!avecFichier(e)) return; if (--profondeur <= 0) { profondeur = 0; $("#depot").hidden = true; } });
  addEventListener("drop", (e) => {
    if (!avecFichier(e)) return;
    e.preventDefault(); profondeur = 0; $("#depot").hidden = true;
    const f = e.dataTransfer.files[0]; if (f) envoyerFichier(f);
  });
  return { ouvrir, afficher, progression, estOuvert: () => !boite.hidden };
})();

function aide(oui = $("#aide").hidden) { $("#aide").hidden = !oui; if (oui) $("#b-aide-fermer").focus({ preventScroll: true }); }
$("#b-aide").addEventListener("click", () => aide());
$("#b-aide-fermer").addEventListener("click", () => aide(false));
$("#aide").addEventListener("pointerdown", (e) => { if (e.target === $("#aide")) aide(false); });

addEventListener("keydown", (e) => {
  if (e.key === "Escape" && (menuOuvert || !$("#aide").hidden || !$("#reglages").hidden || trouver.estOuvert())) {
    e.preventDefault(); fermerMenuEntete(); aide(false); ouvrirReglages(false); trouver.ouvrir(false); return;
  }
  if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName) || e.target.closest?.(".menu-deroulant")) return;
  if (e.key === "?") { e.preventDefault(); return aide(); }
  if (trouver.estOuvert() || !$("#reglages").hidden) return;
  if ((e.key === "t" || e.key === "T") && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); return trouver.ouvrir(true); }
  if (e.target.closest?.("#discussion")) return;
  if (e.key === "[" || e.key === "]") { e.preventDefault(); return basculerPanneau(e.key === "[" ? "gauche" : "droite"); }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === "p") return changerMode(S.mode === "modele" ? "impression" : "modele");
  if (k === "d") return $("#b-discussion").click();
  if (S.mode === "impression") {
    const n = imp.I.couche, max = imp.I.gc?.nCouches || 1;
    if (k === "arrowup") imp.appliquer({ couche: Math.min(max, n + 1) });
    else if (k === "arrowdown") imp.appliquer({ couche: Math.max(1, n - 1) });
    else if (k === "home") imp.appliquer({ couche: 1 });
    else if (k === "end") imp.appliquer({ couche: max });
    else if (k === "f") imp.cadrer();
    return;
  }
  if (k === "arrowleft" && S.courante > 0) { arreterLecture(); S.live = false; majLive(); afficherEtape(S.courante - 1); }
  else if (k === "arrowright" && S.courante < S.etapes.length - 1) { arreterLecture(); afficherEtape(S.courante + 1); }
  else if (k === "e") { const r = $("#eclate"); r.value = S.eclate > 0.5 ? 0 : 1; r.dispatchEvent(new Event("input")); }
  else if (k === "c") $("#t-coupe").click();
  else if (k === "m") $("#t-mesure").click();
  else if (k === "w") $("#t-fil").click();
  else if (k === "f") cadrer();
  else if (["1", "2", "3", "4"].includes(k)) cadrer(["iso", "dessus", "face", "cote"][+k - 1]);
  else if (k === "escape") { S.points = []; majMesure(); S.selection = null; appliquerVisibilite(); rendrePieces(); }
});

// ------------------------------------------------------------------ pilotage CLI
function majBascule(id, v) { $(id).classList.toggle("on", !!v); }
function appliquerOptions(o, instantane = false) {
  if (o.mode) changerMode(o.mode);
  if (S.mode === "impression") { imp.appliquer(o); if (o.vue) imp.cadrer(); return; }
  if (o.etape != null) {
    const i = o.etape < 0 ? S.etapes.length + o.etape : o.etape - 1;
    if (S.etapes[i]) { S.live = i === S.etapes.length - 1; majLive(); afficherEtape(i); }
  }
  if (o.montrer === "tout") S.cachees.clear(); else for (const n of o.montrer || []) for (const x of piecesDe(n)) S.cachees.delete(x);
  for (const n of o.cacher || []) for (const x of piecesDe(n)) S.cachees.add(x);
  for (const k of ["cotes", "aretes", "noms", "plateau", "fil"]) if (o[k] != null) { S[k] = !!o[k]; majBascule(`#t-${k}`, S[k]); }
  if (o.transp != null) { S.transp = +o.transp; $("#transp").value = S.transp; }
  if (o.selection !== undefined) S.selection = o.selection;
  if (o.eclate != null) { S.eclate = +o.eclate; $("#eclate").value = S.eclate; $("#eclate-v").textContent = `${Math.round(S.eclate * 100)} %`; }
  if (o.coupe !== undefined) {
    S.coupe.on = !!o.coupe; majBascule("#t-coupe", S.coupe.on);
    if (o.coupe) { S.coupe.axe = o.coupe; document.querySelectorAll("#axe-coupe [data-axe]").forEach((x) => x.classList.toggle("actif", x.dataset.axe === o.coupe)); }
  }
  if (o.pos != null) { S.coupe.pos = +o.pos; $("#pos-coupe").value = S.coupe.pos; }
  if (o.inverse != null) S.coupe.inverse = !!o.inverse;
  if (o.mesure) { S.points = o.mesure.map((p) => new THREE.Vector3(...p)); majMesure(); }
  appliquerVisibilite(); majCoupe(); rendrePieces();
  if (instantane) for (const ob of objets.values()) { ob.cible.copy(ob.dir || new THREE.Vector3()).multiplyScalar(S.eclate); ob.grp.position.copy(ob.cible); }
  if (o.vue || o.eclate != null || o.cacher || o.montrer || o.zoom || o.cible) cadrer(o.vue || "iso");
  if (o.zoom || o.cible) {
    const d = camera.position.clone().sub(controls.target);
    if (o.cible) controls.target.set(...o.cible);
    camera.position.copy(controls.target).addScaledVector(d, 1 / Math.max(+o.zoom || 1, 0.05));
    camera.updateProjectionMatrix();
  }
}

function messageClaude(texte, niveau = "info") {
  const box = $("#claude");
  const el = document.createElement("div"); el.className = `msg-claude ${niveau}`;
  el.innerHTML = `<b>Claude</b> <span></span>`; el.querySelector("span").textContent = texte;
  box.appendChild(el);
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(() => el.classList.add("vieux"), 15000);
}

// ------------------------------------------------------------------ discussion Claude Code
const disc = (() => {
  const fil = $("#fil"), saisie = $("#disc-saisie"), accueil = fil.innerHTML;
  let travaille = false, tDebutC = 0, chrono = null, bulle = null;
  const outils = new Map();
  const echap = (txt) => String(txt ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const md = (txt) => echap(txt)
    .replace(/```[a-z]*\n?([\s\S]*?)```/g, "<pre><code>$1</code></pre>")
    .replace(/^#{1,3}\s+(.+)$/gm, "<h4>$1</h4>")
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
  const icones = { modif: "✎", lecture: "👁", commande: "›_", agent: "⧉", taches: "☰", autre: "⚙" };

  const enBas = () => fil.scrollHeight - fil.scrollTop - fil.clientHeight < 60;
  function ajouter(el) {
    const suivre = enBas();
    fil.querySelector(".fil-accueil")?.remove();
    fil.appendChild(el);
    if (suivre) fil.scrollTop = fil.scrollHeight;
    return el;
  }
  function div(cls, html) { const d = document.createElement("div"); d.className = cls; if (html != null) d.innerHTML = html; return d; }

  async function copierTexte(txt) {
    try {
      const r = await (await fetch("/api/presse-papiers", { method: "POST", headers: HDR, body: JSON.stringify({ texte: txt }) })).json();
      if (r.ok) return true;
    } catch {}
    try { await navigator.clipboard.writeText(txt); return true; } catch {}
    return false;
  }
  async function lirePressePapiers() {
    try { const r = await (await fetch("/api/presse-papiers", { headers: HDR })).json(); if (r.ok) return r.texte; } catch {}
    return await navigator.clipboard.readText();
  }
  const texteBulle = (b) => b._t ?? [...b.childNodes].filter((n) => !n.classList?.contains("copier")).map((n) => n.textContent).join("");
  fil.addEventListener("mouseover", (e) => {
    const b = e.target.closest(".bulle"); if (!b || b.querySelector(".copier")) return;
    const bt = document.createElement("button"); bt.className = "copier"; bt.type = "button"; bt.textContent = "⧉";
    bt.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      if (await copierTexte(texteBulle(b).trim())) { bt.textContent = "✓"; setTimeout(() => (bt.textContent = "⧉"), 1200); }
    });
    b.append(bt);
  });

  let menu = null;
  const fermerMenu = () => { menu?.remove(); menu = null; };
  addEventListener("pointerdown", (e) => { if (menu && !menu.contains(e.target)) fermerMenu(); });
  addEventListener("blur", fermerMenu); addEventListener("keydown", (e) => { if (e.key === "Escape") fermerMenu(); });
  $("#discussion").addEventListener("contextmenu", (e) => {
    e.preventDefault(); fermerMenu();
    const champ = e.target.closest("textarea, input");
    const sel = champ ? champ.value.slice(champ.selectionStart, champ.selectionEnd) : String(getSelection());
    const bulleEl = e.target.closest(".bulle"), bloc = e.target.closest("pre, code");
    const entrees = [
      ["Copy", "Ctrl+C", !!sel, () => copierTexte(sel)],
      bulleEl && !sel ? ["Copy message", "", true, () => copierTexte(texteBulle(bulleEl).trim())] : null,
      bloc && !sel ? ["Copy code", "", true, () => copierTexte(bloc.textContent)] : null,
      ["Paste", "Ctrl+V", true, async () => {
        const z = champ || saisie;
        try { const txt = await lirePressePapiers(); z.focus(); z.setRangeText(txt, z.selectionStart, z.selectionEnd, "end"); z.dispatchEvent(new Event("input")); } catch { z.focus(); }
      }],
    ].filter(Boolean);
    menu = div("menu-ctx");
    for (const [txt, kbd, actif, action] of entrees) {
      const b = document.createElement("button"); b.type = "button"; b.disabled = !actif;
      b.innerHTML = `<span>${txt}</span><kbd>${kbd}</kbd>`;
      b.addEventListener("click", async () => { fermerMenu(); await action(); });
      menu.append(b);
    }
    document.body.append(menu);
    const r = menu.getBoundingClientRect();
    menu.style.left = `${Math.min(e.clientX, innerWidth - r.width - 6)}px`;
    menu.style.top = `${Math.min(e.clientY, innerHeight - r.height - 6)}px`;
  });

  function ouvrir(oui) {
    document.body.classList.toggle("discussion-ouverte", oui);
    $("#discussion").hidden = !oui; $("#b-discussion").classList.toggle("ferme", !oui);
    try { localStorage.setItem("strata-discussion", oui ? "1" : "0"); } catch {}
    if (oui) { fil.scrollTop = fil.scrollHeight; saisie.focus(); }
  }
  function majTravail(oui) {
    travaille = oui;
    $("#disc-travail").hidden = !oui; $("#b-discussion").classList.toggle("travaille", oui);
    clearInterval(chrono);
    if (oui) {
      tDebutC = performance.now();
      const maj = () => ($("#disc-chrono").textContent = `${Math.round((performance.now() - tDebutC) / 1000)} s`);
      maj(); chrono = setInterval(maj, 1000);
    }
  }
  function envoyerMsg() {
    const txt = saisie.value.trim(); if (!txt || travaille) return;
    if (!envoyer({ type: "claude", texte: txt })) return;
    saisie.value = ""; majTravail(true);
  }
  function rendreDroits(regles) {
    const cmds = new Set(), lire = new Set(), ecrire = new Set(), autres = new Set();
    for (const r of regles) {
      const mm = r.match(/^(\w+)\((.*)\)$/); if (!mm) { autres.add(r); continue; }
      const [, outil, arg] = mm;
      const eng = arg.match(/-m engine\.(\w+)/);
      if (eng) cmds.add(eng[1]);
      else if (outil === "Read") lire.add(arg.replace(/\/\*\*$/, "/"));
      else if (outil === "Edit" || outil === "Write") ecrire.add(arg.replace(/\/\*\*$/, "/"));
      else autres.add(r);
    }
    const ligne = (titre, items) => items.size ? `<div class="droit"><span>${titre}</span><div>${[...items].map((x) => `<code>${esc(x)}</code>`).join(" ")}</div></div>` : "";
    $("#disc-droits").innerHTML = ligne("Run", new Set([...cmds].map((c) => `engine.${c}`))) + ligne("Read", lire) + ligne("Edit", ecrire) + ligne("Other", autres);
  }
  $("#b-droits").addEventListener("click", () => { const d = $("#disc-droits"); d.hidden = !d.hidden; $("#b-droits").classList.toggle("actif", !d.hidden); });

  function recevoir(m) {
    switch (m.event) {
      case "claude_etat":
        if (!m.rejeu) majTravail(m.travaille);
        $("#disc-session").textContent = t(m.session ? "chat.session_active" : "chat.session_new");
        rendreDroits(m.regles || []);
        break;
      case "claude_nouveau":
        fil.innerHTML = `<div class="fil-accueil">${esc(t("chat.welcome"))}</div>`;
        bulle = null; outils.clear();
        break;
      case "claude_moi":
        bulle = null; ajouter(div("bulle moi")).textContent = m.texte; fil.scrollTop = fil.scrollHeight;
        if (!m.rejeu) majTravail(true);
        break;
      case "claude_texte":
        if (m.nouveau || !bulle) { if (!m.delta && m.nouveau) { bulle = null; break; } bulle = ajouter(div("bulle claude")); bulle._t = ""; }
        bulle._t += m.delta; bulle.innerHTML = md(bulle._t);
        if (enBas() || !m.rejeu) fil.scrollTop = fil.scrollHeight;
        break;
      case "claude_outil": {
        bulle = null;
        const el = ajouter(document.createElement("details"));
        el.className = `outil ${m.genre}${m.sous_agent ? " sous" : ""}`;
        const resume = m.fichier && m.genre === "modif"
          ? `${echap(m.resume.replace(m.fichier, "").trim())} <span class="nom-f">${echap(m.fichier)}</span>` : echap(m.resume);
        el.innerHTML = `<summary><span class="ic">${icones[m.genre] || "⚙"}</span><span>${resume}</span><span class="res">…</span></summary>` + (m.detail ? `<pre>${echap(m.detail)}</pre>` : "");
        outils.set(m.id, el);
        break;
      }
      case "claude_resultat": {
        const el = outils.get(m.id); if (!el) break;
        const res = el.querySelector(".res"), suivre = enBas();
        if (m.refus) { el.classList.add("refus"); res.textContent = "⛔"; el.open = true; el.insertAdjacentHTML("beforeend", `<pre>${echap(m.texte)}</pre>`); }
        else if (m.erreur) { el.classList.add("echec"); res.textContent = "⚠"; el.insertAdjacentHTML("beforeend", `<pre>${echap(m.texte)}</pre>`); }
        else { el.classList.add("ok"); res.textContent = "✓"; if (el.classList.contains("commande") && m.texte) el.insertAdjacentHTML("beforeend", `<pre>${echap(m.texte)}</pre>`); }
        if (suivre) fil.scrollTop = fil.scrollHeight;
        break;
      }
      case "claude_erreur": bulle = null; ajouter(div("bulle erreur", md(m.texte))); break;
      case "claude_info": ajouter(div("bulle info")).textContent = m.texte; break;
      case "claude_fin": {
        bulle = null;
        const morceaux = [m.arrete ? "■" : m.ok ? "✓" : "✗", `${fmt(m.duree_s)} s`];
        if (m.tours) morceaux.push(`${m.tours}t`);
        const el = ajouter(div(`fin${m.arrete ? " arrete" : ""}`, echap(morceaux.join(" · "))));
        if (m.fichiers?.length) el.insertAdjacentHTML("beforeend", `<div class="fichiers">${m.fichiers.map(echap).join(", ")}</div>`);
        if (m.texte && !m.arrete) ajouter(div("bulle erreur", md(m.texte)));
        if (!m.rejeu) majTravail(false);
        break;
      }
    }
  }
  function annonce(texte, niveau) { const el = ajouter(div(`annonce ${niveau || ""}`, "<b>Claude ›</b> ")); el.append(texte); }

  $("#disc-form").addEventListener("submit", (e) => { e.preventDefault(); envoyerMsg(); });
  saisie.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); envoyerMsg(); } });
  $("#b-stop").addEventListener("click", () => envoyer({ type: "claude_stop" }));
  $("#b-nouvelle").addEventListener("click", () => { if (!travaille || confirm(t("chat.confirm_new"))) envoyer({ type: "claude_nouveau" }); });
  $("#b-replier").addEventListener("click", () => ouvrir(false));
  $("#b-discussion").addEventListener("click", () => ouvrir($("#discussion").hidden));
  let pref = "0"; try { pref = localStorage.getItem("strata-discussion") ?? "0"; } catch {}
  ouvrir(pref === "1");
  return { recevoir, annonce, ouvrir, vider: () => { fil.innerHTML = accueil; bulle = null; outils.clear(); } };
})();

// ------------------------------------------------------------------ capture PNG
function composerImage() {
  ajusterProfondeur(); imp.avantRendu(); renderer.render(scene, camera); rendreLabels();
  const w = canvas.width, h = canvas.height, k = w / canvas.clientWidth;
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const g = c.getContext("2d");
  g.fillStyle = css("--fond-3d"); g.fillRect(0, 0, w, h);
  g.drawImage(canvas, 0, 0);
  const base = canvas.getBoundingClientRect();
  const etiquettes = [];
  for (const el of document.querySelectorAll("#labels > div")) {
    if (el.style.display === "none") continue;
    const r = el.getBoundingClientRect(); if (!r.width) continue;
    const x = (r.left - base.left) * k, y = (r.top - base.top) * k, ww = r.width * k, hh = r.height * k;
    if (x + ww < 0 || y + hh < 0 || x > w || y > h) continue;
    const st = getComputedStyle(el);
    g.fillStyle = st.backgroundColor; g.fillRect(x, y, ww, hh);
    g.fillStyle = st.color; g.font = `${st.fontWeight} ${parseFloat(st.fontSize) * k}px ${st.fontFamily}`; g.textBaseline = "top";
    el.textContent.split("\n").forEach((ligne, i) => g.fillText(ligne, x + 5 * k, y + 2 * k + i * parseFloat(st.fontSize) * 1.25 * k));
    etiquettes.push({ classe: el.className, texte: el.textContent });
  }
  const e = S.etapes[S.courante];
  g.fillStyle = "rgba(7,11,18,.82)"; g.fillRect(0, h - 28 * k, w, 28 * k);
  g.fillStyle = "#e6f1ff"; g.font = `${12 * k}px ${css("--police")}`;
  if (S.mode === "impression") g.fillText(`${S.spec?.titre || S.modele} · ${imp.legende()}`, 10 * k, h - 20 * k);
  else g.fillText(`${S.spec?.titre || S.modele} · ${S.courante + 1}/${S.etapes.length} : ${e?.label || ""} · ${Math.round(S.eclate * 100)} %${S.coupe.on ? ` · ${S.coupe.axe.toUpperCase()}` : ""}`, 10 * k, h - 20 * k);
  return { data: c.toDataURL("image/png"), w, h, etiquettes };
}
function imageVue() {
  return new Promise((ok) => {
    let fait = false;
    const une = () => { if (!fait) { fait = true; ok(composerImage()); } };
    requestAnimationFrame(une);
    setTimeout(une, 300);
  });
}
async function capturer(id, options) {
  appliquerOptions(options, true);
  controls.update();
  envoyer({ type: "capture", id, ...(await imageVue()) });
}

function rendreLabels() {
  const touches = [];
  scene.traverse((o) => {
    if (!o.isCSS2DObject) return;
    let vis = o.visible, p = o.parent;
    while (vis && p) { vis = p.visible; p = p.parent; }
    if (vis !== o.visible) { touches.push([o, o.visible]); o.visible = vis; }
  });
  labels.render(scene, camera);
  for (const [o, v] of touches) o.visible = v;
}

// ------------------------------------------------------------------ boucle & mise en page
function redim() {
  const w = main.clientWidth, h = main.clientHeight;
  renderer.setSize(w, h, false); labels.setSize(w, h);
  camera.aspect = w / h; camera.updateProjectionMatrix();
  if (imp) imp.largeurEcran(w, h);
}
new ResizeObserver(redim).observe(main); redim();

let rendreJusqua = 0, dernierRendu = 0;
function demanderRendu(ms = 500) { rendreJusqua = Math.max(rendreJusqua, performance.now() + ms); }
for (const ev of ["pointerdown", "pointermove", "pointerup", "wheel", "keydown", "input", "change", "click"])
  addEventListener(ev, () => demanderRendu(), { capture: true, passive: true });
controls.addEventListener("change", () => demanderRendu());
new ResizeObserver(() => demanderRendu()).observe(main);

function boucle() {
  requestAnimationFrame(boucle);
  let bouge = false;
  for (const o of objets.values()) {
    o.cible.copy(o.dir || new THREE.Vector3()).multiplyScalar(S.eclate);
    o.grp.position.lerp(o.cible, 0.18);
    if (o.grp.position.distanceToSquared(o.cible) > 1e-4) bouge = true;
  }
  if (controls.update()) bouge = true;
  const now = performance.now();
  if (!bouge && now > rendreJusqua && now - dernierRendu < 1000) return;
  dernierRendu = now;
  ajusterProfondeur(); imp.avantRendu();
  renderer.render(scene, camera);
  rendreLabels();
}

const LARGEURS = { g: [300, 220, 520], d: [290, 220, 480], c: [400, 300, 760] };
const OUVERTES_DEFAUT = ["parts", "params", "view", "alerts", "printer", "extruders", "result"];
const UI = (() => { try { return JSON.parse(localStorage.getItem("strata-ui") || "{}"); } catch { return {}; } })();
UI.l ??= {}; UI.plies ??= {}; UI.ouvert ??= { gauche: true, droite: true };
const estPliee = (cle) => UI.plies[cle] ?? !OUVERTES_DEFAUT.includes(cle);
const etroit = matchMedia("(max-width: 900px)");
function sauverUI() { try { localStorage.setItem("strata-ui", JSON.stringify(UI)); } catch {} }
function appliquerLargeurs() { for (const c of ["g", "d", "c"]) $("#app").style.setProperty(`--l-${c}`, `${UI.l[c] ?? LARGEURS[c][0]}px`); }
function majPanneaux() {
  for (const cote of ["gauche", "droite"]) {
    const ouvert = etroit.matches ? !!UI.tiroir?.[cote] : UI.ouvert[cote] !== false;
    document.body.classList.toggle(`${cote}-fermee`, !ouvert);
  }
}
function basculerPanneau(cote, force) {
  if (etroit.matches) {
    const ouvrir = force ?? !UI.tiroir?.[cote];
    UI.tiroir = { gauche: false, droite: false, [cote]: ouvrir };
  } else {
    UI.ouvert[cote] = force ?? UI.ouvert[cote] === false;
    sauverUI();
  }
  majPanneaux();
}
$("#b-gauche").addEventListener("click", () => basculerPanneau("gauche", false));
$("#b-droite").addEventListener("click", () => basculerPanneau("droite", false));
$("#o-gauche").addEventListener("click", () => basculerPanneau("gauche", true));
$("#o-droite").addEventListener("click", () => basculerPanneau("droite", true));
etroit.addEventListener("change", () => { UI.tiroir = {}; majPanneaux(); });
main.addEventListener("pointerdown", (e) => {
  if (etroit.matches && !e.target.closest(".poignee") && (UI.tiroir?.gauche || UI.tiroir?.droite)) { UI.tiroir = {}; majPanneaux(); }
}, true);

for (const p of document.querySelectorAll(".poignee")) {
  const c = p.dataset.cote;
  const panneau = () => (c === "g" ? $("aside.gauche") : c === "d" ? $("aside.droite") : $("#discussion"));
  p.addEventListener("pointerdown", (e) => {
    e.preventDefault(); p.setPointerCapture(e.pointerId);
    document.body.classList.add("redim"); p.classList.add("active");
    const r = panneau().getBoundingClientRect();
    const bouger = (ev) => {
      const l = c === "g" ? ev.clientX - r.left : r.right - ev.clientX;
      UI.l[c] = Math.round(Math.min(LARGEURS[c][2], Math.max(LARGEURS[c][1], l)));
      appliquerLargeurs();
    };
    const finir = () => { document.body.classList.remove("redim"); p.classList.remove("active"); p.removeEventListener("pointermove", bouger); sauverUI(); };
    p.addEventListener("pointermove", bouger);
    p.addEventListener("pointerup", finir, { once: true });
    p.addEventListener("pointercancel", finir, { once: true });
  });
  p.addEventListener("dblclick", () => { delete UI.l[c]; appliquerLargeurs(); sauverUI(); });
}

for (const sec of document.querySelectorAll("aside.gauche .section[data-sec], aside.droite .section[data-sec]")) {
  const cle = sec.dataset.sec, h3 = sec.querySelector(":scope > h3");
  sec.classList.toggle("pliee", estPliee(cle));
  h3.addEventListener("click", (e) => {
    if (e.target.closest("button")) return;
    UI.plies[cle] = !sec.classList.contains("pliee");
    sec.classList.toggle("pliee", UI.plies[cle]); sauverUI();
  });
}

imp = creerImpression({ scene, camera, controls, renderer, $, css, toast, esc, purger, demanderRendu, dim: [230, 230, 240], preset: "generique", redim });
$("#m-modele").addEventListener("click", () => changerMode("modele"));
$("#m-impression").addEventListener("click", () => changerMode("impression"));
$("#b-orca2").addEventListener("click", () => $("#b-orca").click());

initApparence();
appliquerLargeurs();
majPanneaux();
boucle();
connecter();
