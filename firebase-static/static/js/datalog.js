/* Data log: instant row filter. */
(function () {
  "use strict";
  var input = document.querySelector("[data-log-filter]");
  var table = document.getElementById("datalog");
  var count = document.getElementById("datalog-count");
  if (!input || !table) return;
  var rows = Array.prototype.slice.call(table.tBodies[0].rows);
  input.addEventListener("input", function () {
    var q = input.value.trim().toLowerCase(), shown = 0;
    rows.forEach(function (r) {
      var hit = !q || r.textContent.toLowerCase().indexOf(q) !== -1;
      r.hidden = !hit;
      if (hit) shown += 1;
    });
    count.textContent = q ? shown + " of " + rows.length + " rows match" : "";
  });
})();
