<h1 align="center">
  Hidroelectrica România (iHidro)
</h1>

<p align="center">
  <a href="https://github.com/Liionboy/ha-hidroelectrica/releases"><img src="https://img.shields.io/github/v/release/Liionboy/ha-hidroelectrica?style=flat-square" alt="Release"></a>
  <a href="https://hacs.xyz/"><img src="https://img.shields.io/badge/HACS-Custom-orange.svg" alt="HACS"></a>
  <a href="https://github.com/Liionboy/ha-hidroelectrica/issues"><img src="https://img.shields.io/github/issues/Liionboy/ha-hidroelectrica" alt="Issues"></a>
  <a href="https://github.com/Liionboy/ha-hidroelectrica/pulls"><img src="https://img.shields.io/github/issues-pr/Liionboy/ha-hidroelectrica" alt="Pull Requests"></a>
</p>

<p align="center">
  Integrare <b>neoficială</b> pentru platforma <a href="https://ihidro.ro">iHidro (Hidroelectrica)</a>, cu date de facturare, index și consum în Home Assistant.
</p>

---

## Ce oferă integrarea

- Soldul raportat de iHidro, suma pozitivă de plată din sold, creditul și valoarea ultimei facturi sunt afișate separat. Suma de plată nu este suma facturilor individuale din istoric.
- Câte un dispozitiv pentru fiecare contract selectat, cu index de consum (1.8.0) și index de injecție (2.8.0 sau codul iHidro 1.8.0_P) când sunt disponibile. Sunt citirile din portal, nu măsurători în timp real. Pentru un contract cu mai multe POD-uri, nu alegem arbitrar contorul: facturarea rămâne disponibilă, dar indexurile și istoricul per POD nu sunt publicate pentru acel contract.
- Polling de bază la 30 de minute implicit; consumul și istoricul de facturare sunt cerute la prima sincronizare și cel mult o dată la două ore ulterior, în funcție de intervalul de polling.
- Selectarea contractelor, schimbarea intervalului, reconectare din HA și diagnostic fără date de autentificare, identificatori sau răspunsuri brute.
- Notificări opționale de factură, scadență și autocitire, fără trimiterea indexului sau efectuarea de plăți.

## Actualizare de la v1.9.3

**Ai nevoie de Home Assistant 2025.12.0 sau mai nou și de `curl` în mediul Home Assistant.** Fă un backup înainte de upgrade, apoi actualizează integrarea și repornește HA. Migrarea păstrează selecția și identificatorii entităților vechi, dar elimină tokenul salvat în configurație; sesiunea se deschide din nou cu parola existentă la pornire. Dacă parolei i s-a schimbat valoarea, folosește solicitarea de reconectare din HA. Parola rămâne în configurația locală HA: tratează backupurile drept sensibile. Pentru downgrade după migrare, păstrează backupul de dinaintea actualizării; simpla redescărcare a v1.9.3 nu revine la schema anterioară.

Dacă folosești deja cardul: înlocuiește separat fișierul din `/config/www/` și reîncarcă frontendul. Dacă ai mai multe contracte, adaugă `entity` pentru locul dorit. Cu un singur senzor de sold cu ID standard cardul funcționează fără modificări YAML.

## 🚀 Instalare

### Metoda 1: Instalare folosind HACS (Recomandată)
Aceasta este cea mai simplă metodă și vă permite să primiți update-uri viitoare automat.
1. Deschideți HACS în Home Assistant.
2. Selectați **Integrations**.
3. Dați click pe cele 3 puncte (sus-dreapta) și alegeți **Custom repositories**.
4. La **Repository**, adăugați link-ul acestui depozit: `https://github.com/Liionboy/ha-hidroelectrica`. La **Category**, alegeți `Integration`.
5. Apăsați pe **Add** și apoi instalați integrarea nou adăugată.
6. **Reporniți (Restart) Home Assistant.**

### Metoda 2: Instalare Manuală
1. Copiați întregul folder `custom_components/hidroelectrica` din acest repository în folderul `config/custom_components/` al instanței dumneavoastră Home Assistant.
2. **Reporniți Home Assistant.**

## ⚙️ Configurare

1. Mergeți la **Settings** -> **Devices & Services**.
2. Apăsați pe butonul **Add Integration**.
3. Căutați **Hidroelectrica România (iHidro)**.
4. Introduceți adresa de e-mail (username-ul) și parola setate pe platforma iHidro.ro.
5. Integrarea vă va detecta automat locurile de consum și le va organiza frumos în interfața Home Assistant.

> [!TIP]
> **Modificarea Conturilor Urmărite**: Dacă doriți să ascundeți un anumit cont/apartament, mergeți pe pagina integrării, dați click pe **Configure** și debifați din listă contul pe care nu mai doriți să-l actualizați.

## Card Lovelace inclus

Copiază `custom_components/hidroelectrica/www/hidroelectrica-card.js` în `/config/www/`, apoi adaugă `/local/hidroelectrica-card.js` ca resursă de tip JavaScript Module.

```yaml
type: custom:hidroelectrica-card
title: Hidroelectrica – Acasă
entity: sensor.hidroelectrica_example_sold_factura
```

Înlocuiește `example` cu locul real. Cardul caută entitățile asociate cu același prefix, nu între toate contractele. Dacă ai redenumit ID-uri, configurează explicit `consumption_entity`, `production_entity`, `invoice_entity`, `overdue_entity`, `sync_entity` sau `archive_entities` (listă). Alege doar entități ale aceluiași contract.

## Entități și automatizări

ID-urile implicite au forma `sensor.hidroelectrica_<contract>_<sufix>`:

- `sold_factura`: soldul și atributele numerice `balance_ron`, `payable_ron`, `credit_ron`.
- `factura_restanta`: restanță calculată după data de scadență și informații despre ultima factură.
- `index_energie_electrica`, `index_energie_produsa` (unde există), `citire_permisa` (unde se aplică) și arhivele existente.
- `ultima_sincronizare`: ultimul poll cu cel puțin o secțiune validă; `poll_ok` și `stale_sections` arată dacă există date vechi sau lipsă.
- `ultima_factura`: suma ultimei facturi în RON, cu data emiterii și cheia internă `invoice_key` în atribute. Dacă ai copiat exemplul vechi de automatizare pentru factură nouă, actualizează-l să urmărească atributul `invoice_key`, nu suma; două facturi pot avea aceeași valoare.
- `scadenta_plata`: data de scadență când soldul este pozitiv.

Vezi [exemplele de automatizări](examples/automations.yaml). Sunt **opționale**: importă doar ce dorești, înlocuiește entitățile și serviciul de notificare, apoi salvează. La configurația implicită, alerta de scadență cere un poll în ultima oră; ajustează limita dacă mărești intervalul. Exemplul pentru factură nouă notifică numai la o dată de emitere strict mai nouă, nu la instalare, revenirea din indisponibilitate sau pentru două facturi cu aceeași dată. Exemplul de autocitire notifică doar la tranziția confirmată de la închis la deschis.

## Limitări și depanare

Integrarea folosește interfața neoficială iHidro. Unele erori temporare păstrează ultimele valori în dashboard, dar acestea sunt marcate ca neconfirmate la ultimul poll. Nu folosi indexurile ca telemetrie în timp real și nu interpreta lipsa datelor ca un sold achitat. Pentru depanare, descarcă datele de diagnostic din pagina integrării și verifică-le înainte de a le atașa într-un issue. Nu publica parole, tokenuri, coduri de încasare, adrese sau loguri brute.

---
**Disclaimer:** Proiect independent, neafiliat cu Hidroelectrica S.A.
