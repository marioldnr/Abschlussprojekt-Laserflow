/**
 * LaserFlow – startseite-produkte.js (Produktkacheln auf der Startseite)
 *
 * Setzt für jedes Produkt eine Kachel mit Foto, Name und Preis in den Abschnitt
 * "Unsere Produkte" ein (vor die Kachel "Alle Produkte") und verbindet das
 * Warenkorb-Icon mit der Warenkorb-Leiste. Ausverkaufte Produkte bekommen wie im
 * Katalog das Schild "Ausverkauft" und ein abgedunkeltes Foto.
 */
import { PRODUCTS, formatPrice, loadProducts } from "./modules/products.js";
import { initCartDrawer } from "./modules/cart-drawer.js";
import { uploadableProducts } from "./modules/upload.js";
import { initLaserCursor } from "./modules/laser-cursor.js";

// Laserpunkt als Mauszeiger mit Lichtschein über der ganzen Seite (nur mit Maus)
initLaserCursor();

// Lädt die Produkte vom Backend. Gelingt das nicht, bleiben die Kacheln einfach weg.
try {
  await loadProducts();
} catch {
  // Keine Kacheln: die Startseite funktioniert trotzdem (Link "Alle Produkte" führt in den Katalog).
}

initCartDrawer();

// Bereich "Personalisieren": Button führt zum ersten Produkt mit eigenem Bild, daneben "ab"-Preis.
// Ohne solches Produkt (oder ohne Backend) bleibt der Link auf den Katalog.
const personalizable = uploadableProducts(PRODUCTS);
if (personalizable.length > 0) {
  const cheapest = Math.min(...personalizable.map((product) => product.price_cent));
  // alle Buttons zum Personalisieren (Bereich "Personalisieren" und "Geschenkidee")
  for (const link of document.querySelectorAll("[data-personalize-link]")) {
    link.href = `produkt.html?id=${personalizable[0].id}#product-upload`;
  }
  const price = document.getElementById("personalize-price");
  price.replaceChildren(
    personalizable.length > 1 ? "ab " : "",
    Object.assign(document.createElement("strong"), { textContent: formatPrice(cheapest) }),
  );
  price.hidden = false;
}

const container = document.getElementById("home-products");
const moreTile = container.querySelector(".tile-more");
const delays = ["", " reveal-delay", " reveal-delay-2"];

PRODUCTS.slice(0, 3).forEach((product, index) => {
  const tile = document.createElement("a");
  tile.className = `tile reveal is-visible${delays[index] ?? ""}${product.is_sold_out ? " is-sold-out" : ""}`;
  tile.href = `produkt.html?id=${product.id}`;
  tile.innerHTML = `
    <div class="tile-image"><img loading="lazy" alt=""></div>
    <span class="product-badge" hidden>Ausverkauft</span>
    <div class="tile-body">
      <h3></h3>
      <span class="tile-price"></span>
      <span class="tile-cta">Details ansehen →</span>
    </div>
  `;
  tile.querySelector("img").src = product.images[0];
  tile.querySelector("img").alt = `Produktfoto: ${product.name}`;
  tile.querySelector("h3").textContent = product.name;
  tile.querySelector(".tile-price").textContent = formatPrice(product.price_cent);
  tile.querySelector(".product-badge").hidden = !product.is_sold_out;
  container.insertBefore(tile, moreTile);
});
