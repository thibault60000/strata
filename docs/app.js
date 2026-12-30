(() => {
  const REPO = "https://github.com/thibault60000/strata";
  const SHOTS = "screenshots/";
  const $ = (id) => document.getElementById(id);

  // The nine construction steps of models/support_trofeo_r9.py
  const STEPS = [
    ["MOZA R9 base", "Base Moza R9"],
    ["Closed triangle profile", "Profil fermé en triangle"],
    ["Reinforcing fillets", "Congés de renfort"],
    ["M3 mounting holes", "Vis de fixation M3"],
    ["Ventilation openings", "Ouvertures d'aération"],
    ["Side stops", "Butées latérales"],
    ["Bed-side chamfer", "Chanfrein côté plateau"],
    ["Trofeo 11.3 screen", "Écran Trofeo 11.3"],
    ["Finished part", "Terminé"],
  ];

  const VIEWS = [
    { id: "build", en: ["Live build"], fr: ["Construction"] },
    { id: "exploded", src: "02-trofeo-exploded.png",
      en: ["Exploded view", "Spread the assembly with one slider to see how the parts go together."],
      fr: ["Vue éclatée", "Écarte l'assemblage d'un curseur pour voir comment les pièces s'emboîtent."] },
    { id: "section", src: "03-trofeo-section.png",
      en: ["Cross-section", "Cut through the part to check wall thickness and the clearance around the screen."],
      fr: ["Coupe", "Tranche la pièce pour contrôler les parois et le jeu autour de l'écran."] },
    { id: "print", src: "05-trofeo-print-mode.png",
      en: ["Print preview", "620 layers, 143 g of PLA and 12 h 24 min, computed by Orca Slicer."],
      fr: ["Impression", "620 couches, 143 g de PLA et 12 h 24, calculés par Orca Slicer."] },
  ];

  const MOUNT = [
    { id: "assembled",
      en: ["On the wheelbase", "The base and the screen are modeled as reference objects, so the fit is checked before printing."],
      fr: ["Monté sur la base", "La base et l'écran sont modélisés comme objets de référence : l'ajustement se vérifie avant d'imprimer."] },
    { id: "bracket",
      en: ["Printed parts", "One bracket and two side stops. The openings let the wheelbase cool down."],
      fr: ["Pièces imprimées", "Un support et deux butées. Les ouvertures laissent la base refroidir."] },
    { id: "exploded",
      en: ["Snap-in stops", "The stops slide into the back of the rail and click into place. Lift the tab to remove them."],
      fr: ["Butées clipsées", "Les butées glissent au dos du rail jusqu'au clic. Soulève la languette pour les retirer."] },
    { id: "profile",
      en: ["Side profile", "A single closed triangle, printed on its side so the load stays within the layers."],
      fr: ["Profil", "Un seul triangle fermé, imprimé sur le flanc pour que l'effort reste dans le plan des couches."] },
  ];

  const CMDS = {
    win: `git clone ${REPO}.git\ncd strata\n.\\install.bat\n.\\start.bat`,
    cli: `git clone ${REPO}.git\ncd strata\npython3 -m venv .venv && source .venv/bin/activate\npip install -r requirements.txt\ncp config.example.json config.json\npython -m engine.server`,
  };

  // English lives in index.html; only French is listed here.
  const FR = {
    "nav.preview": "Aperçu", "nav.features": "Fonctions", "nav.mount": "Support Trofeo", "nav.code": "Code", "nav.ui": "Interface", "nav.install": "Installer",
    "hero.eyebrow": "Open source · MIT · tourne sur ton PC",
    "hero.title": "Décris ta pièce. Regarde-la <span>se construire</span>, étape par étape.",
    "hero.sub": "STRATA est un atelier de CAO et d'impression 3D piloté par Claude Code. Demande un support, un boîtier ou une équerre, suis sa construction en direct, vérifie l'ajustement, puis découpe avec Orca Slicer.",
    "hero.install": "Installer STRATA", "hero.gh": "Voir sur GitHub",
    "hero.m1": "Installateur Windows, installation manuelle ailleurs", "hero.m2": "Interface en français et en anglais", "hero.m3": "Fonctionne aussi sans Claude ni Orca",
    "strip.in": "Import", "strip.out": "Export",
    "feat.kicker": "De l'idée au plateau",
    "feat.title": "Repère l'erreur à l'écran, pas après 12 heures d'impression",
    "feat.desc": "Chaque outil répond à une question avant de dépenser du filament : est-ce que ça rentre, et est-ce que ça tient ?",
    "f1.tag": "Construction", "f1.title": "Chaque opération apparaît en direct",
    "f1.desc": "Enregistre le fichier et la pièce se reconstruit dans la vue 3D. Reviens à n'importe quelle étape ou rejoue toute la construction.",
    "f2.tag": "Contrôle", "f2.title": "Coupe, vue éclatée, mesures",
    "f2.desc": "Coupe en X, Y ou Z, écarte les pièces et mesure entre deux sommets. Une collision ou une pièce trop grande pour le plateau déclenche une alerte.",
    "f3.tag": "Impression", "f3.title": "Orca Slicer travaille en arrière-plan",
    "f3.desc": "Vois la durée, le poids de filament et chaque couche de G-code sur ton imprimante en 3D, avec un ou deux filaments.",
    "f4.tag": "Assistant", "f4.title": "Claude Code dans l'atelier",
    "f4.desc": "Demande une modification avec tes mots depuis le panneau latéral. Il utilise ta propre connexion Claude Code et affiche chacune de ses actions.",
    "f5.tag": "Paramètres", "f5.title": "Un curseur pour chaque cote",
    "f5.desc": "Un paramètre déclaré en Python devient un curseur. Change une épaisseur ou un angle, la pièce suit.",
    "f6.tag": "Bibliothèque", "f6.title": "Pars d'un modèle existant",
    "f6.desc": "Cherche des modèles gratuits sur Printables ou dépose ton fichier. Une pièce plus grande que le plateau peut être découpée en kit goupillé.",
    "mount.kicker": "Exemple inclus · imprimable en 3D",
    "mount.title": "Un support Trofeo Vision 11.3″ pour MOZA R9",
    "mount.desc": "Conçu dans STRATA pour un vrai poste de sim-racing. Il fixe l'écran Thermalright sur la base avec les deux trous M3 déjà prévus par MOZA.",
    "mount.p1": "16 paramètres", "mount.p2": "0 support",
    "mount.k1": "Fixation", "mount.v1": "2 × M3×8, entraxe 90 mm",
    "mount.k2": "Structure", "mount.v2": "Triangle fermé, incliné à 10°",
    "mount.k3": "Maintien de l'écran", "mount.v3": "2 butées clipsées, sans vis",
    "mount.k4": "Découpe", "mount.v4": "0,2 mm · 4 parois · 15 %",
    "mount.k5": "Durée", "mount.v5": "12 h 24 sur Wanhao D12",
    "mount.dl": "Télécharger le 3MF", "mount.src": "Lire le code du modèle", "mount.simhub": "Trofeo SimHub, le tableau de bord de cet écran",
    "code.kicker": "Dis-le ou écris-le", "code.title": "Une pièce, c'est un fichier Python lisible",
    "code.desc": "Claude écrit le même fichier que toi. Modifie-le à la main, bouge un curseur ou demande un changement : les trois agissent sur le même modèle.",
    "chat.1": "Un clip de câble de 40 mm pour bureau, avec un trou M3 fraisé.",
    "chat.2": "Je pars d'un bloc arrondi, puis j'ajoute le trou M3. Largeur et épaisseur sont des curseurs.",
    "chat.3": "Passe-le à 60 mm de large.", "chat.4": "C'est fait. La pièce est reconstruite, aucune alerte.",
    "ui.kicker": "À ton goût", "ui.title": "Cinq thèmes, deux langues, ton imprimante",
    "ui.desc": "Choisis un thème et une couleur d'accent, règle ton plateau, ta buse et le chemin d'Orca Slicer. Tout est dans une seule fenêtre.",
    "ui.s1": "Thème Studio, interface en français", "ui.s2": "Apparence et imprimante",
    "inst.kicker": "Python 3.10 à 3.14", "inst.title": "Installer STRATA",
    "inst.s1t": "Récupère le code", "inst.s1d": "Clone le dépôt, ou télécharge-le en ZIP depuis GitHub.",
    "inst.s2t": "Lance l'installateur", "inst.s2d": "Sous Windows, install.bat prépare tout dans le dossier et ajoute un raccourci sur le Bureau.",
    "inst.s3t": "Ouvre l'exemple Trofeo", "inst.s3d": "Choisis-le dans la liste des modèles et bouge un curseur. Ajoute Orca Slicer pour découper et Claude Code pour concevoir en discutant.",
    "inst.opt1": "Facultatif, pour découper", "inst.opt2": "Facultatif, pour discuter",
    "foot.copy": "STRATA est open source sous licence MIT.", "foot.issues": "Signaler un problème", "foot.license": "Licence",
  };
  const UI = {
    en: { play: "▶ Replay", pause: "❚❚ Pause", copy: "Copy", copied: "Copied", step: "Step", zoom: "Enlarge image" },
    fr: { play: "▶ Rejouer", pause: "❚❚ Pause", copy: "Copier", copied: "Copié", step: "Étape", zoom: "Agrandir l'image" },
  };

  const EN = {};
  document.querySelectorAll("[data-i18n]").forEach((el) => { EN[el.dataset.i18n] = el.innerHTML; });

  let lang = "en", view = "build", step = STEPS.length - 1, timer = null, mount = "assembled", cmd = "win";
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const stepSrc = (i) => `${SHOTS}steps/${i + 1}.webp`;

  function tabs(host, items, active, pick) {
    host.replaceChildren(...items.map((it) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "tab-btn" + (it.id === active ? " active" : "");
      b.setAttribute("aria-pressed", it.id === active);
      b.textContent = it[lang][0];
      b.addEventListener("click", () => { pick(it.id); [...host.children].find((x) => x.classList.contains("active"))?.focus(); });
      return b;
    }));
  }

  const leds = STEPS.map((_, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.append(document.createElement("i"));
    b.addEventListener("click", () => { stop(); view = "build"; step = i; renderScreen(); });
    $("leds").append(b);
    return b;
  });

  function renderFrame() {
    const v = VIEWS.find((x) => x.id === view), build = view === "build";
    const title = build ? `${UI[lang].step} ${step + 1}/${STEPS.length}` : v[lang][0];
    const desc = build ? STEPS[step][lang === "fr" ? 1 : 0] : v[lang][1];
    $("screen-img").src = build ? stepSrc(step) : SHOTS + v.src;
    $("screen-img").alt = `STRATA — ${title}, ${desc}`;
    $("screen-title").textContent = title;
    $("screen-desc").textContent = desc;
    $("play").hidden = !build;
    $("play").textContent = timer ? UI[lang].pause : UI[lang].play;
    leds.forEach((b, i) => {
      b.classList.toggle("on", !build || i <= step);
      b.classList.toggle("now", build && i === step);
      b.title = `${i + 1}. ${STEPS[i][lang === "fr" ? 1 : 0]}`;
      b.setAttribute("aria-label", b.title);
    });
  }
  function renderScreen() {
    renderFrame();
    tabs($("screen-tabs"), VIEWS, view, (id) => { stop(); view = id; renderScreen(); });
  }

  function stop() { clearTimeout(timer); timer = null; }
  function play() {
    stop();
    view = "build"; step = 0;
    const next = () => {
      // The last step ends the replay: the finished part stays on screen.
      if (step >= STEPS.length - 1) { stop(); renderFrame(); return; }
      step++;
      timer = setTimeout(next, 1000);
      renderFrame();
    };
    timer = setTimeout(next, 1000);
    renderScreen();
  }
  $("play").addEventListener("click", () => { if (timer) { stop(); renderFrame(); } else play(); });

  function renderMount() {
    const m = MOUNT.find((x) => x.id === mount);
    $("mount-img").src = `${SHOTS}mount/${m.id}.webp`;
    $("mount-img").alt = m[lang][0];
    $("mount-title").textContent = m[lang][0];
    $("mount-desc").textContent = m[lang][1];
    tabs($("mount-tabs"), MOUNT, mount, (id) => { mount = id; renderMount(); });
  }

  function renderCmd() {
    $("cmd").textContent = CMDS[cmd];
    $("copy").textContent = UI[lang].copy;
    document.querySelectorAll("[data-cmd]").forEach((b) => b.classList.toggle("active", b.dataset.cmd === cmd));
  }
  document.querySelectorAll("[data-cmd]").forEach((b) => b.addEventListener("click", () => { cmd = b.dataset.cmd; renderCmd(); }));
  $("copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(CMDS[cmd]); } catch { return; }
    $("copy").textContent = UI[lang].copied;
    setTimeout(renderCmd, 1400);
  });

  function setLang(next) {
    lang = next === "fr" ? "fr" : "en";
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.dataset.i18n;
      el.innerHTML = lang === "fr" ? FR[k] ?? EN[k] : EN[k];
    });
    document.querySelectorAll(".lang-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.lang === lang);
      b.setAttribute("aria-pressed", b.dataset.lang === lang);
    });
    document.querySelectorAll("#screen, #mount-frame, [data-zoom]").forEach((b) => { b.title = UI[lang].zoom; });
    renderScreen(); renderMount(); renderCmd();
  }
  document.querySelectorAll(".lang-btn").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));

  // Lightbox (native dialog: Escape and focus are handled by the browser)
  const box = $("lightbox");
  document.querySelectorAll("#screen, #mount-frame, [data-zoom]").forEach((b) => b.addEventListener("click", () => {
    const img = b.querySelector("img");
    if (timer) { stop(); renderFrame(); }
    $("lightbox-img").src = img.src;
    $("lightbox-img").alt = img.alt;
    box.showModal();
  }));
  box.addEventListener("click", () => box.close());

  setLang((navigator.language || "en").toLowerCase().startsWith("fr") ? "fr" : "en");

  // Load every step first so the replay never flashes, then play it once.
  Promise.all(STEPS.map((_, i) => { const im = new Image(); im.src = stepSrc(i); return im.decode(); }))
    .then(() => { if (!calm && view === "build" && !timer && step === STEPS.length - 1 && !box.open) play(); })
    .catch(() => {});
})();
