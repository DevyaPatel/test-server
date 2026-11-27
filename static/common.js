// Shared helpers for the test pages: settings bar, API calls, form -> JSON, result output.

const DEFAULT_ACCOUNT = "2399042347597212";
const store = {
  get(k) { try { return sessionStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { sessionStorage.setItem(k, v); } catch {} },
};

// ---------------------------------------------------------------- settings bar
function mountSettings() {
  const el = document.getElementById("settings");
  el.className = "settings";
  el.innerHTML = `
    <form id="settings-form" autocomplete="off">
      <label>Access token
        <input id="token" type="password" placeholder="Paste your Meta access token">
        <small>Kept in this browser tab only (cleared when you close it).</small>
      </label>
      <label>Ad account ID
        <input id="account" placeholder="123456789">
      </label>
    </form>`;
  const token = document.getElementById("token"), account = document.getElementById("account");
  token.value = store.get("token") || "";
  account.value = store.get("account") || DEFAULT_ACCOUNT;
  token.addEventListener("input", () => store.set("token", token.value.trim()));
  account.addEventListener("input", () => store.set("account", account.value.trim()));

  // If server/.env holds a token, the box becomes optional (a pasted token still wins).
  fetch("/api/config").then((r) => r.json()).then((cfg) => {
    SERVER_TOKEN = !!cfg.token_configured;
    if (SERVER_TOKEN) {
      token.placeholder = "Optional: using the token from server/.env";
      token.closest("label").querySelector("small").textContent =
        "Leave empty to use META_ACCESS_TOKEN from server/.env. A token pasted here overrides it for this tab.";
    }
    if (cfg.default_account_id && !store.get("account")) account.value = cfg.default_account_id;
  }).catch(() => {});
}
let SERVER_TOKEN = false;

function mountNav(active) {
  const pages = [["index.html", "Home"], ["campaigns.html", "Campaigns"], ["adsets.html", "Ad sets"],
                 ["ads.html", "Ads"], ["account.html", "Account"], ["/docs", "API docs"]];
  document.getElementById("nav").innerHTML = pages
    .map(([href, label]) => `<a href="${href}"${label === active ? ' class="active"' : ""}>${label}</a>`).join("");
}

// ---------------------------------------------------------------- API
async function api(method, path, body) {
  const token = document.getElementById("token").value.trim();
  const account = document.getElementById("account").value.trim();
  if (!token && !SERVER_TOKEN)
    throw new Error("Paste your access token at the top, or set META_ACCESS_TOKEN in server/.env and restart the server.");
  if (!account) throw new Error("Enter the ad account ID at the top first.");
  const res = await fetch(`/api/accounts/${encodeURIComponent(account)}/${path}`, {
    method,
    headers: { ...(token ? { "Authorization": `Bearer ${token}` } : {}),
               ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = data.error, reason = typeof e === "string" ? e
      : e?.body?.detail || e?.error?.error_message || e?.error || (Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail || "");
    const err = new Error(`HTTP ${res.status}${reason && typeof reason === "string" ? ": " + reason : ""}`);
    err.data = data;
    throw err;
  }
  return data;
}

// ---------------------------------------------------------------- forms
// Inputs carry name="a.b" for nesting and data-type: number | list | numlist | json | bool.
// Empty values are left out so the API only receives what was filled in.
function formToJson(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name || el.dataset.skip !== undefined) continue;
    const type = el.dataset.type;
    let v;
    if (type === "bool") v = el.checked;
    else {
      const raw = el.value.trim();
      if (raw === "") continue;
      if (type === "number") v = Number(raw);
      else if (type === "list") v = raw.split(",").map((s) => s.trim()).filter(Boolean);
      else if (type === "numlist") v = raw.split(",").map((s) => Number(s.trim()));
      else if (type === "json") v = JSON.parse(raw);
      else v = raw;
    }
    const keys = el.name.split(".");
    let obj = out;
    keys.slice(0, -1).forEach((k) => (obj = obj[k] ??= {}));
    obj[keys.at(-1)] = v;
  }
  return out;
}

function output(form) {
  let el = form.parentElement.querySelector(".out");
  if (!el) { el = document.createElement("div"); el.className = "out"; form.after(el); }
  return {
    busy(msg) { el.innerHTML = ""; el.append(msgEl(msg, "busy")); },
    ok(msg, data) { el.innerHTML = ""; el.append(msgEl(msg, "ok")); if (data !== undefined) el.append(preEl(data)); },
    error(err) {
      el.innerHTML = "";
      el.append(msgEl(err.message, "error"));
      if (err.data) el.append(preEl(err.data));
    },
    el,
  };
}
const msgEl = (text, kind) => Object.assign(document.createElement("div"), { className: `msg ${kind}`, textContent: text });
const preEl = (data) => Object.assign(document.createElement("pre"), { textContent: JSON.stringify(data, null, 2) });

async function run(form, busyMsg, fn) {
  const out = output(form), btns = form.querySelectorAll("button");
  btns.forEach((b) => (b.disabled = true));
  out.busy(busyMsg);
  try { await fn(out); } catch (err) { out.error(err); }
  finally { btns.forEach((b) => (b.disabled = false)); }
}

// ---------------------------------------------------------------- entity pages
// Wires the standard list / create / update / delete / publish forms on a page.
//   cfg.path    API path segment ("campaigns", "adsets", "ads")
//   cfg.label   human label ("campaign")
//   cfg.storeAs sessionStorage key for the last created ID, used to prefill child pages
function wireEntityPage(cfg) {
  const $ = (id) => document.getElementById(id);
  const fillIds = (id) => FORMS_WITH_ID
    .forEach((f) => { if ($(f)) $(f).elements.entity_id.value = id; });
  if (store.get(cfg.storeAs)) fillIds(store.get(cfg.storeAs));

  $("list-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.target, q = new URLSearchParams(formToJson(f));
    run(f, "Loading…", async (out) => {
      const data = await api("GET", `${cfg.path}?${q}`);
      const rows = findRows(data);
      out.ok(rows.length ? `Loaded ${rows.length} ${cfg.label}(s).` : `No ${cfg.label}s found.`);
      if (rows.length) out.el.append(entityTable(cfg, rows));
      const raw = document.createElement("details");
      raw.innerHTML = "<summary>Raw response</summary>";
      raw.append(preEl(data));
      out.el.append(raw);
    });
  });

  $("create-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.target;
    run(f, `Creating ${cfg.label}…`, async (out) => {
      const data = await api("POST", cfg.path, cfg.buildCreate ? cfg.buildCreate(formToJson(f)) : formToJson(f));
      store.set(cfg.storeAs, data.id);
      fillIds(data.id);
      out.ok(`Created ${cfg.label} ${data.id} as a draft. Its ID is filled in below.`, data);
    });
  });

  $("update-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.target, { entity_id, ...body } = formToJson(f);
    if (!entity_id) return output(f).error(new Error(`Enter the ${cfg.label} ID.`));
    run(f, "Updating…", async (out) => out.ok("Update sent. Drafts stay pending until published.",
      await api("PATCH", `${cfg.path}/${entity_id}`, body)));
  });

  const del = $("delete-form");
  del.addEventListener("submit", (e) => {
    e.preventDefault();
    const { entity_id, mode } = formToJson(del);
    if (!entity_id) return output(del).error(new Error(`Enter the ${cfg.label} ID.`));
    if (mode === "draft") {
      run(del, "Previewing what would be discarded…", async (out) => {
        const data = await api("DELETE", `${cfg.path}/${entity_id}?draft=true`);
        const token = findKey(data, "confirmation_token");
        out.ok(token ? "Preview below. Nothing is removed until you confirm." : "Done.", data);
        if (token) {
          const btn = Object.assign(document.createElement("button"),
            { type: "button", className: "danger", textContent: "Confirm discard" });
          btn.onclick = () => run(del, "Discarding…", async (o) => o.ok("Draft discarded.",
            await api("DELETE", `${cfg.path}/${entity_id}?draft=true&confirmation_token=${encodeURIComponent(token)}`)));
          out.el.append(btn);
        }
      });
    } else {
      if (!confirm(`Permanently delete ${cfg.label} ${entity_id}? This can't be undone.`)) return;
      run(del, "Deleting…", async (out) => out.ok("Deleted.", await api("DELETE", `${cfg.path}/${entity_id}`)));
    }
  });

  const dup = $("duplicate-form");
  if (dup) dup.addEventListener("submit", (e) => {
    e.preventDefault();
    const { entity_id, ...body } = formToJson(dup);
    if (!entity_id) return output(dup).error(new Error(`Enter the ${cfg.label} ID.`));
    if (body.copies !== 1) delete body.name;
    run(dup, "Duplicating…", async (out) => {
      const data = await api("POST", `${cfg.path}/${entity_id}/duplicate`, body);
      const ids = copyIds(data);
      out.ok(`Duplicated ${cfg.label} ${entity_id} as a draft${ids.length ? `. New ID(s): ${ids.join(", ")}` : ""}. `
        + "Publish the copy (or its campaign) to run it.", data);
    });
  });

  const pub = $("publish-form");
  pub.addEventListener("submit", (e) => {
    e.preventDefault();
    const { entity_id, activate } = formToJson(pub);
    if (!entity_id) return output(pub).error(new Error(`Enter the ${cfg.label} ID.`));
    const msg = activate
      ? `Publish ${cfg.label} ${entity_id} and turn it ON? It can start spending.`
      : `Publish ${cfg.label} ${entity_id} paused? It won't spend until turned on.`;
    if (!confirm(msg)) return;
    run(pub, "Publishing…", async (out) => out.ok(
      "Publish request accepted. Meta finishes in the background; check Ads Manager to confirm.",
      await api("POST", `${cfg.path}/${entity_id}/publish`, { activate })));
  });
}

