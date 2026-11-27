/* Mysuru hospital map: Leaflet + OpenStreetMap tiles.
   Hospital data is embedded in the page as JSON (#ka-data). */
(function () {
  "use strict";

  var mapEl = document.getElementById("ka-map");
  var dataEl = document.getElementById("ka-data");
  if (!mapEl || !dataEl || typeof L === "undefined") return;

  var hospitals = JSON.parse(dataEl.textContent);
  var detail = document.getElementById("ka-detail");
  var filter = document.getElementById("ka-filter");
  var items = Array.prototype.slice.call(document.querySelectorAll(".ka-item"));

  // Mysuru city (approx.) - the map stays inside this area.
  var bounds = L.latLngBounds([12.24, 76.55], [12.40, 76.72]);
  var map = L.map(mapEl, { scrollWheelZoom: false, maxBounds: bounds.pad(0.5), minZoom: 11 });
  map.fitBounds(L.latLngBounds(hospitals.map(function (h) { return [h.lat, h.lng]; })).pad(0.15));

  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function isGov(h) { return h.type === "Government"; }

  function directionsLink(h, cls) {
    var a = el("a", cls, "Directions");
    a.href = h.maps_url;
    a.target = "_blank";
    a.rel = "noopener";
    return a;
  }

  function popupContent(h) {
    var box = el("div", "ka-popup");
    box.appendChild(el("strong", null, h.name));
    box.appendChild(el("div", "muted", h.area + " · " + h.type));
    box.appendChild(directionsLink(h, "btn btn-primary btn-sm"));
    return box;
  }

  function showDetail(h) {
    detail.textContent = "";
    var head = el("div", "ka-detail-head");
    head.appendChild(el("h3", null, h.name));
    var close = el("button", "flash-close", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Close details");
    close.addEventListener("click", function () { detail.hidden = true; setActive(-1); });
    head.appendChild(close);
    detail.appendChild(head);
    detail.appendChild(el("p", "muted", h.area + ", Mysuru"));
    detail.appendChild(el("p", null, h.type + " hospital · " + h.units + " unit" + (h.units === 1 ? "" : "s") +
      " of blood recorded in stock here. Call ahead to confirm availability."));
    detail.appendChild(directionsLink(h, "btn btn-primary btn-sm"));
    detail.hidden = false;
  }

  var markers = hospitals.map(function (h, i) {
    var m = L.circleMarker([h.lat, h.lng], {
      radius: 10, color: "#fff", weight: 2,
      fillColor: isGov(h) ? "#2f5fd0" : "#dc2638", fillOpacity: 0.95
    }).addTo(map);
    m.bindTooltip(h.name, { direction: "top", offset: [0, -8] });
    m.bindPopup(function () { return popupContent(h); });
    m.on("click", function () { select(i, false); });
    return m;
  });

  function setActive(index) {
    items.forEach(function (b) { b.classList.toggle("active", Number(b.getAttribute("data-index")) === index); });
  }

  function select(index, fly) {
    var h = hospitals[index];
    if (!h) return;
    setActive(index);
    showDetail(h);
    if (fly) {
      map.flyTo([h.lat, h.lng], 15, { duration: 0.6 });
      markers[index].openPopup();
    }
  }

  items.forEach(function (b) {
    b.addEventListener("click", function () {
      select(Number(b.getAttribute("data-index")), true);
      mapEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  });

  if (filter) {
    filter.addEventListener("input", function () {
      var q = filter.value.trim().toLowerCase();
      items.forEach(function (b) {
        b.parentNode.hidden = q && b.getAttribute("data-search").indexOf(q) === -1;
      });
    });
  }

  map.on("focus click", function () { map.scrollWheelZoom.enable(); });
  map.on("blur", function () { map.scrollWheelZoom.disable(); });
})();
