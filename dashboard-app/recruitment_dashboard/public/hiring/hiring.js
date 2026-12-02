/*
  Sequoia HR screen. Plain JavaScript, no libraries.
  Loads screen data from our own server methods (recruitment_dashboard.hiring.api),
  which check the user's role. All values are written with textContent,
  never as HTML, so applicant data cannot inject code into the page.
*/
(function () {
  "use strict";

  var API = "/api/method/recruitment_dashboard.hiring.api.";
  var STAGES = ["New", "Under review", "Shortlisted", "Interview", "Selected", "Offer sent", "Joined", "Rejected", "On hold"];

  function call(method, params, httpMethod) {
    var url = API + method;
    var opts = {
      method: httpMethod || "GET",
      credentials: "same-origin",
      headers: { "Accept": "application/json", "X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "" }
    };
    if (params && opts.method === "GET") url += "?" + new URLSearchParams(params).toString();
    return fetch(url, opts).then(function (r) {
      if (r.status === 401) {
        window.location.href = "/login?redirect-to=" + encodeURIComponent(window.location.pathname);
        throw new Error("signed out");
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (body) { return body.message; });
  }

  // data-field="details.new_this_week" or "stages.Under review" (stage names have spaces)
  function fill(data) {
    document.querySelectorAll("[data-field]").forEach(function (el) {
      var key = el.getAttribute("data-field");
      var dot = key.indexOf(".");
      var value = dot < 0 ? data[key] : (data[key.slice(0, dot)] || {})[key.slice(dot + 1)];
      if (value === undefined || value === null) return;
      el.textContent = String(value);
      if (el.classList.contains("count")) el.hidden = !value;
    });
  }

  function formatDate(iso, opts) {
    var d = new Date(iso + "T12:00:00");
    return d.toLocaleDateString("en-IN", opts);
  }

  function greeting() {
    var hour = new Date().getHours();
    var part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
    var name = document.body.getAttribute("data-first-name");
    return name ? part + ", " + name : part;
  }

  function cell(tag, text, cls) {
    var el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }

  function renderRoles(data) {
    var body = document.getElementById("roles-body");
    var foot = document.getElementById("roles-foot");
    body.textContent = "";
    foot.textContent = "";
    var totals = {}, grand = 0;
    STAGES.forEach(function (s) { totals[s] = 0; });

    data.by_role.forEach(function (row) {
      var tr = document.createElement("tr");
      tr.className = "link-row";
      var th = document.createElement("th");
      th.scope = "row";
      var a = cell("a", row.title);
      a.href = "/hiring/applications?job=" + encodeURIComponent(row.job_id || "");
      th.appendChild(a);
      tr.appendChild(th);
      STAGES.forEach(function (s) {
        var n = row.counts[s] || 0;
        totals[s] += n;
        tr.appendChild(cell("td", String(n), n ? "num" : "num zero"));
      });
      var total = cell("td", "");
      total.className = "num";
      total.appendChild(cell("strong", String(row.total)));
      tr.appendChild(total);
      grand += row.total;
      body.appendChild(tr);
    });

    document.getElementById("roles-none").hidden = data.by_role.length > 0;
    if (!data.by_role.length) return;
    var tr = document.createElement("tr");
    var th = cell("th", "All roles");
    th.scope = "row";
    tr.appendChild(th);
    STAGES.concat(["Total"]).forEach(function (s) {
      var td = document.createElement("td");
      td.className = "num";
      td.appendChild(cell("strong", String(s === "Total" ? grand : totals[s])));
      tr.appendChild(td);
    });
    foot.appendChild(tr);
  }

  function renderAttention(details) {
    var shown = 0;
    document.querySelectorAll("[data-attention]").forEach(function (li) {
      var n = details[li.getAttribute("data-attention")] || 0;
      li.hidden = !n;
      if (n) {
        shown++;
        var key = li.getAttribute("data-attention");
        var noun = key === "feedback_waiting" ? (n === 1 ? " interview" : " interviews") : (n === 1 ? " application" : " applications");
        li.querySelector(".n").textContent = n + noun;
      }
    });
    document.getElementById("attention-none").hidden = shown > 0;
  }

  function renderToday(list) {
    var ul = document.getElementById("today-list");
    var tpl = document.getElementById("today-row");
    list.forEach(function (iv) {
      var li = tpl.content.firstElementChild.cloneNode(true);
      li.querySelector('[data-slot="time"]').textContent = iv.from_time;
      li.querySelector('[data-slot="name"]').textContent = iv.applicant_name;
      li.querySelector('[data-slot="meta"]').textContent = iv.job_title + " · " + iv.round;
      ul.appendChild(li);
    });
    document.getElementById("today-none").hidden = list.length > 0;
  }

  function home() {
    document.querySelectorAll('[data-field="greeting"]').forEach(function (el) { el.textContent = greeting(); });
    call("get_home").then(function (data) {
      fill(data);
      var today = formatDate(data.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
      var week = formatDate(data.week_start, { day: "numeric", month: "short" }) + " - " +
                 formatDate(data.week_end, { day: "numeric", month: "short" });
      document.querySelector('[data-field="today_text"]').textContent = today;
      document.querySelector('[data-field="week_text"]').textContent = week;
      renderRoles(data);
      renderAttention(data.details);
      renderToday(data.interviews_today);
      document.getElementById("stage-cards").setAttribute("aria-busy", "false");
    }).catch(function () {
      document.getElementById("load-error").hidden = false;
    });
  }

  var screens = { home: home };
  var screen = document.body.getAttribute("data-screen");
  if (screens[screen]) screens[screen]();
})();