// ---------------------------------------------------------------- list table + on/off
// The first array of objects carrying an "id" anywhere in the response.
function findRows(obj) {
  if (typeof obj === "string" && /^\s*[[{]/.test(obj)) {
    try { return findRows(JSON.parse(obj)); } catch { return []; }
  }
  if (Array.isArray(obj)) {
    if (obj.length && obj.every((r) => r && typeof r === "object" && "id" in r)) return obj;
    for (const v of obj) { const r = findRows(v); if (r.length) return r; }
  } else if (obj && typeof obj === "object") {
    for (const v of Object.values(obj)) { const r = findRows(v); if (r.length) return r; }
  }
  return [];
}

const LOCKED = ["DELETED", "ARCHIVED"];
const rowStatus = (r) => String(r.status ?? r.configured_status ?? "").toUpperCase();

function entityTable(cfg, rows) {
  const wrap = document.createElement("div");
  wrap.className = "entity-table";
  wrap.innerHTML = `
    <div class="bulk">
      <label class="check"><input type="checkbox" class="all"> Select all</label>
      <button type="button" class="on-sel">Turn on selected</button>
      <button type="button" class="ghost off-sel">Turn off selected</button>
      <span class="note sel-count">0 selected</span>
    </div>
    <div class="table-scroll"><table>
      <thead><tr><th></th><th>Name</th><th>ID</th><th>Status</th><th>Delivery</th><th>On / off</th></tr></thead>
      <tbody></tbody>
    </table></div>
    <p class="note">Turning on can start spending. An ad set or ad only delivers when its campaign
      (and ad set) are on too. Turning off pauses it right away.</p>
    <div class="row-msg"></div>`;
  const tbody = wrap.querySelector("tbody"), msg = wrap.querySelector(".row-msg");

  const say = (text, kind) => { msg.innerHTML = ""; msg.append(msgEl(text, kind)); };

  for (const r of rows) {
    const tr = document.createElement("tr");
    const locked = LOCKED.includes(rowStatus(r));
    tr.dataset.id = r.id;
    tr.innerHTML = `
      <td><input type="checkbox" class="pick" ${locked ? "disabled" : ""}></td>
      <td class="name"></td><td class="mono"></td><td class="st"></td><td class="eff"></td>
      <td><label class="switch" title="${locked ? "Archived or deleted: can't be changed" : "Turn on / off"}">
        <input type="checkbox" class="flip" ${rowStatus(r) === "ACTIVE" ? "checked" : ""} ${locked ? "disabled" : ""}>
        <span></span></label></td>`;
    tr.querySelector(".name").textContent = r.name ?? "(no name)";
    tr.querySelector(".mono").textContent = r.id;
    tr.querySelector(".st").textContent = rowStatus(r) || "—";
    tr.querySelector(".eff").textContent = r.effective_status ?? "—";
    tr.querySelector(".mono").title = "Click to use this ID in the forms below (Update, Duplicate, Publish, Delete)";
    tr.querySelector(".mono").onclick = () => {
      FORMS_WITH_ID.forEach((f) => {
        const el = document.getElementById(f); if (el) el.elements.entity_id.value = r.id;
      });
      say(`Filled ${r.id} into the Update, Duplicate, Publish and Delete forms.`, "ok");
    };
    tr.querySelector(".flip").addEventListener("change", async (e) => {
      const on = e.target.checked;
      e.target.checked = !on; // only flip once Meta confirms
      if (!confirmToggle(cfg, [r], on)) return;
      await toggleRows(cfg, [tr], on, say);
    });
    tbody.append(tr);
  }

  const picks = () => [...tbody.querySelectorAll("tr")].filter((tr) => tr.querySelector(".pick").checked);
  const count = () => (wrap.querySelector(".sel-count").textContent = `${picks().length} selected`);
  tbody.addEventListener("change", (e) => { if (e.target.classList.contains("pick")) count(); });
  wrap.querySelector(".all").addEventListener("change", (e) => {
    tbody.querySelectorAll(".pick:not(:disabled)").forEach((c) => (c.checked = e.target.checked));
    count();
  });
  const bulk = (on) => async () => {
    const sel = picks();
    if (!sel.length) return say(`Tick at least one ${cfg.label} first.`, "error");
    const named = sel.map((tr) => ({ id: tr.dataset.id, name: tr.querySelector(".name").textContent }));
    if (!confirmToggle(cfg, named, on)) return;
    await toggleRows(cfg, sel, on, say);
  };
  wrap.querySelector(".on-sel").onclick = bulk(true);
  wrap.querySelector(".off-sel").onclick = bulk(false);
  return wrap;
}

function confirmToggle(cfg, rows, on) {
  const list = rows.slice(0, 8).map((r) => `• ${r.name ?? ""} (${r.id})`).join("\n")
    + (rows.length > 8 ? `\n…and ${rows.length - 8} more` : "");
  return confirm(on
    ? `Turn ON ${rows.length} ${cfg.label}(s)? They can start spending.\n\n${list}`
    : `Turn OFF (pause) ${rows.length} ${cfg.label}(s)?\n\n${list}`);
}

// One at a time, in table order, so a failure leaves the rest clearly reported.
async function toggleRows(cfg, trs, on, say) {
  const buttons = trs[0].closest(".entity-table").querySelectorAll("button, input");
  buttons.forEach((b) => (b.dataset.wasDisabled = b.disabled, b.disabled = true));
  const failed = [];
  let done = 0;
  for (const tr of trs) {
    const id = tr.dataset.id;
    say(`Turning ${on ? "on" : "off"} ${id} (${done + failed.length + 1}/${trs.length})…`, "busy");
    try {
      await api("POST", `${cfg.path}/${id}/toggle`, { on });
      tr.querySelector(".flip").checked = on;
      tr.querySelector(".st").textContent = on ? "ACTIVE" : "PAUSED";
      tr.querySelector(".pick").checked = false;
      done++;
    } catch (err) { failed.push(`${id}: ${err.message}`); }
  }
  buttons.forEach((b) => (b.disabled = b.dataset.wasDisabled === "true"));
  const count = tr0 => tr0.closest(".entity-table").querySelector(".sel-count");
  count(trs[0]).textContent = `${[...trs[0].closest("tbody").querySelectorAll(".pick:checked")].length} selected`;
  if (failed.length) say(`Turned ${on ? "on" : "off"} ${done}, failed ${failed.length}:\n${failed.join("\n")}`, "error");
  else say(`Turned ${on ? "on" : "off"} ${done} ${cfg.label}(s). Load the list again to see Meta's delivery status.`, "ok");
}

const FORMS_WITH_ID = ["preview-form", "update-form", "duplicate-form", "delete-form", "publish-form"];

// IDs of the new copies: objects that carry source_entity_id, plus their own id field.
function copyIds(obj, out = []) {
  if (typeof obj === "string" && /^\s*[[{]/.test(obj)) { try { obj = JSON.parse(obj); } catch { return out; } }
  if (Array.isArray(obj)) obj.forEach((v) => copyIds(v, out));
  else if (obj && typeof obj === "object") {
    if ("source_entity_id" in obj) {
      const id = obj.entity_id ?? obj.id ?? obj.copied_entity_id ?? obj.new_entity_id;
      if (id && id !== obj.source_entity_id) out.push(String(id));
    }
    Object.values(obj).forEach((v) => copyIds(v, out));
  }
  return [...new Set(out)];
}

function findKey(obj, key) {
  if (obj && typeof obj === "object") {
    if (key in obj) return obj[key];
    for (const v of Object.values(obj)) { const r = findKey(v, key); if (r) return r; }
  }
  return null;
}

// Shared form fragments ----------------------------------------------------------
const DELETE_FORM = (label) => `
  <label>${label} ID<input name="entity_id"></label>
  <label>Type
    <select name="mode">
      <option value="live">Published: delete permanently</option>
      <option value="draft">Unpublished draft: discard (preview first)</option>
    </select>
  </label>
  <div class="actions"><button class="danger" type="submit">Delete</button></div>`;

const PUBLISH_FORM = (label, extra = "") => `
  <label class="wide">${label} ID<input name="entity_id"></label>
  <label class="check wide"><input type="checkbox" name="activate" data-type="bool">
    Turn it on after publishing (starts delivery and spending)</label>
  <p class="note wide">${extra}Unchecked, it is published paused.</p>
  <div class="actions"><button type="submit">Publish</button></div>`;

const LIST_FORM = `
  <label>State
    <select name="state"><option value="live">Published (live)</option><option value="draft">Drafts</option></select>
  </label>
  <label>Limit<input name="limit" data-type="number" type="number" min="1" value="25"></label>
  <div class="actions"><button type="submit">Load</button></div>`;

const DUPLICATE_FORM = (label) => `
  <label>${label} ID<input name="entity_id"></label>
  <label>Number of copies<input name="copies" data-type="number" type="number" min="1" max="50" value="1"></label>
  <label class="wide">Name for the copy<input name="name" placeholder="Leave empty for Meta's default (… - Copy)">
    <small>Only used when making 1 copy.</small></label>
  <div class="actions"><button type="submit">Duplicate</button></div>`;

function mountStandardForms(label, publishNote) {
  document.getElementById("list-form").innerHTML = LIST_FORM;
  const dup = document.getElementById("duplicate-form");
  if (dup) dup.innerHTML = DUPLICATE_FORM(label);
  document.getElementById("delete-form").innerHTML = DELETE_FORM(label);
  document.getElementById("publish-form").innerHTML = PUBLISH_FORM(label, publishNote);
}

// ---------------------------------------------------------------- ad preview + creative (Ads page)
// Meta's preview_html is an <iframe> from facebook.com. Rather than injecting Meta's HTML,
// pull out its src, check it points at facebook.com, and build the iframe ourselves.
function previewSrc(data) {
  const re = /https:\/\/www\.facebook\.com\/ads\/api\/preview_iframe\.php[^"'<>\s]*/;
  const walk = (v) => {
    if (typeof v === "string") {
      if (/^\s*[[{]/.test(v)) { try { return walk(JSON.parse(v)); } catch {} }
      const m = v.match(re);
      return m ? m[0].replace(/&amp;/g, "&") : null;
    }
    if (v && typeof v === "object") for (const x of Object.values(v)) { const r = walk(x); if (r) return r; }
    return null;
  };
  const url = walk(data);
  try { return url && new URL(url).hostname === "www.facebook.com" ? url : null; } catch { return null; }
}

const httpsUrl = (u) => (typeof u === "string" && /^https:\/\//.test(u) ? u : null);

function wireAdPreview() {
  const form = document.getElementById("preview-form");
  if (store.get("ad_id")) form.elements.entity_id.value = store.get("ad_id");
  const adId = () => form.elements.entity_id.value.trim();

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (!adId()) return output(form).error(new Error("Enter the ad ID."));
    const fmt = form.elements.ad_format.value;
    run(form, "Loading preview…", async (out) => {
      const data = await api("GET", `ads/${encodeURIComponent(adId())}/preview?ad_format=${fmt}`);
      const src = previewSrc(data), link = httpsUrl(findKey(data, "preview_url"));
      out.ok(src ? `Preview of ad ${adId()} (${form.elements.ad_format.selectedOptions[0].text}).`
                 : "Meta returned no embeddable preview for this placement. See the raw response.");
      if (src) {
        const frame = Object.assign(document.createElement("iframe"), { src, className: "ad-preview", loading: "lazy" });
        frame.setAttribute("scrolling", "yes");
        out.el.append(frame);
      }
      if (link) {
        const a = Object.assign(document.createElement("a"), { href: link, target: "_blank", rel: "noopener", textContent: "Open preview in a new tab" });
        const p = Object.assign(document.createElement("p"), { className: "note" });
        p.append(a);
        out.el.append(p);
      }
      appendRaw(out.el, data);
    });
  });

  document.getElementById("creative-btn").addEventListener("click", () => {
    if (!adId()) return output(form).error(new Error("Enter the ad ID."));
    run(form, "Loading creative…", async (out) => {
      const data = await api("GET", `ads/${encodeURIComponent(adId())}/creative`);
      out.ok(`Creative ${data.creative_id} of ad ${data.ad_id}.`);
      out.el.append(creativeCard(data));
      appendRaw(out.el, data);
    });
  });
}

function creativeCard(data) {
  const c = data.creative || {}, story = c.object_story_spec || {};
  const link = story.link_data || {}, video = story.video_data || {};
  const card = document.createElement("div");
  card.className = "creative-card";
  const media = httpsUrl(data.video_source_url)
    ? Object.assign(document.createElement("video"), { src: data.video_source_url, controls: true,
        poster: httpsUrl(c.thumbnail_url) || httpsUrl(video.image_url) || "" })
    : (httpsUrl(c.image_url) || httpsUrl(c.thumbnail_url) || httpsUrl(link.picture) || httpsUrl(video.image_url))
      ? Object.assign(document.createElement("img"), { alt: "Ad image",
          src: httpsUrl(c.image_url) || httpsUrl(c.thumbnail_url) || httpsUrl(link.picture) || httpsUrl(video.image_url) })
      : null;
  if (media) card.append(media);
  const rows = [
    ["Primary text", c.body || link.message || video.message],
    ["Headline", c.title || link.name || video.title],
    ["Call to action", c.call_to_action_type || link.call_to_action?.type || video.call_to_action?.type],
    ["Link", c.link_url || link.link || video.call_to_action?.value?.link],
    ["Video ID", c.video_id || video.video_id],
    ["Video URL", data.video_source_url],
    ["Dynamic / flexible assets", c.asset_feed_spec ? "Yes (see asset_feed_spec in the raw response)" : null],
  ].filter(([, v]) => v);
  const dl = document.createElement("dl");
  for (const [k, v] of rows) {
    dl.append(Object.assign(document.createElement("dt"), { textContent: k }));
    const dd = document.createElement("dd");
    if (httpsUrl(v)) dd.append(Object.assign(document.createElement("a"), { href: v, target: "_blank", rel: "noopener", textContent: v }));
    else dd.textContent = String(v);
    dl.append(dd);
  }
  card.append(dl);
  return card;
}

function appendRaw(el, data) {
  const raw = document.createElement("details");
  raw.innerHTML = "<summary>Raw response</summary>";
  raw.append(preEl(data));
  el.append(raw);
}
