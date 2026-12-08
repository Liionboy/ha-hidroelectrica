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

  getCardSize() { return 5; }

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
      ha-card {padding: 14px; container-type: inline-size}
      h2 {font-size: 16px; margin: 0 0 10px}
      .grid {display: grid; grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr)); gap: 8px}
      .grid div {background: var(--secondary-background-color); border-radius: 10px; padding: 8px; overflow-wrap: anywhere}
      .grid small {display: block; color: var(--secondary-text-color); margin-bottom: 4px}
      p, ul {margin: 8px 0 0; font-size: 13px}
    `;
    add(card, "h2", this._config.title);
    if (!selection || !selection.sold) {
      add(card, "p", "Configurează entity cu senzorul Sold factură al locului de consum.");
    } else {
      const attrs = selection.sold.attributes || {};
      const invoice = selection.find("invoice_entity", "ultima_factura")?.attributes || {};
      const overdue = selection.find("overdue_entity", "factura_restanta")?.attributes || {};
      const sync = selection.find("sync_entity", "ultima_sincronizare");
      const state = entity => entity && !["unknown", "unavailable"].includes(entity.state)
        ? entity.state : "—";
      const available = state(selection.sold) !== "—";
      const money = value => typeof value === "number" && Number.isFinite(value)
        ? hidroCurrency.format(value) : "—";
      const grid = add(card, "div");
      grid.className = "grid";
      for (const [label, value] of [
        ["Sold", money(attrs.balance_ron)],
        ["De plată (din sold)", money(attrs.payable_ron)],
        ["Credit", money(attrs.credit_ron)],
        ["Scadență", attrs.due_date || "—"],
        ["Valoarea ultimei facturi", money(invoice.amount_ron ?? attrs.last_invoice_amount_ron)],
        ["Ultima factură emisă", invoice.issued_date || overdue["Ultima factură emisă"] || "—"],
        ["Index consum (kWh)", state(selection.find("consumption_entity", "index_energie_electrica"))],
        ["Index injecție (kWh)", state(selection.find("production_entity", "index_energie_produsa"))],
      ]) {
        const cell = add(grid, "div");
        add(cell, "small", label);
        add(cell, "strong", value);
      }
      if (!available || attrs.data_fresh !== true || sync?.attributes?.poll_ok === false ||
          sync?.attributes?.stale_sections?.length > 0) {
        add(card, "p", "Unele date lipsesc sau nu au putut fi confirmate la ultima sincronizare.");
      }
      if (state(sync) !== "—") {
        const time = new Date(sync.state);
        if (!Number.isNaN(time.getTime())) add(card, "p", `Ultima sincronizare: ${time.toLocaleString("ro-RO")}`);
      }
      if (selection.archive.length) {
        add(card, "p", "Arhivă");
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
