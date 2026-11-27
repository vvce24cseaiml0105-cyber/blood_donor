/* Live page: poll /api/live every few seconds and update figures + activity log in place. */
(function () {
  "use strict";

  var root = document.getElementById("live-root");
  if (!root || !window.fetch) return;

  var api = root.getAttribute("data-api");
  var every = (Number(root.getAttribute("data-refresh")) || 5) * 1000;
  var feed = document.getElementById("live-feed");
  var stateBadge = document.getElementById("live-state");
  var updatedEl = document.getElementById("live-updated");
  var agoEl = document.getElementById("live-ago");
  var chainBadge = document.getElementById("live-chain");
  var chainText = document.getElementById("live-chain-text");
  var lastId = Number(feed.getAttribute("data-last-id")) || 0;
  var lastOk = Date.now();

  function setNumber(el, value) {
    if (!el || String(el.textContent) === String(value)) return;
    el.textContent = value;
    el.classList.remove("flash-change");
    void el.offsetWidth; // restart the highlight animation
    el.classList.add("flash-change");
  }

  function addEvent(e) {
    var empty = document.getElementById("live-empty");
    if (empty) empty.remove();
    var li = document.createElement("li");
    li.className = "live-event is-new ev-" + e.type.split(".")[0];
    var t = document.createElement("time"); t.textContent = e.time;
    var p = document.createElement("p"); p.textContent = e.summary;
    var c = document.createElement("code"); c.textContent = "#" + e.id + " · " + e.hash;
    c.title = "Entry fingerprint (SHA-256)";
    li.appendChild(t); li.appendChild(p); li.appendChild(c);
    feed.insertBefore(li, feed.firstChild);
    while (feed.children.length > 60) feed.removeChild(feed.lastChild);
  }

  function apply(data) {
    var s = data.snapshot;
    Object.keys(s.available).forEach(function (bg) {
      setNumber(root.querySelector('[data-group="' + bg + '"]'), s.available[bg]);
      var card = root.querySelector('[data-group="' + bg + '"]');
      if (card) card.parentNode.classList.toggle("is-zero", !s.available[bg]);
    });
    Object.keys(s.units || {}).forEach(function (bg) {
      setNumber(root.querySelector('[data-units="' + bg + '"]'), s.units[bg]);
    });
    ["units_total", "open_requests", "critical", "donations_today", "pending", "verified"].forEach(function (k) {
      setNumber(root.querySelector('[data-kpi="' + k + '"]'), s[k]);
    });
    data.events.slice().reverse().forEach(function (e) {
      if (e.id > lastId) { addEvent(e); lastId = e.id; }
    });
    var c = data.chain;
    chainBadge.className = "badge " + (c.ok ? "badge-success" : "badge-danger");
    chainText.textContent = c.ok ? "Log integrity verified · " + c.entries + " entries"
                                 : "Log integrity FAILED at entry #" + c.broken_at;
    updatedEl.textContent = data.server_time;
    stateBadge.className = "badge badge-success";
    stateBadge.lastChild.textContent = " Live";
    lastOk = Date.now();
  }

  function poll() {
    fetch(api + "?after=" + lastId, { headers: { "Accept": "application/json" }, cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(apply)
      .catch(function () {
        stateBadge.className = "badge badge-warn";
        stateBadge.lastChild.textContent = " Reconnecting…";
      });
  }

  setInterval(function () { agoEl.textContent = Math.round((Date.now() - lastOk) / 1000); }, 1000);
  setInterval(function () { if (!document.hidden) poll(); }, every);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
})();
