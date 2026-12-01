"use strict";

// Empty apiBase now means same-origin. Cross-origin deployments must set an HTTPS origin.
const configuredApiBase = String(window.ESTATE_CONFIG?.apiBase || "").trim();
const API_BASE = (configuredApiBase || window.location.origin).replace(/\/+$/, "");
const grid = document.getElementById("property-grid");
const propertySelect = document.getElementById("property-select");
const form = document.getElementById("lead-form");
const statusElement = document.getElementById("form-status");
const responseOptions = document.getElementById("response-options");

document.getElementById("year").textContent = String(new Date().getFullYear());

function makeElement(tag, className = "", text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatPrice(price, currency) {
  const amount = Number(price);
  if (!Number.isFinite(amount) || typeof currency !== "string") return "Price on request";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(amount);
  } catch {
    return `${currency} ${amount.toLocaleString()}`;
  }
}

function isValidProperty(p) {
  if (!p || typeof p !== "object" || Array.isArray(p)) return false;
  if (!/^EST-[A-Z0-9]{6}$/.test(p.code || "")) return false;
  if (![p.title, p.location, p.image].every(v => typeof v === "string" && v.trim().length > 0)) return false;
  let image;
  try { image = new URL(p.image); } catch { return false; }
  if (image.protocol !== "https:" || !["images.unsplash.com"].includes(image.hostname)) return false;
  if (typeof p.price !== "number" || !Number.isFinite(p.price) || p.price < 0 || p.price > 1e12) return false;
  if (!/^[A-Z]{3}$/.test(p.currency || "")) return false;
  for (const key of ["bedrooms", "bathrooms", "area_sqm"]) {
    if (p[key] != null && (!Number.isFinite(p[key]) || p[key] < 0 || p[key] > 100000)) return false;
  }
  return true;
}

function createPropertyCard(property) {
  const card = makeElement("article", "property-card");
  const imageWrap = makeElement("div", "property-image-wrap");
  const image = makeElement("img", "property-image");
  image.src = property.image;
  image.alt = property.image_alt || property.title;
  image.loading = "lazy";
  image.decoding = "async";
  image.addEventListener("error", () => { image.alt = "Property image unavailable"; image.removeAttribute("src"); }, { once: true });
  imageWrap.append(image, makeElement("span", "property-code", property.code));
  if (property.demo === true) imageWrap.append(makeElement("span", "demo-badge", "Illustrative example"));
  const content = makeElement("div", "property-content");
  content.append(makeElement("p", "property-location", property.location), makeElement("h3", "property-title", property.title),
    makeElement("p", "property-description", property.description || ""));
  const specs = makeElement("div", "property-specs");
  if (property.bedrooms != null) specs.append(makeElement("span", "", `${property.bedrooms} bedrooms`));
  if (property.bathrooms != null) specs.append(makeElement("span", "", `${property.bathrooms} bathrooms`));
  if (property.area_sqm != null) specs.append(makeElement("span", "", `${property.area_sqm} m²`));
  const bottom = makeElement("div", "property-bottom");
  const price = makeElement("div", "property-price", formatPrice(property.price, property.currency));
  price.append(makeElement("small", "", "Indicative asking price"));
  const button = makeElement("button", "button button-dark", "Request details");
  button.type = "button";
  button.setAttribute("aria-label", `Request details for ${property.title}, reference ${property.code}`);
  button.addEventListener("click", () => {
    propertySelect.value = property.code;
    document.getElementById("inquiry").scrollIntoView({ behavior: "smooth" });
    form.elements.name.focus({ preventScroll: true });
  });
  bottom.append(price, button); content.append(specs, bottom); card.append(imageWrap, content);
  return card;
}

async function loadProperties() {
  try {
    const response = await fetch("properties.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("property_feed_unavailable");
    const properties = await response.json();
    if (!Array.isArray(properties)) throw new Error("invalid_property_feed");
    const seen = new Set();
    const valid = properties.filter(p => {
      if (!isValidProperty(p) || seen.has(p.code)) return false;
      seen.add(p.code); return true;
    });
    grid.replaceChildren();
    propertySelect.replaceChildren(new Option("Not sure yet", ""));
    for (const p of valid) {
      grid.append(createPropertyCard(p));
      propertySelect.add(new Option(`${p.code} — ${p.title}`, p.code));
    }
    if (!valid.length) grid.append(makeElement("p", "loading-message", "The collection is being updated."));
  } catch {
    grid.replaceChildren(makeElement("p", "loading-message", "The collection could not be loaded. Please try again later."));
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  statusElement.className = "form-status";
  statusElement.textContent = "";
  responseOptions.hidden = true;

  let apiOrigin;
  try { apiOrigin = new URL(API_BASE); } catch {
    statusElement.className = "form-status error";
    statusElement.textContent = "Inquiry service is not configured correctly.";
    return;
  }
  const localHttp = apiOrigin.protocol === "http:" && ["localhost", "127.0.0.1", "::1"].includes(apiOrigin.hostname);
  if (apiOrigin.protocol !== "https:" && !localHttp) {
    statusElement.className = "form-status error";
    statusElement.textContent = "The inquiry service must use HTTPS.";
    return;
  }

  const button = form.querySelector('button[type="submit"]');
  const original = button.textContent;
  button.disabled = true; button.textContent = "Sending…";
  const values = new FormData(form);
  const payload = {
    name: String(values.get("name") || "").trim(),
    email: String(values.get("email") || "").trim(),
    phone: String(values.get("phone") || "").trim(),
    property_code: String(values.get("property_code") || "").trim(),
    message: String(values.get("message") || "").trim(),
    consent: values.get("consent") === "on"
  };
  try {
    const key = crypto.randomUUID();
    const response = await fetch(`${API_BASE}/api/leads`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.detail || "Your inquiry could not be submitted.");
    statusElement.className = "form-status success";
    statusElement.textContent = `Thank you. Your inquiry was received. Reference: ${result.lead_reference}`;
    form.reset();
  } catch (error) {
    statusElement.className = "form-status error";
    statusElement.textContent = error instanceof Error ? error.message : "Something went wrong. Please try again.";
  } finally {
    button.disabled = false; button.textContent = original;
  }
});

loadProperties();
