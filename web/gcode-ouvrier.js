// gcode-ouvrier.js — lit un G-code dans une tâche de fond (Web Worker) : la fenêtre ne se fige plus pendant
// la lecture de 60 Mo de G-code (maquette en kit). Renvoie des tableaux compacts (Float32Array…), transférés sans copie.
//
// Message reçu : { id, url } ou { id, texte }. Réponse : { id, gc } ou { id, erreur }.
// gc = { segs: { type: { pos, couche, outil, fins } }, trajets, trajetsFins, couchesZ, nCouches, changements, stats }
//
// Allègement : les petits segments presque alignés (courbes découpées finement par Orca, gyroïde…) sont fusionnés
// quand aucun point intermédiaire ne s'écarte de plus de TOL du trait fusionné : 25 à 50 % de segments en moins
// à dessiner, écart invisible (le trait fait 0,42 mm de large).
const TOL = 0.08, TOL2 = TOL * TOL, MAX_RUN = 48;

class Tampon {           // tableau typé qui grandit
  constructor(Type, n = 1 << 16) { this.Type = Type; this.a = new Type(n); this.n = 0; }
  agrandir(k) {
    if (this.n + k <= this.a.length) return;
    let t = this.a.length * 2; while (t < this.n + k) t *= 2;
    const b = new this.Type(t); b.set(this.a.subarray(0, this.n)); this.a = b;
  }
  push1(v) { this.agrandir(1); this.a[this.n++] = v; }
  push6(a, b, c, d, e, f) {
    this.agrandir(6); const x = this.a, n = this.n;
    x[n] = a; x[n + 1] = b; x[n + 2] = c; x[n + 3] = d; x[n + 4] = e; x[n + 5] = f; this.n = n + 6;
  }
  fin() { return this.a.slice(0, this.n); }
}

function finsParCouche(couches, n, nCouches) {
  const fins = new Uint32Array(nCouches);
  let j = 0;
  for (let k = 0; k < nCouches; k++) { while (j < n && couches[j] <= k) j++; fins[k] = j; }
  return fins;
}

