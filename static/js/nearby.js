/* "Sort by distance from me": uses the browser's location on this page only.
   Nothing is sent to the server - distances are computed here (haversine). */
(function () {
  "use strict";

  var btn = document.querySelector("[data-near-me]");
  var table = document.getElementById("avail-table");
  var status = document.getElementById("near-me-status");
  if (!btn || !table) return;
  if (!navigator.geolocation) { btn.hidden = true; return; }

  function km(lat1, lng1, lat2, lng2) {
    var R = 6371, rad = Math.PI / 180;
    var dLat = (lat2 - lat1) * rad, dLng = (lng2 - lng1) * rad;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
            Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.sqrt(a));
  }

  btn.addEventListener("click", function () {
    status.textContent = "Finding your location…";
    navigator.geolocation.getCurrentPosition(function (pos) {
      var me = pos.coords, tbody = table.tBodies[0];
      // Each hospital row may be followed by detail rows (directory) - keep them together.
      var groups = [];
      Array.prototype.slice.call(tbody.rows).forEach(function (row) {
        if (row.dataset.lat) groups.push({ main: row, extra: [] });
        else if (groups.length) groups[groups.length - 1].extra.push(row);
      });
      groups.forEach(function (g) {
        var d = km(me.latitude, me.longitude, Number(g.main.dataset.lat), Number(g.main.dataset.lng));
        g.km = d;
        g.main.querySelector("[data-distance]").textContent = d.toFixed(1) + " km";
      });
      // Hospitals that have matching units first, then nearest.
      groups.sort(function (a, b) {
        var ea = a.main.classList.contains("is-empty"), eb = b.main.classList.contains("is-empty");
        if (ea !== eb) return ea ? 1 : -1;
        return a.km - b.km;
      });
      groups.forEach(function (g, i) {
        tbody.appendChild(g.main);
        g.extra.forEach(function (r) { tbody.appendChild(r); });
        var sno = g.main.querySelector("[data-sno]");
        if (sno) sno.textContent = i + 1;
      });
      status.textContent = "Sorted by distance (hospitals with matching stock first). Pin locations are approximate.";
    }, function () {
      status.textContent = "Location not available. Allow location access, or use the hospital map.";
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  });
})();
