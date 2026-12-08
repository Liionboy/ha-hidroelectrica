const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

class Node {
  constructor(tagName) { this.tagName = tagName; this.children = []; this.textContent = ""; }
  appendChild(node) { this.children.push(node); }
  replaceChildren(...nodes) { this.children = nodes; }
  get text() { return [this.textContent, ...this.children.map(child => child.text)].join("\n"); }
}
let Card;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../custom_components/hidroelectrica/www/hidroelectrica-card.js"), "utf8"), {
  customElements: { get: () => undefined, define: (_, value) => Card = value },
  window: {},
  HTMLElement: class {
    attachShadow() { this.shadowRoot = new Node("shadow-root"); }
    ownerDocument = {createElement: tag => new Node(tag)};
  }
});
const sold = (amount) => ({
  state: amount < 0 ? "Credit" : "Da",
  attributes: {balance_ron: amount, payable_ron: Math.max(amount, 0), credit_ron: Math.max(-amount, 0), data_fresh: true}
});
const states = {
  "sensor.hidroelectrica_a_sold_factura": sold(-50),
  "sensor.hidroelectrica_b_sold_factura": sold(90),
  "sensor.hidroelectrica_b_index_energie_electrica": {state: "420"},
  "sensor.hidroelectrica_a_arhiva_this_year": {state: "1000", attributes: {friendly_name: "Archive only from A"}},
};
function render(config, entities = states) {
  const card = new Card();
  card.setConfig(config);
  card.hass = {states: entities};
  return card;
}
test("multiple contracts require explicit selection", () => {
  const text = render({}).shadowRoot.text;
  assert.match(text, /Configurează entity/);
  assert.doesNotMatch(text, /420|50,00|90,00/);
});
test("contract B never gets credit or archives from contract A", () => {
  const text = render({entity: "sensor.hidroelectrica_b_sold_factura"}).shadowRoot.text;
  assert.match(text, /90,00/);
  assert.match(text, /420/);
  assert.doesNotMatch(text, /50,00|Archive only from A/);
});
test("credit is displayed apart from zero payable", () => {
  const text = render({entity: "sensor.hidroelectrica_a_sold_factura"}).shadowRoot.text;
  assert.match(text, /De plată \(din sold\)\s+0,00/);
  assert.match(text, /Credit\s+50,00/);
  assert.doesNotMatch(text, /420/);
});
test("single location keeps existing card config working and flags stale data", () => {
  const state = sold(90);
  state.attributes.data_fresh = false;
  const text = render({}, {"sensor.hidroelectrica_one_sold_factura": state}).shadowRoot.text;
  assert.match(text, /90,00/);
  assert.match(text, /nu au putut fi confirmate/);
});
test("configuration values are passed as text nodes", () => {
  const title = "A & B <locul meu>";
  const card = render({title});
  assert.equal(card.shadowRoot.children[1].children[0].textContent, title);
});
