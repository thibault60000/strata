// imprimante3d.js — modèles 3D d'imprimante pour le mode Impression :
// - "generique" : châssis aluminium paramétrique adaptable à tout volume (lx × ly × lz)
// - "d12"       : Wanhao D12 230 PRO Mono Dual détaillée
// Repère : celui du G-code. Plateau de lx × ly, origine au coin avant gauche, surface d'impression à z = 0.
import * as THREE from "three";

const COULEUR_TETE = "#f27a1c";

// ------------------------------------------------------------------ textures
function environnement(renderer) {
  // petit « studio » peint dans un canvas : sert aux reflets des métaux (sans fichier HDR)
  const c = document.createElement("canvas"); c.width = 512; c.height = 256;
  const g = c.getContext("2d");
  const fond = g.createLinearGradient(0, 0, 0, 256);
  fond.addColorStop(0, "#9fb4cc"); fond.addColorStop(0.45, "#3a4656"); fond.addColorStop(0.55, "#1c232d"); fond.addColorStop(1, "#07090c");
  g.fillStyle = fond; g.fillRect(0, 0, 512, 256);
  g.fillStyle = "#ffffff"; g.fillRect(60, 40, 120, 26); g.fillRect(300, 30, 150, 20);   // boîtes à lumière
  g.fillStyle = "#cfe6ff"; g.fillRect(200, 90, 60, 14);
  const t = new THREE.CanvasTexture(c); t.mapping = THREE.EquirectangularReflectionMapping; t.colorSpace = THREE.SRGBColorSpace;
  if (!renderer) return t;
  const pm = new THREE.PMREMGenerator(renderer);
  const env = pm.fromEquirectangular(t).texture; pm.dispose(); t.dispose();
  return env;
}

const canvas = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return [c, c.getContext("2d")]; };
const texture = (c, aniso = 8) => { const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = aniso; return t; };

function textureFeuille(lx, ly) {
  // feuille d'acier magnétique : revêtement noir grainé, sérigraphie orange (cadre, pictogrammes à l'avant gauche)
  const k = 4, [c, g] = canvas(lx * k, ly * k);
  g.fillStyle = "#18191c"; g.fillRect(0, 0, c.width, c.height);
  const img = g.getImageData(0, 0, c.width, c.height), d = img.data;
  for (let i = 0; i < d.length; i += 4) { const n = (Math.random() - 0.5) * 22; d[i] += n; d[i + 1] += n; d[i + 2] += n + 1; }
  g.putImageData(img, 0, 0);
  const or = "rgba(232,118,42,0.85)";
  g.strokeStyle = or; g.lineWidth = 0.6 * k;
  g.strokeRect(4 * k, 4 * k, c.width - 8 * k, c.height - 8 * k);
  // pictogrammes (bas du canvas = avant du plateau)
  for (let i = 0; i < 4; i++) {
    const x = (10 + i * 15) * k, y = c.height - 19 * k;
    g.lineWidth = 0.7 * k; g.strokeRect(x, y, 12 * k, 12 * k);
    g.beginPath();
    if (i === 0) { g.moveTo(x + 2 * k, y + 10 * k); g.lineTo(x + 6 * k, y + 2 * k); g.lineTo(x + 10 * k, y + 10 * k); g.closePath(); }
    else if (i === 1) { g.arc(x + 6 * k, y + 6 * k, 3.5 * k, 0, Math.PI * 2); g.moveTo(x + 2 * k, y + 2 * k); g.lineTo(x + 10 * k, y + 10 * k); }
    else if (i === 2) { g.moveTo(x + 2 * k, y + 2 * k); g.lineTo(x + 10 * k, y + 10 * k); g.moveTo(x + 10 * k, y + 2 * k); g.lineTo(x + 2 * k, y + 10 * k); }
    else { g.rect(x + 3 * k, y + 4 * k, 6 * k, 5 * k); g.moveTo(x + 4 * k, y + 4 * k); g.lineTo(x + 6 * k, y + 2 * k); g.lineTo(x + 8 * k, y + 4 * k); }
    g.stroke();
  }
  g.fillStyle = or; g.font = `italic 700 ${6 * k}px Segoe UI, sans-serif`; g.textAlign = "right";
  g.fillText("D12 · 230", c.width - 10 * k, c.height - 9 * k);
  g.fillStyle = "rgba(232,118,42,0.35)"; g.fillRect(c.width - 62 * k, c.height - 7.5 * k, 52 * k, 0.6 * k);
  return texture(c);
}

function textureEcran() {
  // écran tactile 3,5" (480 × 320) : interface générique de l'imprimante
  const [c, g] = canvas(480, 320);
  g.fillStyle = "#0b1622"; g.fillRect(0, 0, 480, 320);
  g.fillStyle = "#132a40"; g.fillRect(0, 0, 480, 44);
  g.fillStyle = "#cfe6ff"; g.font = "600 20px Segoe UI, sans-serif"; g.fillText("D12 230  ·  Prête", 16, 29);
  g.font = "18px Segoe UI, sans-serif"; g.textAlign = "right"; g.fillText("200 °C   60 °C", 466, 29);
  const tuiles = [["Imprimer", "#2f7dd1"], ["Préchauffer", "#d1632f"], ["Déplacer", "#3aa86b"], ["Filament", "#8a55c9"], ["Niveler", "#c9a62f"], ["Réglages", "#5a6b80"]];
  g.textAlign = "center";
  tuiles.forEach(([t, col], i) => {
    const x = 16 + (i % 3) * 152, y = 60 + Math.floor(i / 3) * 128;
    g.fillStyle = col; g.beginPath(); g.roundRect(x, y, 140, 116, 10); g.fill();
    g.fillStyle = "rgba(255,255,255,.9)"; g.beginPath(); g.arc(x + 70, y + 46, 22, 0, Math.PI * 2); g.fill();
    g.fillStyle = "#fff"; g.font = "600 17px Segoe UI, sans-serif"; g.fillText(t, x + 70, y + 98);
  });
  return texture(c, 1);
}

function textureBoitierDessus(w, h, xd) {
  // dessus plat du boîtier : bandeau « D12 230 PRO MONO/DUAL » et notice en pictogrammes (bas du canvas = avant)
  // xd : début de la zone libre à droite du rail (mm depuis le bord gauche)
  const k = 4, [c, g] = canvas(w * k, h * k);
  g.fillStyle = "#2b2e33"; g.fillRect(0, 0, c.width, c.height);
  const x0 = xd * k, lz = (w - xd - 8) * k, yb = c.height - 24 * k;
  g.fillStyle = "#15171a"; g.fillRect(x0, yb, lz, 13 * k);
  g.fillStyle = "#e9edf2"; g.font = `italic 800 ${7.5 * k}px Segoe UI, sans-serif`; g.textAlign = "center";
  g.fillText("D12 230 PRO MONO/DUAL", x0 + lz / 2, yb + 9.8 * k);
  g.strokeStyle = "rgba(233,237,242,.75)"; g.fillStyle = "rgba(233,237,242,.55)"; g.lineWidth = 0.6 * k;
  for (let col = 0; col < 2; col++) for (let lig = 0; lig < 3; lig++) {
    const x = x0 + 5 * k + col * lz / 2, y = yb - (10 + lig * 11) * k;
    g.beginPath(); g.arc(x, y, 3.5 * k, 0, Math.PI * 2); g.stroke();
    for (let l = 0; l < 2; l++) g.fillRect(x + 6 * k, y - (2 - l * 3) * k, lz / 2 - (16 + l * 14) * k, 1 * k);
  }
  return texture(c);
}

function textureBoitierPente(w, h, xLogo) {
  // biseau avant : logo (rhinocéros stylisé + traits de vitesse) centré en xLogo (mm), sous le bout du rail
  const k = 4, [c, g] = canvas(w * k, h * k);
  g.fillStyle = "#2b2e33"; g.fillRect(0, 0, c.width, c.height);
  const s = 0.8 * k, ox = xLogo * k - 26 * s, oy = c.height * 0.7;   // grille de 52 × 20 unités, tête à gauche
  const P = (x, y) => [ox + x * s, oy + y * s];
  g.fillStyle = "#e9edf2";
  for (let i = 0; i < 4; i++) g.fillRect(...P(37 + i * 2, 5 + i * 4), (16 - i * 3) * s, 1.8 * s);   // traits de vitesse
  g.beginPath();
  const trace = [
    ["M", 0, 3], ["L", 6, 9], ["L", 7.5, 5.5], ["L", 9, 8],                 // grande corne, petite corne
    ["Q", 11, 4.5, 14, 4], ["L", 13.5, 0.5], ["L", 16.5, 4],               // front, oreille
    ["Q", 24, 1, 31, 3.5], ["Q", 36, 6, 35, 12], ["L", 34, 20], ["L", 30, 20], ["L", 29.5, 15],   // dos, croupe, patte arrière
    ["Q", 22, 16.5, 16, 15], ["L", 15.5, 20], ["L", 11.5, 20], ["L", 11, 14],                     // ventre, patte avant
    ["Q", 7, 14, 4, 12], ["Q", 2, 9, 0, 3],                                                        // mâchoire
  ];
  for (const [o, ...v] of trace) {
    if (o === "M") g.moveTo(...P(v[0], v[1])); else if (o === "L") g.lineTo(...P(v[0], v[1]));
    else g.quadraticCurveTo(...P(v[0], v[1]), ...P(v[2], v[3]));
  }
  g.closePath(); g.fill();
  g.fillStyle = "#2b2e33"; g.beginPath(); g.arc(...P(12, 7), 0.9 * s, 0, Math.PI * 2); g.fill();   // œil
  return texture(c);
}

