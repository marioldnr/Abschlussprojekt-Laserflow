/*
 * LaserFlow – startseite.js (nur für index.html)
 *
 * 1. Vorher/Nachher-Regler im Hero: Der Regler setzt --pos (Position der Laserlinie).
 *    Sobald der Regler sichtbar ist, fährt der Laser einmal von selbst drüber (0 → 100 → 50 %).
 * 2. Scroll-Story "So funktioniert's": aus der Scrollposition in der Section wird ein Fortschritt
 *    von 0 bis 1. Daraus entstehen die Variablen für die Bühne (Freistellen, Gravieren, Brett)
 *    und der aktive Schritt.
 * 3. Laserpunkt als Mauszeiger mit Lichtschein über der ganzen Seite (js/modules/laser-cursor.js).
 * 4. 3D-Kippen: Regler und Produktkacheln kippen leicht mit der Maus.
 *
 * Bei "Bewegung reduzieren" (Betriebssystem) fährt der Laser nicht von selbst, und nichts kippt.
 * Die Story folgt weiter dem Scrollen, weil der Nutzer sie selbst steuert.
 */

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const clamp = (value, min = 0, max = 1) => Math.min(max, Math.max(min, value));

/* ---------- 1. Vorher/Nachher-Regler ---------- */

const compare = document.getElementById("compare");
if (compare) {
  const range = compare.querySelector(".compare-range");
  const setPos = (percent) => compare.style.setProperty("--pos", `${percent}%`);
  let userMoved = false;

  range.addEventListener("input", () => {
    userMoved = true;
    setPos(range.value);
  });

  // Laser fährt einmal über das Bild, sobald es zu sehen ist (nur ohne "Bewegung reduzieren")
  function sweep() {
    const duration = 2600;
    const start = performance.now();
    function frame(now) {
      if (userMoved) return; // Nutzer hat übernommen
      const t = clamp((now - start) / duration);
      // 0 → 100 % (erste 60 %), dann zurück auf 50 % (weich)
      const ease = (x) => 1 - (1 - x) ** 3;
      const pos = t < 0.6 ? ease(t / 0.6) * 100 : 100 - ease((t - 0.6) / 0.4) * 50;
      setPos(pos);
      range.value = String(Math.round(pos));
      if (t < 1) requestAnimationFrame(frame);
    }
    setPos(0);
    requestAnimationFrame(frame);
  }

  if (!reduceMotion && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        observer.disconnect();
        setTimeout(sweep, 500);
      }
    }, { threshold: 0.5 });
    observer.observe(compare);
  }
}

/* ---------- 2. Scroll-Story ---------- */

const story = document.getElementById("so-gehts");
if (story && story.classList.contains("story")) {
  const sticky = story.querySelector(".story-sticky");
  const steps = [...story.querySelectorAll(".story-steps li")];
  let ticking = false;

  function update() {
    ticking = false;
    const box = story.getBoundingClientRect();
    const scrollable = box.height - window.innerHeight;
    const progress = scrollable > 0 ? clamp(-box.top / scrollable) : 0;

    const engrave = clamp((progress - 0.5) / 0.22);
    sticky.style.setProperty("--progress", progress.toFixed(4));
    sticky.style.setProperty("--cut", clamp((progress - 0.22) / 0.12).toFixed(4));
    sticky.style.setProperty("--engrave", engrave.toFixed(4));
    sticky.style.setProperty("--laser", Math.min(1, engrave * 12, (1 - engrave) * 12).toFixed(4));
    sticky.style.setProperty("--board", clamp((progress - 0.78) / 0.12).toFixed(4));

    const active = Math.min(steps.length - 1, Math.floor(progress * steps.length));
    steps.forEach((step, index) => {
      step.classList.toggle("is-active", index === active);
      step.classList.toggle("is-done", index < active);
    });
  }

  const request = () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(update);
    }
  };
  window.addEventListener("scroll", request, { passive: true });
  window.addEventListener("resize", request);
  update();
}

/* ---------- 4. 3D-Kippen ---------- */

if (!reduceMotion) {
  // Regler im Hero
  if (compare) {
    compare.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse") return;
      const box = compare.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width - 0.5; // -0.5 bis 0.5
      const y = (event.clientY - box.top) / box.height - 0.5;
      compare.style.transform = `perspective(1000px) rotateY(${x * 6}deg) rotateX(${-y * 6}deg)`;
    });
    compare.addEventListener("pointerleave", () => {
      compare.style.transform = "";
    });
  }

  // Produktkacheln (werden von startseite-produkte.js erzeugt, deshalb über den Container)
  const tiles = document.getElementById("home-products");
  if (tiles) {
    tiles.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse") return;
      const tile = event.target.closest(".tile");
      if (!tile) return;
      const box = tile.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width - 0.5;
      const y = (event.clientY - box.top) / box.height - 0.5;
      tile.dataset.tilted = "";
      tile.style.setProperty("--ry", `${x * 10}deg`);
      tile.style.setProperty("--rx", `${-y * 10}deg`);
    });
    tiles.addEventListener("pointerout", (event) => {
      const tile = event.target.closest(".tile");
      if (tile && !tile.contains(event.relatedTarget)) delete tile.dataset.tilted;
    });
  }
}
