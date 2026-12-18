const HIDRO_PREFIX = "sensor.hidroelectrica_";
const HIDRO_SUFFIX = "_sold_factura";
const hidroCurrency = new Intl.NumberFormat("ro-RO", {style: "currency", currency: "RON"});

class HidroelectricaCard extends HTMLElement {
  setConfig(config) {
    this._config = {title: "Hidroelectrica", ...config};
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() { return 7; }

  _selection(states) {
    const anchors = Object.keys(states).filter(id => id.startsWith(HIDRO_PREFIX) && id.endsWith(HIDRO_SUFFIX));
    const anchor = this._config.entity || (anchors.length === 1 ? anchors[0] : null);
    if (!anchor) return null;
    const prefix = anchor.startsWith(HIDRO_PREFIX) && anchor.endsWith(HIDRO_SUFFIX)
      ? anchor.slice(0, -HIDRO_SUFFIX.length) : null;
    return {
      sold: states[anchor],
      find: (field, suffix) => {
        const entity = this._config[field] || (prefix && `${prefix}_${suffix}`);
        return entity ? states[entity] : undefined;
      },
      archive: (this._config.archive_entities || (
        prefix ? Object.keys(states).filter(id => id.startsWith(`${prefix}_arhiva_`)).sort().slice(0, 6) : []
      )).map(id => states[id]).filter(Boolean),
    };
  }

  _render() {
    if (!this.shadowRoot || !this._hass || !this._config) return;
    const selection = this._selection(this._hass.states || {});
    const doc = this.ownerDocument;
    const add = (parent, tag, value) => {
      const element = doc.createElement(tag);
      if (value !== undefined) element.textContent = String(value);
      parent.appendChild(element);
      return element;
    };
    const card = doc.createElement("ha-card");
    const style = doc.createElement("style");
    style.textContent = `
      ha-card {
        position: relative;
        overflow: hidden;
        padding: 16px;
        border-radius: 22px;
        color: var(--primary-text-color);
        background: rgba(16, 30, 40, 0.55) !important;
        background:
          radial-gradient(120% 140% at 100% 0%, rgba(56, 189, 248, 0.28), transparent 48%),
          radial-gradient(100% 120% at 0% 100%, rgba(45, 212, 191, 0.14), transparent 55%),
          color-mix(in srgb, var(--ha-card-background, var(--card-background-color, #1b1b1f)) 58%, transparent) !important;
        -webkit-backdrop-filter: blur(18px) saturate(140%);
        backdrop-filter: blur(18px) saturate(140%);
        border: 1px solid color-mix(in srgb, var(--primary-text-color) 16%, rgba(255, 255, 255, 0.35)) !important;
        box-shadow:
          0 18px 42px rgba(0, 0, 0, 0.28),
          inset 0 1px 0 rgba(255, 255, 255, 0.28) !important;
      }
      ha-card::before {
        content: "";
        position: absolute;
        inset: -45%;
        pointer-events: none;
        background:
          radial-gradient(circle at 78% 16%, rgba(56, 189, 248, 0.30), transparent 40%),
          radial-gradient(circle at 14% 88%, rgba(45, 212, 191, 0.16), transparent 44%);
        filter: blur(14px);
      }
      ha-card > * { position: relative; z-index: 1; }
      h2 {
        display: flex;
        align-items: center;
        gap: 10px;
        font-size: 17px;
        font-weight: 750;
        letter-spacing: 0.2px;
        line-height: 1.2;
        margin: 0;
      }
      h2::before {
        content: "";
        flex: 0 0 44px;
        width: 44px;
        height: 44px;
        border-radius: 14px;
        background-image:
          url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='white'%3E%3Cpath d='M11 21h-1l1-7H7.5c-.88 0-.33-.75-.31-.78C8.34 10.75 10.07 7.77 13 4h1l-1 7h3.5c.58 0 .66.48.5.84C14.83 15.96 13.06 18.64 11 21z'/%3E%3C/svg%3E"),
          linear-gradient(145deg, #38bdf8, #0284c7);
        background-size: 25px 25px, cover;
        background-position: center;
        background-repeat: no-repeat;
        box-shadow: 0 6px 16px rgba(2, 132, 199, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.42);
      }
      .meta {font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap}
      .hero {display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 14px}
      .hero-main {
        padding: 13px;
        border-radius: 16px;
        border: 1px solid color-mix(in srgb, var(--primary-text-color) 12%, rgba(255, 255, 255, 0.28));
        background: linear-gradient(140deg, rgba(56, 189, 248, 0.32), rgba(56, 189, 248, 0.07));
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.2);
        display: flex;
        flex-direction: column;
        justify-content: center;
      }
      .label {display: block; font-size: 10px; font-weight: 650; letter-spacing: 0.6px; text-transform: uppercase; color: var(--secondary-text-color)}
      .big {display: block; font-size: 26px; font-weight: 800; letter-spacing: -0.3px; margin-top: 3px; font-variant-numeric: tabular-nums}
      .hint {display: block; font-size: 11px; color: var(--secondary-text-color); margin-top: 3px}
      .grid {display: grid; grid-template-columns: 1fr 1fr; gap: 8px}
      .cell {
        display: flex;
        flex-direction: column;
        justify-content: center;
        gap: 2px;
        padding: 8px 10px;
        border-radius: 12px;
        background: color-mix(in srgb, var(--card-background-color, #1b1b1f) 38%, transparent);
        border: 1px solid color-mix(in srgb, var(--primary-text-color) 10%, rgba(255, 255, 255, 0.2));
        min-height: 42px;
        overflow-wrap: anywhere;
      }
      .cell small {font-size: 9px; font-weight: 650; letter-spacing: 0.5px; text-transform: uppercase; color: var(--secondary-text-color)}
      .cell strong {font-size: 12px; font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap}
      .warning {margin: 10px 0 0; font-size: 11px; color: #fb8c00}
      .sync {margin: 6px 0 0; font-size: 11px; color: var(--secondary-text-color)}
      .section {margin: 14px 0 0; font-size: 12px; font-weight: 700; letter-spacing: 0.3px}
      ul {margin: 7px 0 0; padding: 0; list-style: none; display: grid; grid-template-columns: 1fr 1fr; gap: 6px}
      li {
        font-size: 11px;
        padding: 6px 8px;
        border-radius: 10px;
        background: color-mix(in srgb, var(--card-background-color, #1b1b1f) 34%, transparent);
        border: 1px solid color-mix(in srgb, var(--primary-text-color) 9%, rgba(255, 255, 255, 0.16));
        overflow-wrap: anywhere;
      }
      p {margin: 8px 0 0; font-size: 12px}
      @media (max-width: 430px) {
        .hero {grid-template-columns: 1fr}
        ul {grid-template-columns: 1fr}
      }
    `;
    add(card, "h2", this._config.title);
    if (!selection || !selection.sold) {
      add(card, "p", "Configurează entity cu senzorul Sold factură al locului de consum.");
    } else {
      const attrs = selection.sold.attributes || {};
      const invoiceEntity = selection.find("invoice_entity", "ultima_factura");
      const invoice = invoiceEntity?.attributes || {};
      const overdue = selection.find("overdue_entity", "factura_restanta")?.attributes || {};
      const sync = selection.find("sync_entity", "ultima_sincronizare");
      const state = entity => entity && !["unknown", "unavailable"].includes(entity.state)
        ? entity.state : "—";
      const available = state(selection.sold) !== "—";
      const money = value => typeof value === "number" && Number.isFinite(value)
        ? hidroCurrency.format(value) : "—";

      const payable = typeof attrs.payable_ron === "number" ? attrs.payable_ron : 0;
      const meta = add(card, "div", `iHidro${attrs.due_date ? ` · scadență ${attrs.due_date}` : ""}`);
      meta.className = "meta";

      const hero = add(card, "div");
      hero.className = "hero";
      const heroMain = add(hero, "div");
      heroMain.className = "hero-main";
      add(heroMain, "span", "De plată (din sold)").className = "label";
      add(heroMain, "strong", money(payable)).className = "big";
      add(heroMain, "span", `Sold: ${money(attrs.balance_ron)}`).className = "hint";

      const grid = add(hero, "div");
      grid.className = "grid";
      for (const [label, value] of [
        ["Sold", money(attrs.balance_ron)],
        ["Credit", money(attrs.credit_ron)],
        ["Scadență", attrs.due_date || "—"],
        ["Valoarea ultimei facturi", money(invoice.amount_ron ?? attrs.last_invoice_amount_ron)],
        ["Ultima factură emisă", invoice.issued_date || overdue["Ultima factură emisă"] || "—"],
        ["Index consum (kWh)", state(selection.find("consumption_entity", "index_energie_electrica"))],
        ["Index injecție (kWh)", state(selection.find("production_entity", "index_energie_produsa"))],
      ]) {
        const cell = add(grid, "div");
        cell.className = "cell";
        add(cell, "small", label);
        add(cell, "strong", value);
      }
      if (!available || attrs.data_fresh !== true || sync?.attributes?.poll_ok === false ||
          sync?.attributes?.stale_sections?.length > 0) {
        add(card, "p", "Unele date lipsesc sau nu au putut fi confirmate la ultima sincronizare.").className = "warning";
      }
      if (state(sync) !== "—") {
        const time = new Date(sync.state);
        if (!Number.isNaN(time.getTime())) add(card, "p", `Ultima sincronizare: ${time.toLocaleString("ro-RO")}`).className = "sync";
      }
      if (selection.archive.length) {
        add(card, "p", "Arhivă").className = "section";
        const list = add(card, "ul");
        for (const entity of selection.archive) {
          add(list, "li", `${entity.attributes?.friendly_name || "Arhivă"}: ${state(entity)}`);
        }
      }
    }
    this.shadowRoot.replaceChildren(style, card);
  }
}

if (!customElements.get("hidroelectrica-card")) customElements.define("hidroelectrica-card", HidroelectricaCard);
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "hidroelectrica-card")) {
  window.customCards.push({type: "hidroelectrica-card", name: "Hidroelectrica Card"});
}