function lire(texte) {
  const segs = {};
  const trajets = new Tampon(Float32Array), trajetsCouche = new Tampon(Uint32Array);
  const couchesZ = [];
  let x = 0, y = 0, z = 0, e = 0, relE = true, relPos = false, type = "Custom", couche = -1, outil = 0, changements = 0;
  let brut = 0;

  // ---- segment d'extrusion en cours de fusion : de A à B, points intermédiaires dans run
  let s = null, ax = 0, ay = 0, az = 0, bx = 0, by = 0, bz = 0, actif = false, rc = 0, ro = 0;
  const run = new Float64Array(MAX_RUN * 3); let nr = 0;
  const vider = () => {
    if (!actif) return;
    s.pos.push6(ax, ay, az, bx, by, bz); s.couche.push1(rc); s.outil.push1(ro);
    actif = false; nr = 0;
  };
  const tient = (cx, cy, cz) => {      // A→C passe à moins de TOL de tous les points intermédiaires et de B ?
    const dx = cx - ax, dy = cy - ay, dz = cz - az, L2 = dx * dx + dy * dy + dz * dz;
    if (L2 < 1e-12) return false;
    const essai = (px, py, pz) => {
      const t = ((px - ax) * dx + (py - ay) * dy + (pz - az) * dz) / L2;
      if (t <= 0 || t >= 1) return false;
      const qx = ax + t * dx - px, qy = ay + t * dy - py, qz = az + t * dz - pz;
      return qx * qx + qy * qy + qz * qz <= TOL2;
    };
    for (let k = 0; k < nr; k++) if (!essai(run[k * 3], run[k * 3 + 1], run[k * 3 + 2])) return false;
    return essai(bx, by, bz);
  };
  const extrusion = (x0, y0, z0, x1, y1, z1) => {
    brut++;
    const c = couche < 0 ? 0 : couche;
    if (actif && s === segs[type] && rc === c && ro === outil && x0 === bx && y0 === by && z0 === bz
        && nr < MAX_RUN && tient(x1, y1, z1)) {
      run[nr * 3] = bx; run[nr * 3 + 1] = by; run[nr * 3 + 2] = bz; nr++;
      bx = x1; by = y1; bz = z1;
      return;
    }
    vider();
    s = segs[type] || (segs[type] = { pos: new Tampon(Float32Array), couche: new Tampon(Uint32Array), outil: new Tampon(Uint8Array) });
    ax = x0; ay = y0; az = z0; bx = x1; by = y1; bz = z1; rc = c; ro = outil; actif = true; nr = 0;
  };
  const vide = (x0, y0, z0, x1, y1, z1) => {
    vider();
    trajets.push6(x0, y0, z0, x1, y1, z1); trajetsCouche.push1(couche < 0 ? 0 : couche);
  };

  // ---- lecture ligne par ligne, sans découper le texte en millions de petites chaînes
  const L = texte.length;
  let i = 0;
  // nombre à la position j (signe, décimales) ; renvoie NaN si rien
  let fin = 0;
  const nombre = (j) => {
    let neg = false, v = 0, vu = false, c = texte.charCodeAt(j);
    if (c === 45) { neg = true; j++; } else if (c === 43) j++;
    while (j < L) { c = texte.charCodeAt(j); if (c < 48 || c > 57) break; v = v * 10 + (c - 48); j++; vu = true; }
    if (c === 46) {
      j++; let f = 0.1;
      while (j < L) { c = texte.charCodeAt(j); if (c < 48 || c > 57) break; v += (c - 48) * f; f *= 0.1; j++; vu = true; }
    }
    fin = j;
    return vu ? (neg ? -v : v) : NaN;
  };
  while (i < L) {
    let j = texte.indexOf("\n", i); if (j < 0) j = L;
    const c0 = texte.charCodeAt(i);
    if (c0 === 59) {                                           // ';' commentaire
      if (texte.startsWith(";LAYER_CHANGE", i)) { vider(); couche++; couchesZ[couche] = z; }
      else if (texte.startsWith(";Z:", i)) couchesZ[Math.max(couche, 0)] = parseFloat(texte.slice(i + 3, j));
      else if (texte.startsWith(";TYPE:", i)) { vider(); type = texte.slice(i + 6, j).trim(); }
      i = j + 1; continue;
    }
    if (c0 === 71 || c0 === 103) {                             // G
      const g = nombre(i + 1);
      if (g === 0 || g === 1 || g === 2 || g === 3) {
        let nx = x, ny = y, nz = z, de = 0, I = 0, J = 0, aE = false, k = fin;
        while (k < j) {
          const c = texte.charCodeAt(k);
          if (c === 59) break;                                  // commentaire en fin de ligne
          if (c === 32 || c === 9 || c === 13) { k++; continue; }
          const v = nombre(k + 1);
          if (!Number.isNaN(v)) {
            switch (c | 32) {                                   // minuscule
              case 120: nx = relPos ? x + v : v; break;         // x
              case 121: ny = relPos ? y + v : v; break;         // y
              case 122: nz = relPos ? z + v : v; break;         // z
              case 101: aE = true; if (relE) de = v; else { de = v - e; e = v; } break;   // e
              case 105: I = v; break;                           // i
              case 106: J = v; break;                           // j
            }
          }
          k = Math.max(fin, k + 1);
        }
        const extrude = aE && de > 1e-6;
        if (nx !== x || ny !== y || nz !== z) {
          if (g === 2 || g === 3) {
            // arc : découpé en petits segments (puis fusionnés s'ils sont presque droits)
            const cx = x + I, cy = y + J, r = Math.hypot(I, J);
            let a0 = Math.atan2(y - cy, x - cx), a1 = Math.atan2(ny - cy, nx - cx);
            if (g === 2 && a1 >= a0) a1 -= 2 * Math.PI;
            if (g === 3 && a1 <= a0) a1 += 2 * Math.PI;
            const n = Math.max(2, Math.ceil((Math.abs(a1 - a0) * r) / 1.0));
            let px = x, py = y, pz = z;
            for (let q = 1; q <= n; q++) {
              const a = a0 + ((a1 - a0) * q) / n;
              const qx = cx + r * Math.cos(a), qy = cy + r * Math.sin(a), qz = z + ((nz - z) * q) / n;
              if (extrude) extrusion(px, py, pz, qx, qy, qz); else vide(px, py, pz, qx, qy, qz);
              px = qx; py = qy; pz = qz;
            }
          } else if (extrude) extrusion(x, y, z, nx, ny, nz);
          else vide(x, y, z, nx, ny, nz);
        } else if (aE && !extrude) vider();                    // rétraction sur place : fin du trait
        x = nx; y = ny; z = nz;
      } else if (g === 90) relPos = false;
      else if (g === 91) relPos = true;
      else if (g === 92) {
        const k = texte.indexOf("E", i);
        if (k >= 0 && k < j) { const v = nombre(k + 1); if (!Number.isNaN(v)) e = v; }
      }
      i = j + 1; continue;
    }
    if (c0 === 77 || c0 === 109) {                             // M82 / M83
      const m = nombre(i + 1);
      if (m === 83) relE = true; else if (m === 82) relE = false;
      i = j + 1; continue;
    }
    if (c0 === 84 || c0 === 116) {                             // T0, T1 : changement de filament
      const n = nombre(i + 1);
      if (!Number.isNaN(n)) { vider(); if (n !== outil) changements++; outil = n; }
    }
    i = j + 1;
  }
  vider();
  const nCouches = Math.max(couche + 1, 1);
  const sortie = {}, transferts = [];
  let total = 0;
  for (const [t, v] of Object.entries(segs)) {
    const pos = v.pos.fin(), cou = v.couche.fin(), out = v.outil.fin();
    const fins = finsParCouche(cou, cou.length, nCouches);
    sortie[t] = { pos, couche: cou, outil: out, fins };
    transferts.push(pos.buffer, cou.buffer, out.buffer, fins.buffer);
    total += cou.length;
  }
  const tr = trajets.fin(), trc = trajetsCouche.fin();
  const trajetsFins = finsParCouche(trc, trc.length, nCouches);
  transferts.push(tr.buffer, trajetsFins.buffer);
  return {
    gc: { segs: sortie, trajets: tr, trajetsFins, couchesZ, nCouches, changements,
          stats: { brut, dessines: total } },
    transferts,
  };
}

self.onmessage = async (ev) => {
  const { id, url, texte } = ev.data;
  try {
    let t = texte;
    if (t == null) {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`G-code introuvable (${r.status})`);
      t = await r.text();
    }
    const { gc, transferts } = lire(t);
    self.postMessage({ id, gc }, transferts);
  } catch (e) {
    self.postMessage({ id, erreur: String(e?.message || e) });
  }
};
