/* ==========================================================================
   Online Blood Donor Finder – front-end interactions
   No inline scripts (strict Content-Security-Policy) and no external libraries.
   ========================================================================== */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  /* ---------- Navbar: mobile toggle + shadow on scroll ---------- */
  function initNav() {
    const toggle = $("[data-nav-toggle]");
    const navbar = $("#navbar");
    if (toggle) {
      toggle.addEventListener("click", () => {
        const open = document.body.classList.toggle("nav-open");
        toggle.setAttribute("aria-expanded", String(open));
        toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      });
      $$(".nav-menu a").forEach((a) => a.addEventListener("click", () => document.body.classList.remove("nav-open")));
    }
    const onScroll = () => navbar && navbar.classList.toggle("scrolled", window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  /* ---------- Flash messages ---------- */
  function dismiss(flash) {
    flash.classList.add("hide");
    setTimeout(() => flash.remove(), 380);
  }
  function initFlashes() {
    $$(".flash").forEach((flash, i) => {
      const btn = $("[data-dismiss]", flash);
      if (btn) btn.addEventListener("click", () => dismiss(flash));
      if (!flash.classList.contains("flash-error")) setTimeout(() => dismiss(flash), 6000 + i * 600);
    });
  }

  /* ---------- Scroll reveal ---------- */
  function initReveal() {
    const items = $$(".reveal");
    if (!("IntersectionObserver" in window)) { items.forEach((el) => el.classList.add("visible")); return; }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) { entry.target.classList.add("visible"); io.unobserve(entry.target); }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    items.forEach((el) => io.observe(el));
  }

  /* ---------- Animated counters ---------- */
  function initCounters() {
    const els = $$("[data-count]");
    if (!els.length) return;
    const animate = (el) => {
      const target = parseInt(el.dataset.count, 10) || 0;
      const duration = 1200;
      const start = performance.now();
      const step = (now) => {
        const p = Math.min(1, (now - start) / duration);
        el.textContent = Math.round(target * (1 - Math.pow(1 - p, 3))).toLocaleString();
        if (p < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    };
    if (!("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) { animate(e.target); io.unobserve(e.target); } });
    }, { threshold: 0.5 });
    els.forEach((el) => io.observe(el));
  }

  /* ---------- Password show/hide + strength ---------- */
  function initPasswords() {
    $$("[data-toggle-password]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const input = $(btn.dataset.togglePassword);
        if (!input) return;
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.classList.toggle("on", show);
        btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });
    $$("[data-strength]").forEach((input) => {
      const bar = $(input.dataset.strength + " span");
      if (!bar) return;
      input.addEventListener("input", () => {
        const v = input.value;
        let score = 0;
        if (v.length >= 8) score++;
        if (v.length >= 12) score++;
        if (/[A-Za-z]/.test(v) && /[0-9]/.test(v)) score++;
        if (/[A-Z]/.test(v) && /[a-z]/.test(v)) score++;
        if (/[^A-Za-z0-9]/.test(v)) score++;
        const colors = ["#e9d6db", "#dc2638", "#f08c1d", "#e5b400", "#38b07a", "#0f9d6b"];
        bar.style.width = v ? Math.max(12, score * 20) + "%" : "0";
        bar.style.background = colors[score];
      });
    });
  }

  /* ---------- Client-side form validation ---------- */
  function errorBox(form, input) {
    return $(`[data-error-for="${input.name}"]`, form);
  }

  function validateInput(form, input) {
    if (input.disabled || input.type === "hidden" || !input.willValidate) return true;
    let message = "";
    if (input.dataset.match) {
      const other = $(input.dataset.match, form);
      input.setCustomValidity(other && other.value !== input.value ? (input.dataset.error || "Values do not match.") : "");
    }
    if (input.type === "radio") {
      const group = $$(`input[name="${input.name}"]`, form);
      const valid = !input.required || group.some((r) => r.checked);
      const picker = input.closest(".bg-picker");
      if (picker) picker.classList.toggle("is-invalid", !valid);
      const box = errorBox(form, input);
      if (box) box.textContent = valid ? "" : (input.dataset.error || "Please choose an option.");
      return valid;
    }
    const valid = input.checkValidity();
    if (!valid) {
      message = input.validity.valueMissing && input.type !== "checkbox" && input.tagName !== "SELECT" && !input.dataset.match
        ? "This field is required."
        : (input.dataset.error || input.validationMessage);
    }
    const target = input.type === "checkbox" ? input.closest(".check") : input;
    if (target) {
      target.classList.toggle("is-invalid", !valid);
      if (input.type !== "checkbox") target.classList.toggle("is-valid", valid && input.value !== "");
    }
    const box = errorBox(form, input);
    if (box) box.textContent = message;
    return valid;
  }

  function initValidation() {
    $$("form[data-validate]").forEach((form) => {
      const fields = $$("input, select, textarea", form).filter((el) => el.name && el.type !== "hidden");
      fields.forEach((input) => {
        const evt = input.type === "radio" || input.type === "checkbox" || input.tagName === "SELECT" ? "change" : "blur";
        input.addEventListener(evt, () => validateInput(form, input));
        input.addEventListener("input", () => {
          if (input.classList.contains("is-invalid")) validateInput(form, input);
          if (input.id && $(`[data-match="#${input.id}"]`, form)) {
            const confirm = $(`[data-match="#${input.id}"]`, form);
            if (confirm.value) validateInput(form, confirm);
          }
        });
      });
      form.addEventListener("submit", (e) => {
        const seen = new Set();
        let firstInvalid = null;
        fields.forEach((input) => {
          if (input.type === "radio") { if (seen.has(input.name)) return; seen.add(input.name); }
          if (!validateInput(form, input) && !firstInvalid) firstInvalid = input;
        });
        if (firstInvalid) {
          e.preventDefault();
          e.stopImmediatePropagation();
          firstInvalid.focus({ preventScroll: true });
          firstInvalid.scrollIntoView({ behavior: "smooth", block: "center" });
          return;
        }
        const btn = $("button[type=submit]", form);
        if (btn && !form.dataset.confirm) { btn.disabled = true; btn.classList.add("is-loading"); setTimeout(() => (btn.disabled = false), 8000); }
      });
    });
  }

  /* ---------- Confirmation for destructive actions ---------- */
  function initConfirm() {
    document.addEventListener("submit", (e) => {
      const form = e.target;
      if (form.dataset && form.dataset.confirm && !e.defaultPrevented) {
        if (!window.confirm(form.dataset.confirm)) e.preventDefault();
      }
    });
  }

  /* ---------- Auto-submit selects ---------- */
  function initAutoSubmit() {
    $$("[data-autosubmit]").forEach((el) => el.addEventListener("change", () => el.form && el.form.submit()));
  }

  /* ---------- AJAX donor search with loading state ---------- */
  function skeleton() {
    return '<div class="loader"><span class="loader-drop"></span> Searching donors…</div>' +
      '<div class="donor-grid">' + '<div class="skeleton-card"></div>'.repeat(6) + "</div>";
  }

  function initSearch() {
    const form = $("#search-form");
    const results = $("#results");
    if (!form || !results) return;
    let controller = null;

    async function run(pushState = true) {
      const params = new URLSearchParams(new FormData(form));
      for (const [k, v] of Array.from(params.entries())) if (!v) params.delete(k);
      const qs = params.toString();
      if (controller) controller.abort();
      controller = new AbortController();
      results.setAttribute("aria-busy", "true");
      results.innerHTML = skeleton();
      const started = performance.now();
      try {
        const res = await fetch(form.dataset.resultsUrl + "?" + qs, {
          headers: { "X-Requested-With": "fetch" }, signal: controller.signal, credentials: "same-origin",
        });
        if (!res.ok) throw new Error("HTTP " + res.status);
        const html = await res.text();
        const wait = Math.max(0, 350 - (performance.now() - started)); // let the loader be perceptible
        setTimeout(() => {
          results.innerHTML = html; // server-rendered, Jinja auto-escaped fragment
          results.setAttribute("aria-busy", "false");
          bindClear(results);
        }, wait);
        if (pushState) history.replaceState(null, "", form.action + "?" + qs);
      } catch (err) {
        if (err.name === "AbortError") return;
        results.setAttribute("aria-busy", "false");
        results.innerHTML = '<div class="empty-state"><h3>Search failed</h3><p>We could not reach the server. Please check your connection and try again.</p></div>';
      }
    }

    function clearFilters() {
      form.reset();
      $$("input[type=radio][name=blood_group]", form).forEach((r) => (r.checked = r.value === ""));
      $$("input[type=checkbox]", form).forEach((c) => (c.checked = false));
      $$("input[type=text], select", form).forEach((el) => (el.value = ""));
      run();
    }

    function bindClear(root) {
      $$("[data-clear-filters]", root).forEach((btn) => {
        if (btn.dataset.bound) return;
        btn.dataset.bound = "1";
        btn.addEventListener("click", clearFilters);
      });
    }

    form.addEventListener("submit", (e) => { e.preventDefault(); run(); });
    $$("input[type=radio], input[type=checkbox], select", form).forEach((el) => el.addEventListener("change", () => run()));
    bindClear(document);
  }

  document.documentElement.classList.remove("no-js");
  document.addEventListener("DOMContentLoaded", () => {
    initNav();
    initFlashes();
    initReveal();
    initCounters();
    initPasswords();
    initConfirm();
    initValidation();
    initAutoSubmit();
    initSearch();
  });
})();
