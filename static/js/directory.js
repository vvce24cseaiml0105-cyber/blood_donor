/* Blood-centre directory: Stock / Camps toggles and instant name filter. */
(function () {
  "use strict";

  var table = document.getElementById("avail-table");
  if (!table) return;

  table.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-toggle]");
    if (!btn) return;
    var target = document.getElementById(btn.getAttribute("data-toggle"));
    if (!target) return;
    var open = target.hidden;
    // close the other panel of the same row
    btn.parentNode.querySelectorAll("[data-toggle]").forEach(function (b) {
      var t = document.getElementById(b.getAttribute("data-toggle"));
      if (t && b !== btn) { t.hidden = true; b.setAttribute("aria-expanded", "false"); b.classList.remove("is-open"); }
    });
    target.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    btn.classList.toggle("is-open", open);
  });

  var filter = document.querySelector("[data-dir-filter]");
  if (filter) {
    filter.addEventListener("input", function () {
      var q = filter.value.trim().toLowerCase(), n = 0;
      table.querySelectorAll("tr[data-row]").forEach(function (row) {
        var show = !q || row.dataset.search.indexOf(q) !== -1;
        row.hidden = !show;
        if (!show) {
          row.querySelectorAll("[data-toggle]").forEach(function (b) {
            var t = document.getElementById(b.getAttribute("data-toggle"));
            if (t) t.hidden = true;
            b.setAttribute("aria-expanded", "false");
            b.classList.remove("is-open");
          });
        } else {
          n += 1;
          var sno = row.querySelector("[data-sno]");
          if (sno) sno.textContent = n;
        }
      });
    });
  }
})();