function textureEtiquette() {
  // étiquette verticale « CAUTION HOT » avec triangle d'avertissement (lue de bas en haut, comme sur la tête)
  const [c, g] = canvas(64, 256);
  g.fillStyle = "#f4f1e8"; g.fillRect(0, 0, 64, 256);
  g.fillStyle = "#f2c21b"; g.beginPath(); g.moveTo(32, 6); g.lineTo(58, 50); g.lineTo(6, 50); g.closePath(); g.fill();
  g.strokeStyle = "#111"; g.lineWidth = 4; g.stroke();
  g.fillStyle = "#111"; g.fillRect(29.5, 20, 5, 17); g.fillRect(29.5, 40, 5, 5);
  g.save(); g.translate(42, 156); g.rotate(-Math.PI / 2);
  g.font = "800 28px Segoe UI, sans-serif"; g.textAlign = "center"; g.fillText("CAUTION HOT", 0, 0);
  g.restore();
  return texture(c, 4);
}

function textureBobine() {
  // spires de filament : fines rayures claires/sombres
  const [c, g] = canvas(16, 256);
  for (let y = 0; y < 256; y += 4) { g.fillStyle = y % 8 ? "#ffffff" : "#c9c9c9"; g.fillRect(0, y, 16, 4); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(30, 1); t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// ------------------------------------------------------------------ formes
// contour d'un profilé alu (a × b mm) avec une rainure en V tous les 20 mm sur chaque face
function contourProfil(a, b) {
  const s = new THREE.Shape(), o = 3.1, p = 2.2;   // demi-ouverture et profondeur visibles de la rainure
  const x0 = -a / 2, y0 = -b / 2;
  s.moveTo(x0, y0);
  const face = (de, vers, n, f) => { // f(t, d) => [x, y] : point à t mm le long de la face, enfoncé de d
    for (let i = 0; i < n; i++) {
      const c = 10 + i * 20;
      for (const [t, d] of [[c - o, 0], [c - o + 0.8, p], [c + o - 0.8, p], [c + o, 0]]) s.lineTo(...f(t, d));
    }
    s.lineTo(...f(vers, 0));
  };
  face(0, a, Math.round(a / 20), (t, d) => [x0 + t, y0 + d]);           // bas
  face(0, b, Math.round(b / 20), (t, d) => [x0 + a - d, y0 + t]);       // droite
  face(0, a, Math.round(a / 20), (t, d) => [x0 + a - t, y0 + b - d]);   // haut
  face(0, b, Math.round(b / 20), (t, d) => [x0 + d, y0 + b - t]);       // gauche
  return s;
}

// rectangle w × h centré, coins abattus (chanfrein) ou arrondis (rayon)
function rectangle(w, h, { chanfrein = 0, rayon = 0 } = {}) {
  const s = new THREE.Shape(), x = w / 2, y = h / 2;
  if (rayon > 0) {
    const r = Math.min(rayon, x, y);
    s.moveTo(-x + r, -y); s.lineTo(x - r, -y); s.absarc(x - r, -y + r, r, -Math.PI / 2, 0);
    s.lineTo(x, y - r); s.absarc(x - r, y - r, r, 0, Math.PI / 2);
    s.lineTo(-x + r, y); s.absarc(-x + r, y - r, r, Math.PI / 2, Math.PI);
    s.lineTo(-x, -y + r); s.absarc(-x + r, -y + r, r, Math.PI, Math.PI * 1.5);
  } else {
    const c = chanfrein;
    s.moveTo(-x + c, -y); s.lineTo(x - c, -y); s.lineTo(x, -y + c); s.lineTo(x, y - c);
    s.lineTo(x - c, y); s.lineTo(-x + c, y); s.lineTo(-x, y - c); s.lineTo(-x, -y + c);
  }
  s.closePath();
  return s;
}

// hélice d'axe a → b (ressorts, câble spiralé)
class Helice extends THREE.Curve {
  constructor(a, b, r, tours) {
    super(); this.a = a; this.b = b; this.r = r; this.tours = tours;
    const d = b.clone().sub(a).normalize();
    const t = Math.abs(d.z) < 0.9 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(1, 0, 0);
    this.u = new THREE.Vector3().crossVectors(d, t).normalize();
    this.v = new THREE.Vector3().crossVectors(d, this.u);
  }
  getPoint(t, cible = new THREE.Vector3()) {
    const ang = t * this.tours * Math.PI * 2;
    return cible.copy(this.a).lerp(this.b, t).addScaledVector(this.u, Math.cos(ang) * this.r).addScaledVector(this.v, Math.sin(ang) * this.r);
  }
}

function textureFeuilleGenerique(lx, ly) {
  const k = 4, [c, g] = canvas(lx * k, ly * k);
  g.fillStyle = "#171c24"; g.fillRect(0, 0, c.width, c.height);
  const img = g.getImageData(0, 0, c.width, c.height), d = img.data;
  for (let i = 0; i < d.length; i += 4) { const n = (Math.random() - 0.5) * 14; d[i] += n; d[i + 1] += n; d[i + 2] += n + 1; }
  g.putImageData(img, 0, 0);
  // grille 10 mm / 50 mm
  for (let x = 0; x <= lx; x += 10) {
    g.strokeStyle = x % 50 === 0 ? "rgba(63,208,255,0.22)" : "rgba(150,180,210,0.08)";
    g.lineWidth = (x % 50 === 0 ? 0.55 : 0.35) * k;
    g.beginPath(); g.moveTo(x * k, 0); g.lineTo(x * k, c.height); g.stroke();
  }
  for (let y = 0; y <= ly; y += 10) {
    g.strokeStyle = y % 50 === 0 ? "rgba(63,208,255,0.22)" : "rgba(150,180,210,0.08)";
    g.lineWidth = (y % 50 === 0 ? 0.55 : 0.35) * k;
    g.beginPath(); g.moveTo(0, y * k); g.lineTo(c.width, y * k); g.stroke();
  }
  g.strokeStyle = "rgba(63,208,255,0.55)"; g.lineWidth = 0.8 * k;
  g.strokeRect(2 * k, 2 * k, c.width - 4 * k, c.height - 4 * k);
  g.fillStyle = "rgba(215,232,248,0.68)";
  g.font = `700 ${Math.max(5, Math.min(7, lx * 0.026)) * k}px Segoe UI, sans-serif`;
  g.textAlign = "left";
  g.fillText("STRATA", 8 * k, c.height - 7 * k);
  g.textAlign = "right";
  g.fillStyle = "rgba(63,208,255,0.75)";
  g.fillText(`${lx} × ${ly} mm`, c.width - 8 * k, c.height - 7 * k);
  return texture(c);
}

export function construireImprimante(dim, renderer, preset = "generique") {
  return preset === "d12" ? construireD12(dim, renderer) : construireGenerique(dim, renderer);
}

function construireGenerique(dim, renderer) {
  const [lx, ly, lz = 240] = dim;
  const cx = lx / 2, cy = ly / 2;
  const env = environnement(renderer);
  const M = (o) => new THREE.MeshStandardMaterial({ envMap: env, envMapIntensity: 0.9, ...o });
  const mat = {
    profil: M({ color: 0x222730, metalness: 0.78, roughness: 0.36 }),
    plaque: M({ color: 0x1a1e25, metalness: 0.65, roughness: 0.42 }),
    boitier: M({ color: 0x141820, metalness: 0.35, roughness: 0.52 }),
    plastique: M({ color: 0x1e2229, metalness: 0.05, roughness: 0.52 }),
    alu: M({ color: 0xbac2cc, metalness: 0.9, roughness: 0.28 }),
    acier: M({ color: 0xd8dde4, metalness: 1.0, roughness: 0.18 }),
    laiton: M({ color: 0xd8a84a, metalness: 1.0, roughness: 0.25 }),
    caoutchouc: M({ color: 0x0c0d0f, metalness: 0, roughness: 0.9 }),
    tete: M({ color: 0x2c3442, metalness: 0.35, roughness: 0.38 }),
    accent: M({ color: 0x3fd0ff, emissive: 0x1f9ad0, emissiveIntensity: 0.8 }),
    feuille: M({ map: textureFeuilleGenerique(lx, ly), metalness: 0.05, roughness: 0.82, envMapIntensity: 0.2 }),
    tube: M({ color: 0xf4f7fa, transparent: true, opacity: 0.65, roughness: 0.18, metalness: 0 }),
  };

  const grp = new THREE.Group();
  const corps = new THREE.Group();
  const lit = new THREE.Group();
  const litDecor = new THREE.Group(); lit.add(litDecor);
  const portique = new THREE.Group();
  const tete = new THREE.Group();
  grp.add(corps, lit, portique, tete);

  const ajout = (parent, geo, m, x = 0, y = 0, z = 0) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); parent.add(o); return o; };
  const boite = (parent, sx, sy, sz, m, x, y, z) => ajout(parent, new THREE.BoxGeometry(sx, sy, sz), m, x, y, z);
  const cyl = (parent, r, h, m, x, y, z, axe = "z", seg = 24) => {
    const o = ajout(parent, new THREE.CylinderGeometry(r, r, h, seg), m, x, y, z);
    if (axe === "z") o.rotation.x = Math.PI / 2; else if (axe === "x") o.rotation.z = Math.PI / 2;
    return o;
  };
  const profil = (parent, axe, L, s1, s2, x, y, z) => {
    const contour = axe === "x" ? contourProfil(s2, s1) : contourProfil(s1, s2);
    const geo = new THREE.ExtrudeGeometry(contour, { depth: L, bevelEnabled: false, curveSegments: 1 });
    geo.translate(0, 0, -L / 2);
    if (axe === "x") geo.rotateY(Math.PI / 2);
    else if (axe === "y") geo.rotateX(-Math.PI / 2);
    return ajout(parent, geo, mat.profil, x, y, z);
  };

  // cotes paramétriques calculées sur (lx, ly, lz)
  const margeX = Math.max(58, lx * 0.22);
  const xG = -margeX, xD = lx + margeX;
  const zBase = -68, zSol = -112;
  const zHaut = Math.max(lz + 95, 290);
  const yPortique = cy + Math.max(46, ly * 0.22);
  const yAv = -Math.max(45, ly * 0.25), yAr = ly + Math.max(55, ly * 0.28);

  // socle aluminium + pieds caoutchouc
  for (const x of [xG, xD]) {
    profil(corps, "y", yAr - yAv, 20, 40, x, (yAv + yAr) / 2, zBase - 20);
    for (const y of [yAv + 20, yAr - 20]) cyl(corps, 9, zBase - 40 - zSol, mat.caoutchouc, x, y, (zSol + zBase - 40) / 2);
  }
  profil(corps, "x", xD - xG - 20, 20, 40, cx, yAv + 10, zBase - 20);
  profil(corps, "x", xD - xG - 20, 20, 40, cx, yAr - 10, zBase - 20);
  // caisson électronique sobre à l'avant
  boite(corps, xD - xG - 24, 54, 34, mat.boitier, cx, yAv + 38, zBase - 20);
  boite(corps, 64, 2, 2.5, mat.accent, cx, yAv + 10.5, zBase - 12);

  // rails Y linéaires (x2) + moteur arrière
  const ecartY = Math.min(lx * 0.34, 90);
  for (const s of [-1, 1]) {
    cyl(corps, 4, yAr - yAv - 28, mat.acier, cx + s * ecartY, (yAv + yAr) / 2, zBase + 14, "y", 16);
    for (const y of [yAv + 16, yAr - 16]) boite(corps, 16, 12, 22, mat.plaque, cx + s * ecartY, y, zBase + 8);
  }
  boite(corps, 42, 34, 42, mat.plastique, cx, yAr - 28, zBase + 6);

  // plateau chauffant + feuille PEI magnétique
  boite(litDecor, lx + 8, ly + 8, 3.5, mat.alu, cx, cy, -3.5);
  boite(litDecor, lx + 4, ly + 4, 0.9, [mat.plaque, mat.plaque, mat.plaque, mat.plaque, mat.feuille, mat.plaque], cx, cy, -0.45);
  boite(litDecor, 34, 9, 0.9, mat.plaque, cx, -6.5, -0.45);
  boite(litDecor, lx * 0.78, ly * 0.72, 3, mat.plaque, cx, cy, -24);
  for (const s of [-1, 1]) for (const t of [-1, 1]) {
    cyl(litDecor, 3.5, 19, mat.alu, cx + s * (lx * 0.36), cy + t * (ly * 0.34), -14, "z", 12);
    cyl(litDecor, 8, 22, mat.alu, cx + s * ecartY, cy + t * (ly * 0.24), zBase + 14, "y", 16);
  }
  const bord = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(lx, ly)),
    new THREE.LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.4 }));
  bord.position.set(cx, cy, 0.06); litDecor.add(bord);

  // portique vertical + double vis Z
  profil(corps, "z", zHaut - zBase, 20, 40, xG, yPortique, (zHaut + zBase) / 2);
  profil(corps, "z", zHaut - zBase, 20, 40, xD, yPortique, (zHaut + zBase) / 2);
  profil(corps, "x", xD - xG - 20, 20, 40, cx, yPortique, zHaut - 20);
  for (const [x, s] of [[xG, 1], [xD, -1]]) {
    const xv = x + s * 26;
    boite(corps, 42, 42, 36, mat.plastique, xv, yPortique, zBase + 18);
    cyl(corps, 4, zHaut - zBase - 55, mat.acier, xv, yPortique, (zHaut + zBase + 25) / 2, "z", 14);
    cyl(corps, 9, 18, mat.alu, xv, yPortique, zBase + 46, "z", 16);
    boite(corps, 24, 24, 8, mat.plaque, xv, yPortique, zHaut - 32);
  }

  // traverse X mobile en Z
  const dzP = 38, yPoutre = yPortique - 28;
  profil(portique, "x", xD - xG + 16, 20, 20, cx, yPoutre, dzP);
  boite(portique, xD - xG - 16, 6, 8, mat.acier, cx, yPoutre - 11, dzP);
  for (const [x, s] of [[xG, 1], [xD, -1]]) {
    boite(portique, 34, 48, 52, mat.plaque, x + s * 10, yPortique - 12, dzP);
    cyl(portique, 8, 12, mat.laiton, x + s * 26, yPortique, dzP - 18, "z", 16);
  }

  // tête d'impression compacte moderne
  const yCh = yPoutre - cy - 16;
  boite(tete, 42, 36, 46, mat.tete, 0, yCh - 6, 33);
  boite(tete, 36, 2, 3, mat.accent, 0, yCh - 24.5, 48);
  cyl(tete, 13, 2, mat.plastique, 0, yCh - 24.2, 30, "y", 24);
  boite(tete, 18, 14, 9, mat.alu, 0, 0, 9.5);
  cyl(tete, 3.2, 3, mat.laiton, 0, 0, 3.5, "z", 6);
  const cone = ajout(tete, new THREE.ConeGeometry(2.6, 2.5, 20), mat.laiton, 0, 0, 1.25);
  cone.rotation.x = -Math.PI / 2;

  // bobines (1 ou 2 selon le nombre d'extrudeurs)
  const bobines = [], tubes = [];
  for (const [i, s] of [[0, -1], [1, 1]]) {
    const bras = new THREE.Group();
    bras.position.set(i ? xD + 16 : xG - 16, yPortique, zHaut - 20);
    corps.add(bras);
    boite(bras, 14, 24, 54, mat.plaque, 0, 0, 22);
    cyl(bras, 7, 74, mat.alu, s * 40, 0, 42, "x", 18);
    const b = new THREE.Group();
    for (const t of [-1, 1]) cyl(b, 84, 3.5, mat.plastique, t * 28, 0, 0, "x", 48);
    const enroulement = cyl(b, 74, 52, M({ color: 0xffffff, map: textureBobine(), roughness: 0.45, metalness: 0 }), 0, 0, 0, "x", 48);
    b.position.set(s * 38, 0, 42);
    bras.add(b);
    bobines.push({ bras, enroulement, depart: new THREE.Vector3((i ? xD + 16 : xG - 16) + s * 38, yPortique, zHaut + 22) });
  }

  let nExt = 1, tubesPerimes = false;
  function majTubes() {
    if (!corps.visible) { tubesPerimes = true; return; }
    tubesPerimes = false;
    for (const m of tubes) { grp.remove(m); m.geometry.dispose(); }
    tubes.length = 0;
    const T = tete.position;
    for (let i = 0; i < 2; i++) {
      const a = bobines[i].depart, b = new THREE.Vector3(T.x + (i ? 6 : -6), T.y + yCh - 4, T.z + 56);
      const mid = a.clone().lerp(b, 0.5); mid.z = Math.max(a.z, b.z) + 45; mid.y -= 35;
      const m = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([a, mid, b]), 36, 1.8, 8), mat.tube);
      m.visible = corps.visible && i < nExt;
      grp.add(m); tubes.push(m);
    }
  }

  const etat = { bouge: true };
  function placerTete(x, y, z) {
    lit.position.y = etat.bouge ? cy - y : 0;
    tete.position.set(x, etat.bouge ? cy : y, z);
    portique.position.set(0, 0, z);
    majTubes();
  }
  function montrer(on) {
    corps.visible = portique.visible = tete.visible = on;
    etat.bouge = on;
    tubes.forEach((m, i) => (m.visible = on && i < nExt));
    if (on && tubesPerimes) majTubes();
    if (!on) lit.position.y = 0;
  }
  function couleursFilaments(couleurs, n) {
    nExt = n;
    bobines.forEach((b, i) => {
      b.bras.visible = i < n;
      b.enroulement.material.color.set(couleurs[i] || "#888");
    });
    tubes.forEach((m, i) => (m.visible = corps.visible && i < n));
  }
  couleursFilaments(["#3FA7FF", "#FF8A3D"], 1);
  placerTete(cx, cy, Math.min(80, lz * 0.35));
  const rayon = Math.max(lx, ly, lz);
  return {
    grp, lit, litDecor, placerTete, montrer, couleursFilaments,
    cadreCamera: { centre: [cx, cy + 15, lz * 0.42], dist: rayon * 5.1 },
  };
}

function construireD12(dim, renderer) {
  const [lx, ly] = dim;
  const cx = lx / 2, cy = ly / 2;
  const env = environnement(renderer);

  const M = (o) => new THREE.MeshStandardMaterial({ envMap: env, envMapIntensity: 0.9, ...o });
  const mat = {
    profil: M({ color: 0x23272d, metalness: 0.75, roughness: 0.38 }),          // alu anodisé noir
    plaque: M({ color: 0x1b1d21, metalness: 0.6, roughness: 0.42 }),           // plaques alu noires (portique, chariot)
    boitier: M({ color: 0x2b2e33, metalness: 0.3, roughness: 0.55 }),         // tôle peinte gris anthracite
    plastique: M({ color: 0x1d1f23, metalness: 0.05, roughness: 0.55 }),
    plastiqueGris: M({ color: 0x4a4f57, metalness: 0.05, roughness: 0.5 }),
    alu: M({ color: 0xb9c0c8, metalness: 0.9, roughness: 0.28 }),
    aluBrut: M({ color: 0x9aa1aa, metalness: 0.85, roughness: 0.4 }),
    acier: M({ color: 0xd7dce2, metalness: 1.0, roughness: 0.18 }),
    laiton: M({ color: 0xd8a84a, metalness: 1.0, roughness: 0.25 }),
    caoutchouc: M({ color: 0x0c0d0f, metalness: 0, roughness: 0.9 }),
    trou: new THREE.MeshBasicMaterial({ color: 0x050607 }),
    roue: M({ color: 0x101114, metalness: 0.1, roughness: 0.45 }),
    ressort: M({ color: 0xe8c22a, metalness: 0.7, roughness: 0.35 }),
    courroie: M({ color: 0x0e0f11, metalness: 0, roughness: 0.85 }),
    cable: M({ color: 0x111214, metalness: 0.1, roughness: 0.5 }),
    coque: M({ color: COULEUR_TETE, metalness: 0.05, roughness: 0.42, envMapIntensity: 0.6 }),
    ecran: new THREE.MeshBasicMaterial({ map: textureEcran() }),
    feuille: M({ map: textureFeuille(lx + 5, ly + 5), metalness: 0.0, roughness: 0.9, envMapIntensity: 0.15 }),
    pastille: M({ color: 0x3fa0ff, emissive: 0x2a7fd8, emissiveIntensity: 1.2 }),
    // tube PTFE : simple transparence (un matériau à « transmission » ferait rendre la scène deux fois par image)
    tube: M({ color: 0xf4f7fa, transparent: true, opacity: 0.72, roughness: 0.15, metalness: 0 }),
  };

  const grp = new THREE.Group();     // toute l'imprimante
  const corps = new THREE.Group();   // la partie fixe (cadre, socle, Z, extrudeurs, bobines)
  const lit = new THREE.Group();     // ce qui avance/recule en Y : plateau (+ pièces et G-code ajoutés par impression.js)
  const litDecor = new THREE.Group(); lit.add(litDecor);
  const portique = new THREE.Group(); // ce qui monte en Z : poutre X, plaques, moteur X, écrou
  const tete = new THREE.Group();     // ce qui glisse en X : chariot + tête (origine = pointe de la buse)
  grp.add(corps, lit, portique, tete);

  // ---------------- briques
  const ajout = (parent, geo, m, x = 0, y = 0, z = 0) => { const o = new THREE.Mesh(geo, m); o.position.set(x, y, z); parent.add(o); return o; };
  const boite = (parent, sx, sy, sz, m, x, y, z) => ajout(parent, new THREE.BoxGeometry(sx, sy, sz), m, x, y, z);
  const cyl = (parent, r, h, m, x, y, z, axe = "z", seg = 32) => {
    const o = ajout(parent, new THREE.CylinderGeometry(r, r, h, seg), m, x, y, z);
    if (axe === "z") o.rotation.x = Math.PI / 2; else if (axe === "x") o.rotation.z = Math.PI / 2;
    return o;
  };
  // pavé aux arêtes arrondies (rayon r) : contour arrondi extrudé sur Z avec un biseau rond
  const boiteArrondie = (parent, sx, sy, sz, r, m, x, y, z) => {
    const b = Math.min(r, sx / 2 - 0.2, sy / 2 - 0.2, sz / 2 - 0.2);
    const geo = new THREE.ExtrudeGeometry(rectangle(sx - 2 * b, sy - 2 * b, { rayon: b }),
      { depth: sz - 2 * b, bevelEnabled: true, bevelThickness: b, bevelSize: b, bevelSegments: 4, curveSegments: 6 });
    geo.translate(0, 0, -(sz - 2 * b) / 2);
    return ajout(parent, geo, m, x, y, z);
  };
  // plaque plate : contour (plan XY) extrudé de ep sur Z, dessous à z0
  const plaque = (parent, contour, ep, m, x, y, z0) => ajout(parent, new THREE.ExtrudeGeometry(contour, { depth: ep, bevelEnabled: false, curveSegments: 8 }), m, x, y, z0);
  // plaque verticale dans le plan XZ (contour : x → X, y → Z), épaisseur ep centrée sur y
  const plaqueXZ = (parent, contour, ep, m, x, y, z) => {
    const geo = new THREE.ExtrudeGeometry(contour, { depth: ep, bevelEnabled: false, curveSegments: 8 });
    geo.translate(0, 0, -ep / 2); geo.rotateX(Math.PI / 2);
    return ajout(parent, geo, m, x, y, z);
  };
  // profilé : axe = direction de la longueur ; s1 × s2 = section (pour "x" : Y × Z, "y" : X × Z, "z" : X × Y)
  const profil = (parent, axe, L, s1, s2, x, y, z) => {
    const contour = axe === "x" ? contourProfil(s2, s1) : contourProfil(s1, s2);
    const geo = new THREE.ExtrudeGeometry(contour, { depth: L, bevelEnabled: false, curveSegments: 1 });
    geo.translate(0, 0, -L / 2);
    if (axe === "x") geo.rotateY(Math.PI / 2);        // longueur sur X
    else if (axe === "y") geo.rotateX(-Math.PI / 2);  // longueur sur Y ; contour : x → X, y → Z
    return ajout(parent, geo, mat.profil, x, y, z);
  };
  // moteur pas-à-pas NEMA 17 (42 × 42 × long), arbre selon "x", "-x", "y", "-y", "z" ou "-z"
  const moteur = (parent, x, y, z, axe = "z", long = 40) => {
    const m = new THREE.Group();
    boiteArrondie(m, 42, 42, long - 8, 3, mat.plastique, 0, 0, 0);
    for (const s of [-1, 1]) boiteArrondie(m, 42.3, 42.3, 4, 2, mat.aluBrut, 0, 0, s * (long / 2 - 2));
    for (const [a, b] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) cyl(m, 1.6, 1, mat.acier, a * 15.5, b * 15.5, long / 2 + 0.3, "z", 8);
    cyl(m, 11, 2, mat.aluBrut, 0, 0, long / 2 + 1);
    cyl(m, 2.5, 20, mat.acier, 0, 0, long / 2 + 10, "z", 12);
    boite(m, 16, 6, 10, mat.plastiqueGris, 0, -23, -long / 2 + 9);   // prise du câble
    if (axe === "x") m.rotation.y = Math.PI / 2; else if (axe === "-x") m.rotation.y = -Math.PI / 2;
    else if (axe === "y") m.rotation.x = -Math.PI / 2; else if (axe === "-y") m.rotation.x = Math.PI / 2;
    else if (axe === "-z") m.rotation.x = Math.PI;
    m.position.set(x, y, z); parent.add(m); return m;
  };
  // roue en V (Ø 24) + entretoise côté `sens` (±1 le long de l'axe) ; axe "x", "y" ou "z"
  const roueV = (parent, x, y, z, axe = "y", entretoise = 0, sens = -1) => {
    cyl(parent, 12, 10, mat.roue, x, y, z, axe, 28);
    cyl(parent, 8.5, 10.6, mat.plastiqueGris, x, y, z, axe, 20);
    cyl(parent, 3.2, 11.4, mat.acier, x, y, z, axe, 12);
    if (entretoise > 0) {
      const d = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] }[axe].map((v) => v * sens * (5 + entretoise / 2));
      cyl(parent, 4.5, entretoise, mat.aluBrut, x + d[0], y + d[1], z + d[2], axe, 6);
    }
  };
  const vis = (parent, x, y, z, axe) => cyl(parent, 2.6, 1.4, mat.acier, x, y, z, axe, 12);
  // molette de réglage du plateau : étoile à 8 lobes, dessous à z
  const molette = (parent, x, y, z) => {
    const s = new THREE.Shape(), n = 8, r = 16;
    for (let i = 0; i <= 160; i++) {
      const a = (i / 160) * Math.PI * 2, rr = r * (0.84 + 0.16 * Math.cos(a * n));
      if (i) s.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); else s.moveTo(Math.cos(a) * rr, Math.sin(a) * rr);
    }
    const geo = new THREE.ExtrudeGeometry(s, { depth: 6, bevelEnabled: true, bevelThickness: 1, bevelSize: 0.8, bevelSegments: 2 });
    ajout(parent, geo, mat.plastique, x, y, z + 1);
    cyl(parent, 6, 4, mat.plastique, x, y, z + 9, "z", 16);
  };

  // ---------------- cotes générales (d'après les photos de face, de côté et de dos)
  const zSol = -158;                      // le sol (sous les pieds)
  const zBase = -92;                      // pied des montants = dessus des longerons, du boîtier et du caisson arrière
  const zRail = zBase + 40;               // dessus du rail Y 40 × 40, posé sur le boîtier
  const zcR = zBase + 20;                 // axe du rail
  const yPortique = cy + 82;              // plan des montants (derrière la buse)
  const xG = cx - 175, xD = cx + 175;     // montants gauche / droit
  const zHaut = 380;                      // dessus de la traverse haute
  const yLong0 = yPortique - 70, yArr = yPortique + 140;   // longerons latéraux : un peu devant les montants → arrière
  const yRail0 = -74, yRail1 = yArr - 4;  // rail Y : avance au-dessus du biseau (course du chariot comprise) jusqu'à l'arrière

  // ---------------- socle : 2 longerons 40 × 60, caisson d'alimentation à l'arrière, boîtier électronique à l'avant
  for (const x of [xG, xD]) {
    profil(corps, "y", yArr - yLong0, 40, 60, x, (yLong0 + yArr) / 2, zBase - 30);
    for (const y of [yLong0, yArr]) boite(corps, 40, 1.6, 60, mat.plastique, x, y + (y === yArr ? 0.8 : -0.8), zBase - 30);   // embouts
    for (const y of [yLong0 + 18, yArr - 18]) cyl(corps, 11, zBase - 60 - zSol, mat.caoutchouc, x, y, (zSol + zBase - 60) / 2);
  }
  // caisson arrière (alimentation) entre les longerons : prise secteur + interrupteur sur la face arrière
  {
    const xa = xG + 20, xb = xD - 20, ya = yPortique - 40;
    boite(corps, xb - xa, yArr - ya, zBase - zSol - 4, mat.boitier, (xa + xb) / 2, (ya + yArr) / 2, (zBase + zSol + 4) / 2);
    boite(corps, 28, 1.2, 22, mat.plastique, xD - 70, yArr + 0.6, zBase - 28);                                  // prise
    boite(corps, 20, 1.4, 13, mat.trou, xD - 70, yArr + 1.0, zBase - 28);
    boite(corps, 14, 3, 10, M({ color: 0xc8302a, roughness: 0.4 }), xD - 100, yArr + 1.5, zBase - 28);       // interrupteur
    cyl(corps, 7, 2, mat.plastique, xG + 70, yArr + 1, zBase - 28, "y", 20);                                   // passe-câble
  }
  // équerres de pied des montants (avec vis)
  for (const x of [xG, xD]) for (const s of [-1, 1]) {
    boite(corps, 40, 3, 48, mat.plaque, x, yPortique + s * 21.5, zBase + 4);
    for (const [a, b] of [[-12, -14], [12, -14], [-12, 14], [12, 14]]) vis(corps, x + a, yPortique + s * 23.4, zBase + 4 + b, "y");
  }

  // ---------------- boîtier électronique en biseau : ~2/3 de la largeur, de la gauche du rail au bord droit,
  // devant les longerons ; le rail Y est posé dessus et son tendeur avance au-dessus du logo du biseau
  {
    const x0 = cx - 40, x1 = xD + 20, yAv = -140, yAr = yLong0, zDessus = zBase, zAvant = zBase - 32, yPente = 0;
    const s = new THREE.Shape();   // profil (u = Y, v = Z) extrudé sur X
    s.moveTo(yAv, zSol + 3); s.lineTo(yAr, zSol + 3); s.lineTo(yAr, zDessus); s.lineTo(yPente, zDessus); s.lineTo(yAv, zAvant); s.closePath();
    const geo = new THREE.ExtrudeGeometry(s, { depth: x1 - x0 - 3, bevelEnabled: true, bevelThickness: 1.5, bevelSize: 1.5, bevelSegments: 2 });
    geo.applyMatrix4(new THREE.Matrix4().set(0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1));   // (u, v, prof.) → (Y, Z, X)
    geo.translate(0, 0, -1.5);   // le biseau du profil déborde de 1,5 mm : dessus remis à zDessus
    ajout(corps, geo, mat.boitier, x0 + 1.5, 0, 0);
    for (const [x, y] of [[x0 + 12, yAv + 12], [x1 - 12, yAv + 12], [x0 + 12, yAr - 12], [x1 - 12, yAr - 12]]) cyl(corps, 7, 3, mat.caoutchouc, x, y, zSol + 1.5, "z", 16);
    const w = x1 - x0, xRail = cx - x0;   // rail à xRail du bord gauche
    // dessus plat sérigraphié (bandeau et notice à droite du rail)
    ajout(corps, new THREE.PlaneGeometry(w - 4, yAr - yPente - 2), new THREE.MeshStandardMaterial({ map: textureBoitierDessus(w - 4, yAr - yPente - 2, xRail + 24), roughness: 0.55, metalness: 0.3, envMap: env }),
      (x0 + x1) / 2, (yAr + yPente) / 2 - 1, zDessus + 0.15);
    // biseau : logo sous le bout du rail, écran tactile à droite
    const lg = Math.hypot(yPente - yAv, zDessus - zAvant), ang = Math.atan2(zDessus - zAvant, yPente - yAv);
    const pente = new THREE.Group();
    pente.position.set((x0 + x1) / 2, (yAv + yPente) / 2, (zAvant + zDessus) / 2); pente.rotation.x = ang;
    pente.translateZ(0.15); corps.add(pente);
    ajout(pente, new THREE.PlaneGeometry(w - 4, lg - 2), new THREE.MeshStandardMaterial({ map: textureBoitierPente(w - 4, lg - 2, xRail - 2), roughness: 0.55, metalness: 0.3, envMap: env }));
    const xe = (cx + 125) - (x0 + x1) / 2;   // centre de l'écran (repère du biseau)
    boite(pente, 88, 62, 1.2, mat.plastique, xe, 0, 0.5);                // cadre de l'écran
    ajout(pente, new THREE.PlaneGeometry(76, 51), mat.ecran, xe, 0, 1.15);
    ajout(pente, new THREE.PlaneGeometry(86, 60), M({ color: 0x000000, metalness: 0, roughness: 0.05, transparent: true, opacity: 0.18, envMapIntensity: 1.6 }), xe, 0, 1.2);
    // ouïes sur les deux flancs, prises USB / carte SD sur le flanc droit, à l'avant
    for (let i = 0; i < 12; i++) boite(corps, 1, 3.2, 22, mat.trou, x0 - 0.1, yAv + 90 + i * 9, zSol + 30);
    for (let i = 0; i < 5; i++) boite(corps, 1, 3.2, 16, mat.trou, x1 + 1.6, yAv + 30 + i * 7, zSol + 22);
    for (let i = 0; i < 5; i++) boite(corps, 1, 3.2, 16, mat.trou, x1 + 1.6, yAv + 100 + i * 7, zSol + 22);
    boite(corps, 1, 13, 5.5, mat.trou, x1 + 1.6, yAv + 75, zSol + 26);
    boite(corps, 1.2, 12, 12, M({ color: 0xd0581e, roughness: 0.5 }), x1 + 1.6, yAv + 88, zSol + 22);
  }

  // ---------------- rail Y posé sur le boîtier (et sur le caisson arrière) : tendeur à l'avant, moteur à l'arrière
  profil(corps, "y", yRail1 - yRail0, 40, 40, cx, (yRail0 + yRail1) / 2, zcR);
  boite(corps, 40, 1.6, 40, mat.plastique, cx, yRail0 - 0.8, zcR);   // embout
  boiteArrondie(corps, 46, 20, 34, 3, mat.plaque, cx, yRail0 - 11, zcR + 2);   // tendeur (surplombe le biseau)
  cyl(corps, 8, 12, mat.plastique, cx, yRail0 - 27, zcR + 2, "y", 20);         // molette du tendeur
  cyl(corps, 6, 2, mat.acier, cx, yRail0 - 33.5, zcR + 2, "y", 16);
  moteur(corps, cx - 46, yRail1 - 19, zcR + 1, "x");
  boite(corps, 3, 46, 46, mat.plaque, cx - 24, yRail1 - 19, zcR + 1);
  boite(corps, 6, yRail1 - yRail0 - 40, 1, mat.courroie, cx, (yRail0 + yRail1) / 2, zRail + 0.5);

  // ---------------- plateau (avance / recule en Y)
  {
    const zCh = -34;                        // dessous de la plaque du chariot (4 mm)
    plaque(litDecor, rectangle(230, 230, { chanfrein: 22 }), 4, mat.aluBrut, cx, cy, zCh);
    for (const a of [-1, 1]) for (const b of [-1, 1]) roueV(litDecor, cx + a * 29, cy + b * 50, zRail - 10, "z", zCh - (zRail - 10) - 5, 1);
    boite(litDecor, 26, 40, 12, mat.plaque, cx, cy, zCh - 6);   // serre-courroie
    plaque(litDecor, rectangle(lx + 5, ly + 5, { chanfrein: 6 }), 3, M({ color: 0x8a9099, metalness: 0.8, roughness: 0.45 }), cx, cy, -4);   // plaque chauffante
    boite(litDecor, lx + 5, ly + 5, 0.8, [mat.plaque, mat.plaque, mat.plaque, mat.plaque, mat.feuille, mat.plaque], cx, cy, -0.4);    // feuille magnétique
    boiteArrondie(litDecor, 36, 10, 0.8, 0.3, mat.plaque, cx, cy - ly / 2 - 5.5, -0.4);    // languette de la feuille
    for (const [a, b] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
      const x = cx + a * (lx / 2 - 8), y = cy + b * (ly / 2 - 8);
      const h = new Helice(new THREE.Vector3(x, y, zCh + 4), new THREE.Vector3(x, y, -4), 4.6, 6);
      ajout(litDecor, new THREE.TubeGeometry(h, 120, 0.7, 6), mat.ressort);
      cyl(litDecor, 1.5, 34, mat.acier, x, y, zCh + 4 - 9, "z", 8);
      molette(litDecor, x, y, zCh - 12);
    }
    boite(litDecor, 30, 6, 10, mat.plastique, cx, cy + ly / 2 + 6, -8);   // sortie du câble de chauffe
    const gaine = new THREE.CatmullRomCurve3([new THREE.Vector3(cx, cy + ly / 2 + 9, -8), new THREE.Vector3(cx, cy + ly / 2 + 40, -20), new THREE.Vector3(cx + 10, cy + ly / 2 + 70, zRail + 8)]);
    ajout(litDecor, new THREE.TubeGeometry(gaine, 20, 4, 10), mat.cable);
  }
  // contour de la zone imprimable
  const bord = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(lx, ly)), new THREE.LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.35 }));
  bord.position.set(cx, cy, 0.05); litDecor.add(bord);

  // ---------------- cadre : 2 montants 20 × 40, traverse haute 20 × 40 entre eux
  profil(corps, "z", zHaut - zBase, 20, 40, xG, yPortique, (zHaut + zBase) / 2);
  profil(corps, "z", zHaut - zBase, 20, 40, xD, yPortique, (zHaut + zBase) / 2);
  profil(corps, "x", xD - xG - 20, 20, 40, cx, yPortique, zHaut - 20);
  for (const x of [xG, xD]) {
    boite(corps, 20, 40, 2, mat.plastique, x, yPortique, zHaut + 1);   // embouts
    const s = x < cx ? 1 : -1;   // équerre triangulaire à l'arrière, côté intérieur
    const e = new THREE.Shape(); e.moveTo(0, 0); e.lineTo(s * 40, 0); e.lineTo(0, -40); e.closePath();
    plaqueXZ(corps, e, 3, mat.plaque, x + s * 10, yPortique + 21.5, zHaut);
  }

  // ---------------- axe Z : une vis trapézoïdale à gauche, moteur posé sur le socle
  const xVis = xG + 30;
  moteur(corps, xVis, yPortique, zBase + 21.5, "z");
  boite(corps, 46, 3, 46, mat.plaque, xVis - 4, yPortique - 22.5, zBase + 21.5);
  cyl(corps, 10, 22, mat.aluBrut, xVis, yPortique, zBase + 52, "z", 20);     // coupleur
  const zVis0 = zBase + 63, zVis1 = zHaut - 50;
  cyl(corps, 4, zVis1 - zVis0, mat.acier, xVis, yPortique, (zVis0 + zVis1) / 2, "z", 16);
  boiteArrondie(corps, 30, 26, 10, 2, mat.plaque, xVis - 4, yPortique, zHaut - 45);   // palier haut

  // ---------------- portique X (monte en Z) : poutre 20 × 40 devant les montants
  const dzP = 42;                         // centre de la poutre, au-dessus de la pointe de la buse
  const yPl = yPortique - 20 - 7;         // plaques d'extrémité (6 mm), juste devant les montants
  const yPoutre = yPl - 3 - 10;           // poutre (20 de profondeur) devant les plaques
  profil(portique, "x", xD - xG + 40, 20, 40, cx, yPoutre, dzP);
  for (const dz of [-10, 10]) boite(portique, xD - xG - 30, 1.2, 6, mat.courroie, cx, yPoutre - 10.8, dzP + dz);
  plaqueXZ(portique, rectangle(82, 108, { rayon: 6 }), 6, mat.plaque, xG + 9, yPl, dzP - 16);   // plaque gauche
  plaqueXZ(portique, rectangle(70, 80, { rayon: 6 }), 6, mat.plaque, xD - 4, yPl, dzP);         // plaque droite
  for (const [x, dz] of [[xG - 18, 26], [xG - 18, -26], [xG + 18, 0], [xD + 18, 26], [xD + 18, -26], [xD - 18, 0]]) {
    roueV(portique, x, yPortique - 10, dzP + dz, "y", 4, -1);
    cyl(portique, 3, 1.2, mat.acier, x, yPl - 3.6, dzP + dz, "y", 12);
  }
  moteur(portique, xG + 6, yPl - 3 - 20, dzP - 44, "y");                       // moteur X sous la poutre
  boite(portique, 22, yPortique - yPl, 12, mat.plaque, xVis, (yPortique + yPl) / 2, dzP - 44);   // support d'écrou
  cyl(portique, 11, 4, mat.laiton, xVis, yPortique, dzP - 36, "z", 24);
  cyl(portique, 7, 14, mat.laiton, xVis, yPortique, dzP - 46, "z", 20);
  boiteArrondie(portique, 18, 22, 26, 3, mat.plaque, xD + 29, yPoutre, dzP);    // tendeur X
  cyl(portique, 7.5, 9, mat.plastique, xD + 42, yPoutre, dzP, "x", 20);

  // ---------------- tête : chariot sur la poutre, coque colorée, ventilateur, hotend 2 entrées → 1 buse
  const yCh = yPoutre - cy - 10 - 8;      // plaque du chariot (5 mm), devant la poutre (repère de la tête)
  plaqueXZ(tete, rectangle(66, 84, { rayon: 6 }), 5, mat.plaque, 0, yCh, dzP + 2);
  for (const [x, dz] of [[-22, 30], [22, 30], [0, -30]]) roueV(tete, x, yPoutre - cy, dzP + dz, "y", 4, -1);
  for (const s of [-1, 1]) boite(tete, 14, 8, 10, mat.plaque, s * 26, yCh + 6, dzP + 12);   // serre-courroies
  // coque
  const yC0 = -24, yC1 = yCh - 2.5, zC0 = 9, zC1 = 57;
  const yC = (yC0 + yC1) / 2, zC = (zC0 + zC1) / 2;
  boiteArrondie(tete, 46, yC1 - yC0, zC1 - zC0, 4, mat.coque, 0, yC, zC);
  // ventilateur du radiateur en façade
  cyl(tete, 17.5, 1, mat.trou, 3, yC0 - 0.2, zC + 1, "y", 40);
  ajout(tete, new THREE.TorusGeometry(18, 1.1, 8, 40), mat.coque, 3, yC0 - 0.3, zC + 1).rotation.x = Math.PI / 2;
  for (let i = 0; i < 7; i++) {
    const p = boite(tete, 2.4, 0.6, 11, mat.plastique, 0, 0, 0);
    p.geometry.translate(0, 0, 9); p.position.set(3, yC0 - 0.6, zC + 1);
    p.rotation.set(0, (i / 7) * Math.PI * 2, 0); p.rotateZ(0.35);
  }
  cyl(tete, 6.5, 1.2, mat.plastique, 3, yC0 - 0.8, zC + 1, "y", 20);
  cyl(tete, 4, 1.3, mat.plastiqueGris, 3, yC0 - 0.9, zC + 1, "y", 16);
  // étiquette « CAUTION HOT » verticale à gauche de la façade
  ajout(tete, new THREE.PlaneGeometry(8.5, 34), new THREE.MeshStandardMaterial({ map: textureEtiquette(), roughness: 0.6 }), -18.5, yC0 - 0.15, zC + 1).rotation.x = Math.PI / 2;
  // ouïes : dessus et flanc droit
  for (let i = 0; i < 6; i++) boite(tete, 2, yC1 - yC0 - 16, 0.6, mat.trou, -12 + i * 5, yC, zC1 + 0.05);
  for (let i = 0; i < 5; i++) boite(tete, 0.6, 2, 14, mat.trou, 23.05, yC0 + 8 + i * 5, zC + 10);
  // conduit de soufflage sous la coque
  boiteArrondie(tete, 30, 12, 6, 2, mat.plastique, -6, yC0 + 10, zC0 - 1);
  // pièce tournée d'axe Z : profil [[rayon, z], …] (de bas en haut), seg facettes (6 = six-pans)
  const tourne = (parent, profil, m, seg = 40, x = 0, y = 0, z = 0) => {
    const geo = new THREE.LatheGeometry(profil.map(([r, h]) => new THREE.Vector2(r, h)), seg);
    geo.rotateX(Math.PI / 2);
    if (seg === 6) geo.rotateZ(Math.PI / 6);
    return ajout(parent, geo, m, x, y, z);
  };
  const laitonPlat = M({ color: 0xd8a84a, metalness: 1.0, roughness: 0.3, flatShading: true });
  // palpeur de nivellement (capteur inductif M12) sur le flanc droit : corps noir fileté, tenu par une équerre et deux
  // écrous, face de détection 2,5 mm au-dessus de la pointe de la buse, petite LED en haut
  const xP = 31, yP = yC - 4, zP0 = 2.5, hP = 30;
  const matCapteur = M({ color: 0x15171a, metalness: 0.55, roughness: 0.35 });
  tourne(tete, [[0, 0], [5.4, 0], [5.6, 0.4], [5.6, 2.4], [6, 2.6]], M({ color: 0x3a3d42, metalness: 0.1, roughness: 0.7 }), 40, xP, yP, zP0);
  const filets = [[0, 0], [6, 0]];
  for (let k = 0; k < 26; k++) { const z = 3 + k * 1; filets.push([6, z], [5.75, z + 0.5]); }
  filets.push([6, hP], [0, hP]);
  tourne(tete, filets, matCapteur, 40, xP, yP, zP0);
  cyl(tete, 1.1, 1.2, M({ color: 0xff5a36, emissive: 0xff3a1a, emissiveIntensity: 0.6 }), xP - 4, yP - 4, zP0 + hP - 1.5, "z", 12);
  const zEq = 22;                                                                       // équerre vissée sur la coque
  const ecrou = M({ color: 0xc9ced4, metalness: 1, roughness: 0.3, flatShading: true });
  boite(tete, xP - 23 + 7, 16, 2.5, mat.plaque, (23 + xP + 7) / 2, yP, zEq);
  boite(tete, 2.5, 16, 14, mat.plaque, 23 + 1.25, yP, zEq + 5.75);
  for (const dz of [-2.4, 2.4]) tourne(tete, [[6, -1.2], [8.6, -1.2], [9.2, -0.6], [9.2, 0.6], [8.6, 1.2], [6, 1.2]], ecrou, 6, xP, yP, zEq + dz);
  // hotend : bloc de chauffe alu (cartouche chauffante, thermistance, vis de serrage), buse laiton
  const zB0 = 5.6, hB = 10;
  boiteArrondie(tete, 20, 16, hB, 1, mat.aluBrut, 0, 0, zB0 + hB / 2);
  cyl(tete, 3, 24, mat.acier, 3, 1, zB0 + 3.2, "x", 24);                                // cartouche (dépasse des deux côtés)
  for (const [dy, c] of [[-1, 0xd8d8d8], [1, 0xd8d8d8]]) {                              // ses fils (gaine fibre de verre)
    const p0 = new THREE.Vector3(15, 1 + dy * 0.9, zB0 + 3.2);
    ajout(tete, new THREE.TubeGeometry(new THREE.CatmullRomCurve3([p0, p0.clone().add(new THREE.Vector3(4, 0, 2)), p0.clone().add(new THREE.Vector3(5, -2, 12))]), 16, 0.6, 6), M({ color: c, roughness: 0.8 }));
  }
  cyl(tete, 1.6, 4, mat.acier, -11.5, -3.5, zB0 + 7, "x", 16);                           // thermistance
  cyl(tete, 2.2, 1.6, mat.acier, -4, -8.6, zB0 + 7.5, "y", 6);                            // vis de serrage (tête 6 pans creux)
  cyl(tete, 1, 0.6, mat.trou, -4, -9.3, zB0 + 7.5, "y", 6);
  // buse : six-pans chanfreiné de 7 mm sur plats, cône, pointe percée de 0,4 mm
  tourne(tete, [[2.9, 2.6], [3.6, 2.6], [4.04, 3.0], [4.04, 5.2], [3.6, zB0], [2.9, zB0]], laitonPlat, 6);
  tourne(tete, [[0.22, 0], [0.55, 0], [0.75, 0.15], [2.4, 2.2], [2.9, 2.6], [2.9, 2.7]], mat.laiton, 48);
  cyl(tete, 0.22, 0.2, mat.trou, 0, 0, 0.05, "z", 12);
  // raccords rapides des 2 entrées, sur le dessus
  const raccordsTete = [];
  const entrees = [-8, 8].map((x) => {
    const g = new THREE.Group(); tete.add(g); raccordsTete.push(g);
    cyl(g, 4, 6, mat.laiton, x, 2, zC1 + 3, "z", 6);
    cyl(g, 4.6, 3, mat.plastique, x, 2, zC1 + 7.5, "z", 16);
    return new THREE.Vector3(x, 2, zC1 + 9);
  });

  // ---------------- extrudeurs (×2) aux deux bouts de la traverse haute : corps posé dessus, moteur suspendu derrière
  const extrudeurs = [], entreesExt = [], groupesExt = [];   // groupesExt : masqué en mode 1 extrudeur
  const matExt = M({ color: 0x25282d, metalness: 0.05, roughness: 0.4 });
  for (const [i, s] of [[0, -1], [1, 1]]) {   // s : côté extérieur
    const xe = (i ? xD : xG) - s * 63, ye = yPortique + 33;
    const ge = new THREE.Group(); corps.add(ge); groupesExt.push(ge);
    boite(ge, 50, 62, 3, mat.plaque, xe, yPortique + 21, zHaut + 1.5);           // équerre sur la traverse
    boite(ge, 50, 3, 26, mat.plaque, xe, yPortique + 11.5, zHaut - 12);
    moteur(ge, xe, ye, zHaut - 20, "z", 40);                                   // arbre vers le haut, dans le corps
    boiteArrondie(ge, 42, 44, 30, 3, matExt, xe, ye, zHaut + 18);
    cyl(ge, 15, 1, mat.aluBrut, xe + s * 4, ye + 2, zHaut + 33.4, "z", 36);    // grand pignon (fenêtre du dessus)
    cyl(ge, 4, 1.4, mat.acier, xe + s * 4, ye + 2, zHaut + 33.8, "z", 12);
    boite(ge, 6, 28, 22, mat.plastiqueGris, xe + s * 23, ye - 2, zHaut + 20);  // levier presseur
    cyl(ge, 2, 24, mat.acier, xe + s * 32, ye - 12, zHaut + 28, "x", 10);       // vis de serrage + ressort + molette
    ajout(ge, new THREE.TubeGeometry(new Helice(new THREE.Vector3(xe + s * 26, ye - 12, zHaut + 28), new THREE.Vector3(xe + s * 38, ye - 12, zHaut + 28), 3.2, 6), 60, 0.5, 5), mat.acier);
    cyl(ge, 5.5, 6, mat.plastique, xe + s * 45, ye - 12, zHaut + 28, "x", 18);
    for (const [dy, d] of [[-24, -1], [24, 1]]) {                                  // raccords : sortie Bowden devant, entrée derrière
      cyl(ge, 4, 6, mat.laiton, xe - s * 6, ye + dy, zHaut + 18, "y", 6);
      cyl(ge, 4.6, 3, mat.plastique, xe - s * 6, ye + dy + d * 4.5, zHaut + 18, "y", 16);
    }
    extrudeurs.push(new THREE.Vector3(xe - s * 6, ye - 30, zHaut + 18));
    entreesExt.push(new THREE.Vector3(xe - s * 6, ye + 30, zHaut + 18));
  }
  boite(corps, 14, 10, 12, mat.plastique, cx, yPortique - 15, zHaut - 30);   // serre-câble de la tête

  // ---------------- bobines : bras inclinés vers l'arrière, vissés sur les longerons, axe vers l'extérieur,
  // capteur de fin de filament en haut du bras
  const bobines = [], brins = [];
  const lBras = 340, tAxe = 150, incl = 0.35;   // longueur du bras, hauteur de l'axe le long du bras, inclinaison (rad)
  for (const [i, s] of [[0, -1], [1, 1]]) {
    const bras = new THREE.Group();
    bras.position.set((i ? xD : xG) + s * 21.5, yArr - 45, zBase - 30); bras.rotation.x = -incl;
    corps.add(bras);
    boiteArrondie(bras, 3, 40, lBras, 1.2, mat.plaque, 0, 0, lBras / 2 - 20);
    for (const dz of [-8, 8]) vis(bras, s * 2, 0, dz - 12, "x");
    cyl(bras, 7, 95, mat.aluBrut, s * 49, 0, tAxe, "x", 20);                     // axe de bobine
    boite(bras, 8, 34, 8, mat.plastique, s * 99, 0, tAxe);                         // poignée en T
    boiteArrondie(bras, 22, 26, 24, 3, mat.plastique, s * 13, 0, lBras - 30);      // capteur
    cyl(bras, 1.6, 1, mat.pastille, s * 24.3, -6, lBras - 26, "x", 10);
    const b = new THREE.Group();
    const flasque = M({ color: 0x15171a, metalness: 0.05, roughness: 0.4 });
    for (const t of [-1, 1]) cyl(b, 100, 4, flasque, t * 33, 0, 0, "x", 64);
    const fil = M({ color: 0xffffff, map: textureBobine(), roughness: 0.45, metalness: 0.0 });
    const enroulement = cyl(b, 88, 62, fil, 0, 0, 0, "x", 64);
    cyl(b, 28, 64, M({ color: 0x0d0e10, roughness: 0.7 }), 0, 0, 0, "x", 32);
    b.position.set(s * 44, 0, tAxe); bras.add(b);
    bobines.push({ groupe: b, bras, enroulement, flasque });
    // brin : haut de la bobine → capteur → entrée (arrière) de l'extrudeur
    bras.updateMatrix();
    const L = (x, y, z) => new THREE.Vector3(x, y, z).applyMatrix4(bras.matrix);
    const e = entreesExt[i];
    const courbe = new THREE.CatmullRomCurve3([
      L(s * 30, -20, tAxe + 86), L(s * 13, 0, lBras - 48), L(s * 13, 0, lBras - 12),
      L(s * 13, -10, lBras + 30), e.clone().add(new THREE.Vector3(0, 40, 10)), e,
    ]);
    brins.push(ajout(corps, new THREE.TubeGeometry(courbe, 80, 0.9, 6), M({ color: 0xffffff, roughness: 0.3 })));
  }

  // ---------------- tubes Bowden, câble de la tête et câble spiralé (recalculés quand la tête bouge)
  let mobiles = [], nExt = 2;   // mobiles[0..1] : tubes Bowden des extrudeurs 1 et 2
  const ancrage = new THREE.Vector3(xG - 22, yPoutre + 4, zBase - 8);
  boite(corps, 3, 14, 18, mat.plastique, xG - 21.5, yPoutre + 4, zBase - 8);   // prise du câble spiralé
  let tubesPerimes = false;
  function majTubes() {
    if (!corps.visible) { tubesPerimes = true; return; }   // imprimante cachée : recalcul au prochain affichage
    tubesPerimes = false;
    for (const t of mobiles) { grp.remove(t); t.geometry.dispose(); }
    const T = tete.position, z = portique.position.z;
    mobiles = extrudeurs.map((a, i) => {
      const s = i ? 1 : -1, b = entrees[i].clone().add(T);
      const c = new THREE.CatmullRomCurve3([a, a.clone().add(new THREE.Vector3(0, -60, 25)),
        b.clone().add(new THREE.Vector3(s * 25, -15, 120)), b.clone().add(new THREE.Vector3(s * 3, 0, 22)), b]);
      return new THREE.Mesh(new THREE.TubeGeometry(c, 48, 2, 10), mat.tube);
    });
    // câble de la tête : du serre-câble de la traverse au dos de la coque
    const h = new THREE.Vector3(T.x - 14, T.y + yCh - 4, T.z + 60), p = new THREE.Vector3(cx, yPortique - 15, zHaut - 36);
    const c = new THREE.CatmullRomCurve3([p, p.clone().add(new THREE.Vector3(0, -6, -40)), h.clone().add(new THREE.Vector3(-20, 0, 90)), h.clone().add(new THREE.Vector3(0, 0, 25)), h]);
    mobiles.push(new THREE.Mesh(new THREE.TubeGeometry(c, 48, 3, 10), mat.cable));
    // câble spiralé : bas de la plaque gauche du portique → prise sur le socle
    const haut = new THREE.Vector3(xG - 22, yPoutre + 4, z + dzP - 70);
    mobiles.push(new THREE.Mesh(new THREE.TubeGeometry(new Helice(haut, ancrage.clone().add(new THREE.Vector3(0, 0, 10)), 5.5, 34), 34 * 14, 1.5, 6), mat.cable));
    for (const m of mobiles) grp.add(m);
    visibiliteTubes();
  }
  // rester cachés si l'imprimante l'est ; pas de tube Bowden pour un extrudeur absent
  function visibiliteTubes() { mobiles.forEach((m, i) => (m.visible = corps.visible && (i >= 2 || i < nExt))); }

  const etat = { bouge: true };
  // place la buse en (x, y, z) du plateau : la tête se déplace en X, le portique en Z, le plateau en Y
  function placerTete(x, y, z) {
    const yLit = etat.bouge ? cy - y : 0;
    lit.position.y = yLit;
    tete.position.set(x, cy, z);
    if (!etat.bouge) tete.position.y = y;
    portique.position.set(0, 0, z);
    majTubes();
  }
  // le plateau suit la tête (comme la vraie machine) seulement quand l'imprimante est affichée
  function montrer(on) {
    corps.visible = portique.visible = tete.visible = on;
    etat.bouge = on;
    visibiliteTubes();
    if (on && tubesPerimes) majTubes();
    if (!on) lit.position.y = 0;
  }
  // n = nombre d'extrudeurs montés : 1 → la machine n'a que l'extrudeur 1 (pas d'extrudeur 2, de Bowden 2, de raccord 2
  // sur la tête ni de bras de bobine 2) ; 2 → les deux, chaque bobine de sa couleur (toujours opaque)
  function couleursFilaments(couleurs, n) {
    nExt = n;
    visibiliteTubes();
    bobines.forEach((b, i) => {
      const monte = i < n;
      b.bras.visible = monte; brins[i].visible = monte;
      groupesExt[i].visible = monte; raccordsTete[i].visible = monte;
      b.enroulement.material.color.set(couleurs[i] || "#888");
      brins[i].material.color.set(couleurs[i] || "#888");
    });
  }
  couleursFilaments(["#3FA7FF", "#FF8A3D"], 1);
  placerTete(cx, cy, 80);
  return { grp, lit, litDecor, placerTete, montrer, couleursFilaments, cadreCamera: { centre: [cx, cy + 30, 120] } };
}
