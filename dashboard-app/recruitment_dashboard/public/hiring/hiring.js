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

  // Frappe puts user-facing error text in _server_messages (a JSON list of JSON strings).
  function serverMessage(body) {
    try {
      var list = JSON.parse(body._server_messages || "[]");
      var first = list.length ? JSON.parse(list[0]) : null;
      return first && typeof first.message === "string" ? first.message : "";
    } catch (e) { return ""; }
  }

  function call(method, params, httpMethod) {
    var url = API + method;
    var opts = {
      method: httpMethod || "GET",
      credentials: "same-origin",
      headers: { "Accept": "application/json", "X-Frappe-CSRF-Token": (window.frappe && window.frappe.csrf_token) || "" }
    };
    if (params && opts.method === "GET") url += "?" + new URLSearchParams(params).toString();
    if (params && opts.method === "POST") {
      opts.headers["Content-Type"] = "application/x-www-form-urlencoded";
      opts.body = new URLSearchParams(params).toString();
    }
    return fetch(url, opts).then(function (r) {
      if (r.status === 401) {
        window.location.href = "/login?redirect-to=" + encodeURIComponent(window.location.pathname);
        throw new Error("signed out");
      }
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (!r.ok) {
          var err = new Error("HTTP " + r.status);
          err.status = r.status;
          err.userMessage = serverMessage(body);
          throw err;
        }
        return body.message;
      });
    });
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
    // Quick links: the person's own saved filters (same roles as the list).
    call("list_saved_filters").then(function (data) {
      var list = document.getElementById("quick-list");
      data.filters.forEach(function (f) {
        var a = cell("a", f.label);
        a.href = savedFilterLink(f.filters);
        var span = cell("span", "", "grow");
        span.appendChild(a);
        var li = document.createElement("li");
        li.appendChild(span);
        list.appendChild(li);
      });
      document.getElementById("saved-none").hidden = data.filters.length > 0;
    }).catch(function () {});
  }

  // Address of the applications list with a saved filter applied (the list
  // reads its filters from the address, see readState).
  function savedFilterLink(f) {
    var params = new URLSearchParams();
    var stage = f.stage || "active";
    if (stage !== "active") params.set("stage", STAGES.indexOf(stage) >= 0 ? slug(stage) : stage);
    FILTER_KEYS.forEach(function (k) { if (f[k]) params.set(k, f[k]); });
    if (f.sort && f.sort !== "applied") params.set("sort", f.sort);
    if (f.order) params.set("order", f.order);
    var qs = params.toString();
    return "/hiring/applications" + (qs ? "?" + qs : "");
  }

  // --- Shared formatting ------------------------------------------------------

  var STAGE_CLASS = {
    "New": "st-new", "Under review": "st-review", "Shortlisted": "st-short", "Interview": "st-interview",
    "Selected": "st-selected", "Offer sent": "st-offer", "Joined": "st-joined", "Rejected": "st-rejected", "On hold": "st-hold"
  };

  function stageBadge(el, stage) {
    el.textContent = stage;
    el.className = "stage " + (STAGE_CLASS[stage] || "");
  }

  function slug(stage) { return stage.toLowerCase().replace(/ /g, "-"); }

  function months(n, fresher) {
    if (fresher) return "Fresher";
    n = n || 0;
    return Math.floor(n / 12) + " y " + (n % 12) + " m";
  }

  function monthsLong(n) {
    var y = Math.floor((n || 0) / 12), m = (n || 0) % 12;
    var parts = [];
    if (y) parts.push(y + (y === 1 ? " year" : " years"));
    if (m || !y) parts.push(m + (m === 1 ? " month" : " months"));
    return parts.join(" ");
  }

  function when(iso, withYear) {
    if (!iso) return "-";
    var d = new Date(iso);
    var opts = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false };
    if (withYear) opts.year = "numeric";
    return d.toLocaleString("en-IN", opts);
  }

  function monthText(ym) {
    if (!ym) return "-";
    var d = new Date(ym + "-01T12:00:00");
    return isNaN(d) ? ym : d.toLocaleDateString("en-IN", { month: "short", year: "numeric" });
  }

  function text(value) { return value === null || value === undefined || value === "" ? "-" : String(value); }

  // --- Applications list ------------------------------------------------------

  var FILTER_KEYS = ["q", "job", "teaching", "talent", "exp_min", "exp_max", "applied"];
  var FILTER_LABELS = {
    q: "Search", job: "Job role", teaching: "Teaching qualifications", talent: "Talent pool", exp_min: "Experience from",
    exp_max: "Experience up to", applied: "Applied"
  };
  var APPLIED_LABELS = { today: "Today", week: "This week", "30days": "Last 30 days" };
  // Each choice is its own group: CTET only, B.Ed. only, or both.
  var TEACHING_LABELS = { ctet: "CTET only", bed: "B.Ed. only", both: "Both CTET and B.Ed." };

  function readState() {
    var params = new URLSearchParams(window.location.search);
    var state = { stage: "active", sort: "applied", order: "", page: "1" };
    var stage = params.get("stage") || "active";
    if (stage === "all" || stage === "active") state.stage = stage;
    else STAGES.forEach(function (s) { if (slug(s) === stage || s === stage) state.stage = s; });
    FILTER_KEYS.forEach(function (k) { state[k] = params.get(k) || ""; });
    ["sort", "order", "page"].forEach(function (k) { if (params.get(k)) state[k] = params.get(k); });
    return state;
  }

  var LIST_KEY = "sqf-hiring-list";

  function writeState(state) {
    var params = new URLSearchParams();
    if (state.stage !== "active") params.set("stage", STAGES.indexOf(state.stage) >= 0 ? slug(state.stage) : state.stage);
    FILTER_KEYS.forEach(function (k) { if (state[k]) params.set(k, state[k]); });
    if (state.sort !== "applied") params.set("sort", state.sort);
    if (state.order) params.set("order", state.order);
    if (state.page !== "1") params.set("page", state.page);
    var qs = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (qs ? "?" + qs : ""));
    // Remembered for this browser tab only, so Previous / Next on an applicant
    // walks the same list (filters and order, never applicant data).
    try { window.sessionStorage.setItem(LIST_KEY, qs); } catch (e) { /* storage off: no Previous / Next */ }
  }

  function applications() {
    var state = readState();
    var jobTitles = {};
    var timer = null;

    FILTER_KEYS.forEach(function (k) { document.getElementById(k).value = state[k]; });

    function query() {
      var q = { stage: state.stage, sort: state.sort, page: state.page };
      if (state.order) q.order = state.order;
      FILTER_KEYS.forEach(function (k) { if (state[k]) q[k] = state[k]; });
      return q;
    }

    function renderTabs(tabs) {
      var nav = document.getElementById("stage-tabs");
      nav.textContent = "";
      [["active", "All active"]].concat(STAGES.map(function (s) { return [s, s]; })).concat([["all", "All"]]).forEach(function (t) {
        var a = cell("a", t[1]);
        a.href = "#";
        if (state.stage === t[0]) a.setAttribute("aria-current", "page");
        a.appendChild(cell("span", String(tabs[t[0]] || 0), "n"));
        a.addEventListener("click", function (e) {
          e.preventDefault();
          state.stage = t[0];
          state.page = "1";
          load();
        });
        nav.appendChild(a);
      });
    }

    function renderJobs(jobs) {
      var select = document.getElementById("job");
      if (select.options.length > 1) return;
      jobs.forEach(function (j) {
        var o = document.createElement("option");
        o.value = j.job_id;
        o.textContent = j.title;
        jobTitles[j.job_id] = j.title;
        select.appendChild(o);
      });
      select.value = state.job;
    }

    function renderPills() {
      var box = document.getElementById("pills");
      box.textContent = "";
      var any = false;
      FILTER_KEYS.forEach(function (k) {
        if (!state[k]) return;
        any = true;
        var value = k === "job" ? (jobTitles[state[k]] || state[k]) : k === "applied" ? APPLIED_LABELS[state[k]] :
          k === "teaching" ? TEACHING_LABELS[state[k]] : k === "talent" ? (state[k] === "yes" ? "Yes" : "No") : state[k];
        var pill = cell("button", FILTER_LABELS[k] + ": " + value + " ×", "btn btn-sm");
        pill.type = "button";
        pill.setAttribute("aria-label", "Remove filter " + FILTER_LABELS[k]);
        pill.addEventListener("click", function () {
          state[k] = "";
          document.getElementById(k).value = "";
          state.page = "1";
          load();
        });
        box.appendChild(pill);
      });
      document.getElementById("clear-all").hidden = !any;
    }

    function renderSort() {
      document.querySelectorAll("th[data-sort]").forEach(function (th) {
        var key = th.getAttribute("data-sort");
        var btn = th.querySelector("button");
        var icon = btn.querySelector(".sort-icon");
        if (icon) icon.remove();
        th.removeAttribute("aria-sort");
        if (key === state.sort) {
          var desc = (state.order || (key === "applied" || key === "experience" ? "desc" : "asc")) === "desc";
          th.setAttribute("aria-sort", desc ? "descending" : "ascending");
          var span = cell("span", desc ? " ▼" : " ▲", "sort-icon");
          span.setAttribute("aria-hidden", "true");
          btn.appendChild(span);
        }
      });
    }

    function renderRows(data) {
      var body = document.getElementById("rows");
      body.textContent = "";
      data.rows.forEach(function (row) {
        var href = "/hiring/applications/" + encodeURIComponent(row.reference);
        var tr = document.createElement("tr");
        tr.className = "link-row";
        var ref = cell("td", "", "mono");
        var a1 = cell("a", row.reference);
        a1.href = href;
        ref.appendChild(a1);
        tr.appendChild(ref);
        var name = document.createElement("td");
        var a2 = document.createElement("a");
        a2.href = href;
        a2.appendChild(cell("strong", row.applicant_name || "-"));
        name.appendChild(a2);
        tr.appendChild(name);
        tr.appendChild(cell("td", text(row.job_title)));
        var st = document.createElement("td");
        var badge = document.createElement("span");
        stageBadge(badge, row.stage);
        st.appendChild(badge);
        tr.appendChild(st);
        tr.appendChild(cell("td", months(row.experience_months, row.is_fresher), "num"));
        tr.appendChild(cell("td", row.ctet ? "Yes" : "No", row.ctet ? "yes" : "no"));
        tr.appendChild(cell("td", row.bed ? "Yes" : "No", row.bed ? "yes" : "no"));
        tr.appendChild(cell("td", text(row.highest_qualification)));
        tr.appendChild(cell("td", when(row.applied_at), "nowrap"));
        body.appendChild(tr);
      });
      body.setAttribute("aria-busy", "false");
      document.getElementById("rows-none").hidden = data.rows.length > 0;
      var from = data.total ? (data.page - 1) * data.page_size + 1 : 0;
      var to = Math.min(data.total, data.page * data.page_size);
      document.getElementById("showing").textContent = "Showing " + from + "-" + to + " of " + data.total;
      document.getElementById("prev").disabled = data.page <= 1;
      document.getElementById("next").disabled = data.page >= data.page_count;
      document.querySelector('[data-list="total"]').textContent = data.tabs.all + (data.tabs.all === 1 ? " application" : " applications");
    }

    // Only the newest search may fill the list: a slow reply to an older
    // filter used to overwrite newer results (review 2026-12-04).
    var latest = 0;

    function load() {
      writeState(state);
      renderPills();
      renderSort();
      document.getElementById("rows").setAttribute("aria-busy", "true");
      var mine = ++latest;
      call("list_applications", query()).then(function (data) {
        if (mine !== latest) return;
        state.page = String(data.page);
        document.getElementById("load-error").hidden = true;
        renderJobs(data.jobs);
        renderPills();
        renderTabs(data.tabs);
        renderRows(data);
      }).catch(function () {
        if (mine === latest) document.getElementById("load-error").hidden = false;
      });
    }

    FILTER_KEYS.forEach(function (k) {
      var el = document.getElementById(k);
      var handler = function () {
        state[k] = el.value.trim();
        state.page = "1";
        load();
      };
      if (k === "q" || k === "exp_min" || k === "exp_max") {
        el.addEventListener("input", function () {
          clearTimeout(timer);
          timer = setTimeout(handler, 350);
        });
      } else {
        el.addEventListener("change", handler);
      }
    });
    // Saved filters: personal, checked again on the server.
    var saved = [];
    function renderSaved() {
      var select = document.getElementById("saved");
      select.textContent = "";
      var first = cell("option", saved.length ? "Saved filters…" : "No saved filters yet");
      first.value = "";
      select.appendChild(first);
      saved.forEach(function (f) {
        var o = cell("option", f.label);
        o.value = f.id;
        select.appendChild(o);
      });
      var list = document.getElementById("saved-list");
      list.textContent = "";
      saved.forEach(function (f) {
        var li = document.createElement("li");
        li.appendChild(cell("span", f.label));
        var del = cell("button", "Delete", "btn btn-sm btn-ghost");
        del.type = "button";
        del.style.color = "var(--accent-text)";
        del.setAttribute("aria-label", "Delete saved filter " + f.label);
        del.addEventListener("click", function () {
          call("delete_filter", { id: f.id }, "POST").then(function (data) {
            saved = data.filters;
            renderSaved();
          }).catch(function (err) {
            document.getElementById("save-error").textContent = err.userMessage || "The filter could not be deleted.";
          });
        });
        li.appendChild(del);
        list.appendChild(li);
      });
      document.getElementById("saved-manage").hidden = saved.length === 0;
    }
    function currentFilter() {
      var f = {};
      if (state.stage !== "active") f.stage = state.stage;
      FILTER_KEYS.forEach(function (k) { if (state[k]) f[k] = state[k]; });
      if (state.sort !== "applied") f.sort = state.sort;
      if (state.order) f.order = state.order;
      return f;
    }
    function describe(f) {
      var parts = ['stage "' + (f.stage === "all" ? "All" : f.stage || "All active") + '"'];
      FILTER_KEYS.forEach(function (k) {
        if (!f[k]) return;
        var value = k === "job" ? (jobTitles[f[k]] || f[k]) : k === "applied" ? APPLIED_LABELS[f[k]] :
          k === "teaching" ? TEACHING_LABELS[f[k]] : k === "talent" ? (f[k] === "yes" ? "Yes" : "No") : f[k];
        parts.push(FILTER_LABELS[k] + ": " + value);
      });
      return "Saves: " + parts.join(", ") + ".";
    }
    call("list_saved_filters").then(function (data) { saved = data.filters; renderSaved(); }).catch(function () {});
    document.getElementById("saved").addEventListener("change", function () {
      var id = this.value;
      var f = saved.filter(function (x) { return x.id === id; })[0];
      if (!f) return;
      state.stage = f.filters.stage || "active";
      state.sort = f.filters.sort || "applied";
      state.order = f.filters.order || "";
      FILTER_KEYS.forEach(function (k) { state[k] = f.filters[k] || ""; document.getElementById(k).value = state[k]; });
      state.page = "1";
      this.value = "";
      load();
    });
    document.getElementById("save-open").addEventListener("click", function () {
      document.getElementById("save-summary").textContent = describe(currentFilter());
      document.getElementById("save-error").textContent = "";
      document.getElementById("fname").value = "";
      setTimeout(function () { document.getElementById("fname").focus(); }, 50);
    });
    document.getElementById("save-confirm").addEventListener("click", function () {
      var btn = this;
      btn.disabled = true;
      call("save_filter", { label: document.getElementById("fname").value, filters: JSON.stringify(currentFilter()) }, "POST")
        .then(function (data) {
          saved = data.filters;
          renderSaved();
          window.location.hash = "";
        }).catch(function (err) {
          document.getElementById("save-error").textContent = err.userMessage || "The filter could not be saved.";
        }).then(function () { btn.disabled = false; });
    });

    document.getElementById("clear-all").addEventListener("click", function () {
      FILTER_KEYS.forEach(function (k) { state[k] = ""; document.getElementById(k).value = ""; });
      state.page = "1";
      load();
    });
    document.querySelectorAll("th[data-sort] button").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var key = btn.parentNode.getAttribute("data-sort");
        var defaultDesc = key === "applied" || key === "experience";
        if (state.sort === key) {
          var current = state.order || (defaultDesc ? "desc" : "asc");
          state.order = current === "desc" ? "asc" : "desc";
        } else {
          state.sort = key;
          state.order = "";
        }
        state.page = "1";
        load();
      });
    });
    document.getElementById("prev").addEventListener("click", function () {
      state.page = String(Math.max(1, +state.page - 1));
      load();
    });
    document.getElementById("next").addEventListener("click", function () {
      state.page = String(+state.page + 1);
      load();
    });
    load();
  }

  // --- Applicant page -----------------------------------------------------------

  function setA(key, value) {
    document.querySelectorAll('[data-a="' + key + '"]').forEach(function (el) { el.textContent = text(value); });
  }

  function fileSize(n) {
    if (!n) return "";
    return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
  }

  var SCAN_TEXT = { Pending: ["Scanning…", "wait"], Clean: ["Clean", "ok"], Quarantined: ["Held by virus scan", "bad"] };
  function scanBadge(status) {
    var t = SCAN_TEXT[status] || [text(status), ""];
    return cell("span", t[0], "scan " + t[1]);
  }

  function regenerate(button, errorBox, after) {
    errorBox.textContent = "";
    button.disabled = true;
    call("regenerate_record", { reference: document.body.getAttribute("data-reference") }, "POST").then(after).catch(function (err) {
      errorBox.textContent = err.userMessage || "A new version could not be created. Please try again.";
    }).then(function () { button.disabled = false; });
  }

  function applicant() {
    var reference = document.body.getAttribute("data-reference");

    function render(d) {
      var sections = {};
      d.sections.forEach(function (s) { sections[s] = true; });
      // The server sent nothing for other sections; remove their empty boxes.
      document.querySelectorAll("[data-section]").forEach(function (el) {
        if (!sections[el.getAttribute("data-section")]) el.remove();
      });

      var initials = (d.applicant_name || "").split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join("").toUpperCase();
      setA("initials", initials);
      setA("applicant_name", d.applicant_name);
      setA("job_title", d.job_title);
      setA("reference", d.reference);
      setA("applied_text", "Applied " + when(d.applied_at, true));
      setA("experience_text", d.is_fresher ? "Fresher" : months(d.experience_months) + " experience");
      document.querySelectorAll('[data-a="stage"]').forEach(function (el) { stageBadge(el, d.stage); });
      var since = d.stage_since ? "Since " + when(d.stage_since) : "";
      setA("stage_text", since + (d.stage_by ? " · moved by " + d.stage_by : ""));

      if (d.candidate) {
        setA("candidate.applicant_name", d.candidate.applicant_name);
        setA("candidate.email", d.candidate.email);
        setA("candidate.position", d.candidate.position);
        document.querySelector('[data-a="category_text"]').textContent = d.candidate.category ? "· " + d.candidate.category : "";
        setA("talent_text", d.candidate.talent_pool_consent ? "Agreed to be kept on file for 24 months" : "Not agreed");
        // Other applications from the same email address (checkpoint 6).
        var also = d.also_applied || [];
        var alsoDd = document.getElementById("also-dd");
        alsoDd.textContent = "";
        also.forEach(function (o, i) {
          if (i) alsoDd.appendChild(document.createElement("br"));
          var a = cell("a", (o.job_title || "-") + " (" + o.reference + ")");
          a.href = "/hiring/applications/" + encodeURIComponent(o.reference);
          alsoDd.appendChild(a);
          alsoDd.appendChild(cell("span", " · " + o.stage, "muted small"));
        });
        alsoDd.hidden = document.getElementById("also-dt").hidden = also.length === 0;
      }

      if (d.qualifications) {
        setA("ctet_text", "CTET: " + (d.ctet ? "Yes" : "No"));
        setA("bed_text", "B.Ed.: " + (d.bed ? "Yes" : "No"));
        var qb = document.getElementById("qual-rows");
        qb.textContent = ""; // render() runs again after Reveal, a note or a stage move
        d.qualifications.forEach(function (q) {
          var tr = document.createElement("tr");
          tr.appendChild(cell("td", text(q.level)));
          tr.appendChild(cell("td", text(q.qualification)));
          tr.appendChild(cell("td", text(q.board)));
          tr.appendChild(cell("td", text(q.year), "num"));
          tr.appendChild(cell("td", text(q.result)));
          tr.appendChild(cell("td", text(q.subjects)));
          qb.appendChild(tr);
        });
      }

      if (d.experience) {
        setA("experience_total", d.is_fresher ? "Fresher" : "Total " + monthsLong(d.experience_months));
        var eb = document.getElementById("exp-rows");
        eb.textContent = "";
        d.experience.forEach(function (e) {
          var tr = document.createElement("tr");
          tr.appendChild(cell("td", text(e.designation)));
          tr.appendChild(cell("td", text(e.organization)));
          tr.appendChild(cell("td", text(e.post_held)));
          tr.appendChild(cell("td", monthText(e.from_month)));
          tr.appendChild(cell("td", e.current ? "Current job" : monthText(e.to_month)));
          tr.appendChild(cell("td", months(e.total_months), "num"));
          eb.appendChild(tr);
        });
        document.getElementById("exp-table").hidden = !d.experience.length;
        document.getElementById("exp-none").hidden = d.experience.length > 0;
      }

      if (d.salary) {
        setA("salary.current", d.salary.current_ctc_lpa === null ? null : d.salary.current_ctc_lpa + " LPA");
        setA("salary.expected", d.salary.expected_ctc_lpa === null ? null : d.salary.expected_ctc_lpa + " LPA");
        setA("salary.notice", d.salary.notice_period);
      }

      if (d.documents) {
        var list = document.getElementById("doc-list");
        var viewer = "/hiring/applications/" + encodeURIComponent(reference) + "/documents";
        list.textContent = "";
        d.documents.forEach(function (doc) {
          // HR Admin and Manager open clean files in the viewer; others see the list only.
          var item = cell(doc.can_open ? "a" : "span", "", "doc" + (doc.status === "Quarantined" ? " quarantined" : ""));
          if (doc.can_open) item.href = viewer + "?open=" + encodeURIComponent(doc.slot);
          else item.setAttribute("aria-disabled", "true");
          item.appendChild(cell("span", doc.type, "ico " + (doc.type === "PDF" ? "pdf" : (doc.type === "JPG" || doc.type === "PNG") ? "img" : "")));
          var wrap = document.createElement("span");
          wrap.appendChild(cell("span", doc.label, "t"));
          var detail = [fileSize(doc.size), doc.same_as ? "same file as " + doc.same_as : ""].filter(Boolean).join(" · ");
          var line = cell("span", detail ? detail + " · " : "", "s");
          line.appendChild(scanBadge(doc.status));
          wrap.appendChild(line);
          item.appendChild(wrap);
          list.appendChild(item);
        });
        document.getElementById("docs-none").hidden = d.documents.length > 0;
        var pending = d.documents.some(function (doc) { return doc.status === "Pending"; });
        document.getElementById("docs-note").textContent = pending
          ? "Files are opened only after the virus scan." : (d.can_open_documents ? "Opening a file is recorded" : "");
        renderRecords(d, viewer);
        // Refresh while the virus scan is still running (up to 2 minutes).
        if (pending && polls < 24) { polls += 1; window.setTimeout(load, 5000); }
      }

      if (d.declaration) {
        setA("declaration_version", d.declaration.version ? "Version " + d.declaration.version : "");
        setA("declaration.text", d.declaration.text);
        var acc = document.querySelector('[data-a="declaration_accepted"]');
        acc.textContent = d.declaration.accepted ? "Yes" : "No";
        acc.className = d.declaration.accepted ? "yes" : "no";
        setA("declaration.typed_name", d.declaration.typed_name);
        var sig = document.querySelector('[data-a="signature_text"]');
        sig.textContent = "";
        if (!d.declaration.signature_provided) sig.textContent = "Not provided";
        else if (d.declaration.signature_can_open) {
          sig.appendChild(document.createTextNode("Provided · "));
          var view = cell("a", "View signature");
          view.href = "/hiring/applications/" + encodeURIComponent(reference) + "/documents?open=signature";
          sig.appendChild(view);
        } else {
          sig.appendChild(document.createTextNode("Provided "));
          if (d.declaration.signature_status) sig.appendChild(scanBadge(d.declaration.signature_status));
        }
        setA("submitted_text", when(d.declaration.submitted_at, true));
      }

      if (d.notes) {
        document.getElementById("note-form").hidden = !d.can_add_note;
        var nl = document.getElementById("note-list");
        nl.textContent = "";
        d.notes.forEach(function (n) {
          var li = document.createElement("li");
          li.style.display = "block";
          var p = cell("p", n.note);
          p.style.margin = "0";
          p.style.whiteSpace = "pre-line";
          li.appendChild(p);
          li.appendChild(cell("span", text(n.by) + " · " + when(n.at), "small muted"));
          nl.appendChild(li);
        });
        document.getElementById("notes-none").hidden = d.notes.length > 0;
      }

      if (d.history) {
        var hl = document.getElementById("history-list");
        hl.textContent = "";
        d.history.forEach(function (h) {
          var li = document.createElement("li");
          if (h.event === "Stage changed") {
            li.appendChild(document.createTextNode("Stage: " + text(h.from_stage) + " → "));
            li.appendChild(cell("strong", text(h.to_stage)));
          } else {
            li.textContent = h.event === "Received" ? "Received from the website" : h.event;
            if (h.detail) li.appendChild(cell("span", " · " + h.detail, "muted"));
          }
          li.appendChild(cell("span", text(h.by) + " · " + when(h.at), "when"));
          hl.appendChild(li);
        });
      }
      renderStage(d);
      renderApplicantInterviews(d);
      document.getElementById("applicant").setAttribute("aria-busy", "false");
    }

    var polls = 0;
    var current = null;
    var pendingMove = null;

    var MOVE_LABELS = {
      "Under review": "Move to Under review", "Shortlisted": "Shortlist", "Selected": "Select",
      "Offer sent": "Offer sent", "Joined": "Joined", "On hold": "On hold", "Rejected": "Reject"
    };

    function stageButton(label, cls, onClick) {
      var b = cell("button", label, "btn " + (cls || ""));
      b.type = "button";
      b.addEventListener("click", onClick);
      return b;
    }

    var EMAIL_TEXT = {
      "Shortlisted": "Send the applicant the standard \"shortlisted\" email",
      "Offer sent": "Send the applicant the standard \"offer\" email (no salary or details; HR follows up)"
    };

    // "+919000000101" is hard to read out; show "+91 90000 00101" (review 2026-12-08).
    // Anything that is not an Indian mobile number is shown as stored.
    function readablePhone(value) {
      var m = /^\+91(\d{5})(\d{5})$/.exec(String(value || "").replace(/\s+/g, ""));
      return m ? "+91 " + m[1] + " " + m[2] : value;
    }

    function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

    // What a move does to open interviews (review 2026-12-04), shown before HR confirms.
    function interviewNote(target, o) {
      var done = o.interviews_done || 0, ahead = o.interviews_ahead || 0;
      if (target === "Selected" && (done || ahead)) {
        var parts = [];
        if (done) parts.push(plural(done, "interview that took place", "interviews that took place") + " will be closed as cleared.");
        if (ahead) parts.push(plural(ahead, "upcoming interview", "upcoming interviews") + " will be cancelled, and everyone on " + (ahead === 1 ? "it" : "them") + " is told now.");
        return parts.join(" ");
      }
      if (target === "Rejected" && ahead) {
        return plural(ahead, "upcoming interview", "upcoming interviews") + " will be cancelled. The interview panel is told after 2 hours (straight away if the interview is less than 2 hours away), and the applicant only if the email above is ticked. Undoing the rejection before then sends nothing. Interviews that already took place are kept with their feedback.";
      }
      if (target === "undo" && o.interviews_restorable) {
        return plural(o.interviews_restorable, "upcoming interview", "upcoming interviews") + " cancelled by the rejection will come back. Anyone who was already told about the cancellation gets a new invitation.";
      }
      return "";
    }

    function openMove(target, title, textLine, button, noteLabel, noteRequired) {
      pendingMove = { target: target, noteRequired: noteRequired };
      var ivNote = interviewNote(target, (current && current.stage_options) || {});
      document.getElementById("mv-interviews").textContent = ivNote;
      document.getElementById("mv-interviews").hidden = !ivNote;
      var canEmail = current && current.stage_options && (current.stage_options.email_moves || []).indexOf(target) >= 0;
      document.getElementById("mv-email-field").hidden = !(canEmail && EMAIL_TEXT[target]);
      document.getElementById("mv-email").checked = true;
      document.getElementById("mv-email-text").textContent = EMAIL_TEXT[target] || "";
      document.getElementById("mv-title").textContent = title;
      document.getElementById("mv-text").textContent = textLine;
      document.getElementById("mv-confirm").textContent = button;
      document.getElementById("mv-note-label").textContent = noteLabel;
      document.getElementById("mv-note").value = "";
      document.getElementById("mv-error").textContent = "";
      window.location.hash = "move";
    }

    function renderStage(d) {
      current = d;
      var box = document.getElementById("stage-actions");
      box.textContent = "";
      var o = d.stage_options || {};
      var name = d.applicant_name || "this applicant";
      (o.moves || []).forEach(function (target) {
        if (target === "Rejected") {
          box.appendChild(stageButton("Reject", "btn-danger", function () {
            document.getElementById("rej-title").textContent = "Reject " + name + "?";
            document.getElementById("rej-error").textContent = "";
            document.getElementById("rej-details").value = "";
            document.getElementById("rej-email").checked = true;
            var rejNote = interviewNote("Rejected", o);
            document.getElementById("rej-interviews").textContent = rejNote;
            document.getElementById("rej-interviews").hidden = !rejNote;
            window.location.hash = "reject";
          }));
        } else if (target === "On hold") {
          box.appendChild(stageButton("On hold", "", function () {
            openMove("On hold", "Put " + name + " on hold?", "They can be moved back to the stage they are in now.", "Put on hold", "Reason (optional)", false);
          }));
        } else {
          box.appendChild(stageButton(MOVE_LABELS[target] || target, "btn-primary", function () {
            openMove(target, (MOVE_LABELS[target] || target) + ": " + name + "?", "Stage: " + d.stage + " → " + target + ".", MOVE_LABELS[target] || target, "Note (optional)", false);
          }));
        }
      });
      if (o.back_to) {
        box.appendChild(stageButton("Back to " + o.back_to, "btn-primary", function () {
          openMove("back", "Move " + name + " back?", "Stage: On hold → " + o.back_to + ".", "Move back", "Note (optional)", false);
        }));
      }
      if (o.undo_to) {
        box.appendChild(stageButton("Undo rejection", "", function () {
          openMove("undo", "Undo the rejection of " + name + "?", "Stage: Rejected → " + o.undo_to + ". Only HR Admin can do this.", "Undo rejection", "Reason (required)", true);
        }));
      }
      if (o.can_schedule) {
        var a = cell("a", "Schedule interview", "btn");
        a.href = "/hiring/interviews?schedule=" + encodeURIComponent(reference) + "#schedule";
        box.appendChild(a);
      }
      document.getElementById("stage-hint").hidden = !box.children.length;
      fillReasons(o.reasons || []);
    }

    function renderApplicantInterviews(d) {
      var section = document.getElementById("interviews");
      var list = d.interviews || [];
      var canSchedule = d.stage_options && d.stage_options.can_schedule;
      section.hidden = !list.length && !canSchedule;
      var ul = document.getElementById("iv-list");
      ul.textContent = "";
      list.forEach(function (iv) {
        var li = document.createElement("li");
        li.style.display = "block";
        var head = cell("strong", iv.round);
        li.appendChild(head);
        li.appendChild(cell("span", " · " + formatDate(iv.date, { weekday: "short", day: "numeric", month: "short" }) + ", " + iv.start + "-" + iv.end + " · " + iv.mode, "small"));
        li.appendChild(document.createTextNode(" "));
        li.appendChild(cell("span", iv.status, "tag"));
        if (iv.interviewers && iv.interviewers.length) li.appendChild(cell("div", iv.interviewers.join(", "), "small muted"));
        if (iv.feedback_count) {
          var fb = cell("div", "", "small");
          fb.appendChild(cell("span", stars(iv.average_rating), "stars"));
          fb.appendChild(document.createTextNode(" " + iv.recommend_count + " of " + iv.feedback_count + " recommend"));
          li.appendChild(fb);
        }
        (iv.feedback || []).forEach(function (f) {
          var p = cell("p", "", "small");
          p.style.margin = "4px 0 0";
          p.style.whiteSpace = "pre-line";
          p.appendChild(cell("strong", f.by + " (" + (f.result === "Cleared" ? "recommends" : "does not recommend") + ", " + f.rating + "/5): "));
          p.appendChild(document.createTextNode(f.comments || "-"));
          li.appendChild(p);
        });
        if (iv.can_give_feedback) {
          var give = cell("a", "Give your feedback", "small");
          give.href = "/hiring/interviews/" + encodeURIComponent(d.reference);
          li.appendChild(cell("div", "", ""));
          li.lastChild.appendChild(give);
        }
        if (iv.can_change || iv.can_decide) {
          var link = cell("a", "Manage on the Interviews page", "small");
          link.href = "/hiring/interviews#iv-" + encodeURIComponent(iv.interview);
          li.appendChild(cell("div", "", ""));
          li.lastChild.appendChild(link);
        }
        ul.appendChild(li);
      });
      document.getElementById("iv-none").hidden = list.length > 0;
    }

    function moveStage(params, errorBox, button) {
      errorBox.textContent = "";
      button.disabled = true;
      params.reference = reference;
      params.expected = current ? current.stage : "";
      return call("move_stage", params, "POST").then(function () {
        window.location.hash = "";
        return load();
      }).catch(function (err) {
        errorBox.textContent = err.userMessage || "The stage could not be changed. Please refresh and try again.";
      }).then(function () { button.disabled = false; });
    }

    var mvConfirm = document.getElementById("mv-confirm");
    if (mvConfirm) mvConfirm.addEventListener("click", function () {
      var note = document.getElementById("mv-note").value.trim();
      var errorBox = document.getElementById("mv-error");
      if (pendingMove.noteRequired && !note) { errorBox.textContent = "Please give a reason."; return; }
      var withEmail = !document.getElementById("mv-email-field").hidden && document.getElementById("mv-email").checked;
      moveStage({ target: pendingMove.target, details: note, send_email: withEmail ? "1" : "0" }, errorBox, mvConfirm);
    });
    var rejConfirm = document.getElementById("rej-confirm");
    if (rejConfirm) rejConfirm.addEventListener("click", function () {
      var reason = document.getElementById("rej-reason").value;
      var details = document.getElementById("rej-details").value.trim();
      var errorBox = document.getElementById("rej-error");
      if (!reason) { errorBox.textContent = "Choose a reason."; return; }
      if (reason === "Other" && !details) { errorBox.textContent = "Please explain the reason."; return; }
      moveStage({ target: "Rejected", reason: reason, details: details,
                  send_email: document.getElementById("rej-email").checked ? "1" : "0" }, errorBox, rejConfirm);
    });

    function renderRecords(d, viewer) {
      var box = document.getElementById("record-box");
      if (!d.records) { box.hidden = true; return; }
      box.hidden = false;
      var ul = document.getElementById("record-list");
      ul.textContent = "";
      d.records.forEach(function (r) {
        var li = document.createElement("li");
        var a = cell("a", "Application record v" + r.version + " (PDF)");
        a.href = viewer + "?open=record-" + r.version;
        li.appendChild(a);
        li.appendChild(cell("span", " · " + when(r.created_at, true) + " · " + fileSize(r.size), "small muted"));
        ul.appendChild(li);
      });
      document.getElementById("record-none").hidden = d.records.length > 0;
      document.getElementById("record-regen").hidden = !d.can_regenerate;
    }

    var regen = document.getElementById("record-regen-btn");
    if (regen) regen.addEventListener("click", function () {
      regenerate(regen, document.getElementById("record-regen-error"), load);
    });

    function load() {
      return call("get_applicant", { reference: reference }).then(render).catch(function () {
        document.getElementById("load-error").hidden = false;
      });
    }

    var personal = document.getElementById("personal");
    if (personal) {
      var confirmReveal = document.getElementById("reveal-confirm");
      confirmReveal.addEventListener("click", function () {
        // One click, one reveal: a double click used to record two reveals and
        // break the page (review 2026-12-04).
        if (confirmReveal.disabled) return;
        confirmReveal.disabled = true;
        var errorBox = document.getElementById("reveal-error");
        errorBox.textContent = "";
        call("reveal_personal", { reference: reference }, "POST").then(function (p) {
          var address = [p.address_line1, p.address_line2, p.city, p.state, p.pin_code].filter(Boolean).join(", ");
          var dob = p.date_of_birth ? new Date(p.date_of_birth + "T12:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : null;
          var values = { date_of_birth: dob, phone_number: readablePhone(p.phone_number), father_husband_name: p.father_husband_name, address: address };
          document.querySelectorAll("[data-p]").forEach(function (el) {
            el.textContent = text(values[el.getAttribute("data-p")]);
            el.classList.remove("masked");
          });
          var opener = document.getElementById("reveal-open");
          if (opener) opener.remove();
          document.getElementById("reveal-note").textContent = "Shown and recorded. The details hide again when you leave the page.";
          window.location.hash = "candidate";
          load();
        }).catch(function (err) {
          errorBox.textContent = err.userMessage || "The details could not be shown. Please try again.";
          confirmReveal.disabled = false;
        });
      });
    }

    var form = document.getElementById("note-form");
    if (form) {
      form.addEventListener("submit", function () {
        var box = document.getElementById("note");
        var errorBox = document.getElementById("note-error");
        var button = document.getElementById("note-add");
        errorBox.textContent = "";
        if (!box.value.trim()) { errorBox.textContent = "Write a note first."; return; }
        button.disabled = true;
        call("add_note", { reference: reference, note: box.value }, "POST").then(function () {
          box.value = "";
          return load();
        }).catch(function (err) {
          errorBox.textContent = err.userMessage || "The note could not be saved. Please try again.";
        }).then(function () { button.disabled = false; });
      });
    }

    // First open by HR Admin or Manager moves New to Under review (the server
    // decides and records it), then the page loads.
    flipBar(reference, "");
    call("mark_opened", { reference: reference }, "POST").catch(function () {}).then(load);
  }

  // ----- Previous / Next through the list (2026-12-07) -----
  // suffix is "" for the applicant page and "/cv" for the Standard CV, so
  // each button keeps you on the same kind of page.
  function flipBar(reference, suffix) {
    var bar = document.getElementById("flip");
    if (!bar) return;
    var qs = null;
    try { qs = window.sessionStorage.getItem(LIST_KEY); } catch (e) { qs = null; }
    if (qs === null) return; // not opened from the list in this tab
    var listHref = "/hiring/applications" + (qs ? "?" + qs : "");
    document.getElementById("flip-list").href = listHref;
    var back = document.getElementById("back-to-list");
    if (back) back.href = listHref;
    var params = {};
    new URLSearchParams(qs).forEach(function (value, key) {
      if (key !== "page") params[key] = value;
    });
    if (params.stage && STAGES.indexOf(params.stage) < 0) {
      // The address uses "under-review"; the server wants "Under review".
      STAGES.forEach(function (s) { if (slug(s) === params.stage) params.stage = s; });
    }
    params.reference = reference;
    call("list_neighbours", params).then(function (n) {
      if (!n.position) return; // no longer in that list (for example after a stage move)
      document.getElementById("flip-pos").textContent = n.position + " of " + n.total;
      [["flip-prev", n.previous], ["flip-next", n.next]].forEach(function (pair) {
        var a = document.getElementById(pair[0]);
        if (pair[1]) {
          a.href = "/hiring/applications/" + encodeURIComponent(pair[1]) + suffix;
          a.removeAttribute("aria-disabled");
        }
      });
      bar.hidden = false;
    }).catch(function () {});
  }

  // ----- Standard CV (/hiring/applications/<reference>/cv, 2026-12-07) -----
  // One fixed layout for every applicant, from the form answers only. Uses
  // get_applicant, so each role sees the same sections as on the applicant page.
  function cvScreen() {
    var reference = document.body.getAttribute("data-reference");

    function row(title, sub, right, rightSmall) {
      var r = cell("div", "", "cv-row");
      var left = cell("div", "");
      left.appendChild(cell("div", text(title), "t"));
      if (sub) left.appendChild(cell("div", sub, "s"));
      var end = cell("div", "", "r");
      end.appendChild(cell("strong", right || ""));
      end.appendChild(cell("span", rightSmall || ""));
      r.appendChild(left);
      r.appendChild(end);
      return r;
    }

    function box(label, value) {
      var b = cell("div", "", "cv-box");
      b.appendChild(cell("span", label));
      b.appendChild(cell("strong", value));
      return b;
    }

    function render(d) {
      var sections = {};
      d.sections.forEach(function (s) { sections[s] = true; });
      document.querySelectorAll("#cv-page [data-section]").forEach(function (el) {
        if (!sections[el.getAttribute("data-section")]) el.remove();
      });
      var initials = (d.applicant_name || "").split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join("").toUpperCase();
      setA("initials", initials);
      setA("applicant_name", d.applicant_name);
      setA("job_title", d.job_title);
      setA("reference", d.reference);
      setA("applied_text", "Applied " + when(d.applied_at, true));
      document.querySelector('[data-a="category_text"]').textContent = d.job_category ? " · " + d.job_category : "";
      document.querySelectorAll('[data-a="stage"]').forEach(function (el) { stageBadge(el, d.stage); });

      var exp = document.getElementById("cv-exp");
      exp.textContent = "";
      if (d.is_fresher) {
        exp.appendChild(cell("strong", "Fresher"));
      } else {
        exp.appendChild(cell("strong", monthsLong(d.experience_months)));
        exp.appendChild(document.createTextNode(" experience"));
      }
      if (d.salary && d.salary.notice_period) {
        setA("notice_text", d.salary.notice_period);
        document.getElementById("cv-notice").hidden = false;
      }

      var jobs = document.getElementById("cv-jobs");
      if (jobs) {
        jobs.textContent = "";
        if (d.is_fresher || !(d.experience || []).length) {
          jobs.appendChild(row("Fresher", "No work experience yet", "", ""));
        }
        // Latest job first, as on most CVs.
        (d.experience || []).slice().sort(function (a, b) {
          return (b.from_month || "").localeCompare(a.from_month || "");
        }).forEach(function (e) {
          var sub = [e.organization, e.post_held ? "post held: " + e.post_held : ""].filter(Boolean).join(" · ");
          var dates = monthText(e.from_month) + " - " + (e.current ? "now" : monthText(e.to_month));
          jobs.appendChild(row(e.designation, sub, dates, e.total_months ? months(e.total_months) : ""));
        });
      }

      var edu = document.getElementById("cv-edu");
      if (edu) {
        edu.textContent = "";
        // Highest first: the server sends them from Class X upwards.
        (d.qualifications || []).slice().reverse().forEach(function (q) {
          var sub = [q.board, q.subjects].filter(Boolean).join(" · ");
          edu.appendChild(row(q.qualification || q.level, sub, q.result || "", q.year ? String(q.year) : ""));
        });
      }

      var boxes = document.getElementById("cv-boxes");
      boxes.textContent = "";
      boxes.appendChild(box("CTET", d.ctet ? "Yes" : "No"));
      boxes.appendChild(box("B.Ed.", d.bed ? "Yes" : "No"));
      if (d.salary) {
        boxes.appendChild(box("Current CTC", d.salary.current_ctc_lpa ? d.salary.current_ctc_lpa + " LPA" : (d.is_fresher ? "Fresher" : "-")));
        boxes.appendChild(box("Expected CTC", d.salary.expected_ctc_lpa ? d.salary.expected_ctc_lpa + " LPA" : "-"));
      }
      document.getElementById("cv-page").setAttribute("aria-busy", "false");
    }

    document.getElementById("cv-print").addEventListener("click", function () { window.print(); });
    flipBar(reference, "/cv");
    // Opening the Standard CV counts as opening the application (decision 6:
    // New -> Under review for HR Admin and Manager; the server decides).
    call("mark_opened", { reference: reference }, "POST").catch(function () {}).then(function () {
      return call("get_applicant", { reference: reference });
    }).then(render).catch(function () {
      document.getElementById("load-error").hidden = false;
    });
  }

  // ----- Document viewer (/hiring/applications/<reference>/documents) -----

  function viewerScreen() {
    var reference = document.body.getAttribute("data-reference");
    var base = "/api/method/recruitment_dashboard.hiring.api.";
    var data = null;
    var polls = 0;

    function fileUrl(key, download) {
      var q = { reference: reference };
      var method = "open_document";
      if (key.indexOf("record-") === 0) { method = "open_record"; q.version = key.slice(7); }
      else q.slot = key;
      if (download) q.download = "1";
      return base + method + "?" + new URLSearchParams(q).toString();
    }

    var shownKey = null;

    function items() {
      var out = [];
      (data.documents || []).forEach(function (doc) { out.push({ key: doc.slot, label: doc.label, doc: doc, open: doc.can_open }); });
      data.records.forEach(function (r) { out.push({ key: "record-" + r.version, label: "Application record v" + r.version + " (PDF)", record: r, open: true }); });
      return out;
    }

    function info(rows) {
      var dl = document.getElementById("v-info");
      dl.textContent = "";
      rows.forEach(function (row) {
        dl.appendChild(cell("dt", row[0]));
        var dd = cell("dd", row[1] instanceof Node ? "" : text(row[1]), row[2] || "");
        if (row[1] instanceof Node) dd.appendChild(row[1]);
        dl.appendChild(dd);
      });
    }

    function show(key) {
      var all = items();
      var item = all.filter(function (i) { return i.key === key && i.open; })[0];
      document.querySelectorAll("#v-files a").forEach(function (a) {
        if (a.getAttribute("data-key") === key && item) a.setAttribute("aria-current", "true");
        else a.removeAttribute("aria-current");
      });
      var stage = document.getElementById("v-stage");
      var download = document.getElementById("v-download");
      // Re-checking the list while a scan runs must not reload the open file:
      // every load is a "Document opened" entry in the audit log (review 2026-12-04).
      var same = item && key === shownKey && stage.firstChild;
      shownKey = item ? key : null;
      if (!same) stage.textContent = "";
      if (!item) {
        var msg = all.length ? "Choose a document on the left." : "No documents yet.";
        if (data.documents === null) msg = all.length ? "Choose the application record on the left. Uploaded documents are not shown to auditors." : "No application record yet.";
        stage.appendChild(cell("p", msg, "viewer-empty"));
        download.hidden = true;
        document.getElementById("v-title").textContent = "Documents";
        info([]);
        return;
      }
      window.history.replaceState(null, "", window.location.pathname + "?open=" + encodeURIComponent(key));
      document.getElementById("v-title").textContent = item.label;
      download.href = fileUrl(key, true);
      download.hidden = false;
      var type = item.record ? "PDF" : item.doc.type;
      if (same) {
        // Already showing this file: only the details below may have changed.
      } else if (type === "PDF") {
        var frame = document.createElement("iframe");
        frame.className = "viewer-frame";
        frame.title = item.label;
        frame.src = fileUrl(key, false);
        stage.appendChild(frame);
      } else {
        var img = document.createElement("img");
        img.className = "viewer-image";
        img.alt = item.label;
        img.src = fileUrl(key, false);
        stage.appendChild(img);
      }
      if (item.record) {
        var r = item.record;
        info([["Type", "PDF, A4"], ["Size", fileSize(r.size)], ["Version", "v" + r.version + " · template " + r.template_version],
              ["Created", when(r.created_at, true)], ["Fingerprint (SHA-256)", r.sha256, "mono fp"],
              ["Personal details", "Masked in this record"]]);
      } else {
        var d = item.doc;
        var rows = [["Type", d.type], ["Size", fileSize(d.size)], ["Virus scan", scanBadge(d.status)]];
        if (d.type !== "PDF") rows.push(["Photo details (location, camera)", d.metadata_removed ? "Removed" : "Not removed"]);
        if (d.same_as) rows.push(["Same file as", d.same_as]);
        info(rows);
      }
    }

    function render(d) {
      data = d;
      document.getElementById("v-name").textContent = text(d.applicant_name);
      var nav = document.getElementById("v-files");
      nav.textContent = "";
      if (d.documents !== null) {
        nav.appendChild(cell("div", "Documents", "group"));
        if (!d.documents.length) nav.appendChild(cell("p", "No documents.", "small muted"));
        d.documents.forEach(function (doc) {
          var a = cell("a", doc.label);
          a.setAttribute("data-key", doc.slot);
          a.href = "?open=" + encodeURIComponent(doc.slot);
          if (doc.same_as) a.appendChild(cell("span", " (same as " + doc.same_as + ")", "small muted"));
          if (!doc.can_open) {
            a.setAttribute("aria-disabled", "true");
            a.className = "muted";
            a.removeAttribute("href");
            a.appendChild(document.createTextNode(" "));
            a.appendChild(scanBadge(doc.status));
          }
          nav.appendChild(a);
        });
      }
      nav.appendChild(cell("div", "Records", "group"));
      if (!d.records.length) nav.appendChild(cell("p", "Created after the virus scan.", "small muted"));
      d.records.forEach(function (r) {
        var a = cell("a", "Application record v" + r.version + " (PDF)");
        a.setAttribute("data-key", "record-" + r.version);
        a.href = "?open=record-" + r.version;
        nav.appendChild(a);
      });
      nav.querySelectorAll("a[href]").forEach(function (a) {
        a.addEventListener("click", function (e) { e.preventDefault(); show(a.getAttribute("data-key")); });
      });
      document.getElementById("v-regen").hidden = !d.can_regenerate;
      var wanted = new URLSearchParams(window.location.search).get("open");
      var first = items().filter(function (i) { return i.open; })[0];
      show(wanted || (first && first.key) || "");
      var pending = (d.documents || []).some(function (doc) { return doc.status === "Pending"; });
      if (pending && polls < 24) { polls += 1; window.setTimeout(load, 5000); }
    }

    function load() {
      return call("get_documents", { reference: reference }).then(render).catch(function () {
        document.getElementById("load-error").hidden = false;
      });
    }

    var btn = document.getElementById("v-regen-btn");
    btn.addEventListener("click", function () {
      regenerate(btn, document.getElementById("v-regen-error"), function (r) {
        window.history.replaceState(null, "", window.location.pathname + "?open=record-" + r.version);
        return load();
      });
    });
    load();
  }

  // ----- Interviews (checkpoint 5) -----

  function stars(avg) {
    if (avg === null || avg === undefined) return "";
    var full = Math.floor(avg), half = avg - full >= 0.5;
    return "★".repeat(full) + (half ? "½" : "");
  }

  function fillReasons(reasons, preferred) {
    document.querySelectorAll("select[data-reasons]").forEach(function (select) {
      if (select.options.length) return;
      var first = document.createElement("option");
      first.value = "";
      first.textContent = "Choose a reason";
      select.appendChild(first);
      reasons.forEach(function (r) {
        var o = document.createElement("option");
        o.value = r;
        o.textContent = r === "Other" ? "Other (explain below)" : r;
        select.appendChild(o);
      });
      if (preferred) select.value = preferred;
    });
  }

  function dayTitle(iso, today) {
    var label = formatDate(iso, { weekday: "short", day: "numeric", month: "short" });
    return iso === today ? "Today · " + label : label;
  }

  function interviewsScreen() {
    var data = null;
    var tab = "upcoming";
    var options = null;
    var editing = null;
    var target = null;
    var params = new URLSearchParams(window.location.search);
    var manage = document.body.getAttribute("data-can-manage") === "1";

    function flash(message) {
      var box = document.getElementById("iv-message");
      box.querySelector("span").textContent = message;
      box.hidden = !message;
    }

    function personLink(row) {
      var a = document.createElement("a");
      a.href = (data.mode === "hr" ? "/hiring/applications/" : "/hiring/interviews/") + encodeURIComponent(row.reference);
      a.appendChild(cell("strong", row.applicant_name || row.reference));
      return a;
    }

    function actionButton(label, cls, fn) {
      var b = cell("button", label, "btn btn-sm " + (cls || ""));
      b.type = "button";
      b.addEventListener("click", fn);
      return b;
    }

    function decideButtons(row) {
      var span = cell("span", "", "actions");
      span.appendChild(actionButton("Select", "btn-primary", function () {
        if (!window.confirm("Select " + row.applicant_name + "? This records the decision and moves them to Selected.")) return;
        decide(row, "select");
      }));
      span.appendChild(actionButton("Next round", "", function () { decide(row, "next"); }));
      span.appendChild(actionButton("Reject", "btn-danger", function () {
        target = row;
        document.getElementById("dr-title").textContent = "Reject " + row.applicant_name + "?";
        document.getElementById("dr-error").textContent = "";
        document.getElementById("dr-details").value = "";
        document.getElementById("dr-reason").value = "Did not clear the interview";
        document.getElementById("dr-email").checked = true;
        window.location.hash = "decide-reject";
      }));
      return span;
    }

    function rowItem(row) {
      var li = cell("li", "", "iv");
      li.id = "iv-" + row.interview;
      var time = cell("span", row.start, "time");
      time.appendChild(cell("small", "to " + row.end));
      li.appendChild(time);
      var mid = document.createElement("span");
      mid.appendChild(personLink(row));
      mid.appendChild(cell("span", " · " + text(row.job_title), "muted small"));
      mid.appendChild(document.createElement("br"));
      var line = cell("span", row.round + " · ", "small");
      line.appendChild(cell("span", row.mode, "tag"));
      if (row.place) line.appendChild(document.createTextNode(" · " + row.place));
      if (row.interviewers.length) line.appendChild(document.createTextNode(" · " + row.interviewers.join(", ")));
      mid.appendChild(line);
      if (data.mode === "hr" && (row.tab === "feedback" || row.tab === "decision" || row.tab === "past")) {
        var fb = cell("span", "", "small");
        fb.appendChild(document.createElement("br"));
        if (row.tab === "past") fb.appendChild(cell("span", row.status, "tag"));
        else fb.appendChild(document.createTextNode("Feedback: " + row.feedback_count + " of " + row.interviewers.length + " sent"));
        mid.appendChild(fb);
      }
      if (data.mode === "interviewer") {
        var st = cell("span", "", "small");
        st.appendChild(document.createElement("br"));
        st.appendChild(document.createTextNode(row.feedback_given ? "Feedback sent" : row.can_give_feedback ? "Feedback waiting" : row.decided ? "Decided" : ""));
        mid.appendChild(st);
      }
      li.appendChild(mid);
      if (data.mode === "hr" && row.tab === "upcoming" && manage) {
        var acts = cell("span", "", "actions");
        acts.appendChild(actionButton("Change", "", function () { openSchedule(row); }));
        acts.appendChild(actionButton("Cancel", "", function () {
          target = row;
          document.getElementById("can-text").textContent = row.applicant_name + " · " + row.round + " · " +
            dayTitle(row.date, data.today) + ", " + row.start + ".";
          document.getElementById("can-error").textContent = "";
          window.location.hash = "cancel-iv";
        }));
        li.appendChild(acts);
      } else if (data.mode === "hr" && row.tab === "feedback" && manage) {
        li.appendChild(decideButtons(row));
      }
      if (data.mode === "hr" && row.can_give_feedback) {
        // HR Admin and HR Manager on the panel (review 2026-12-07: they had no way in).
        var give = cell("a", "Give feedback", "btn btn-sm");
        give.href = "/hiring/interviews/" + encodeURIComponent(row.reference);
        li.appendChild(cell("span", "", "actions")).appendChild(give);
      } else if (data.mode === "interviewer" && row.can_give_feedback) {
        var a = cell("a", "Give feedback", "btn btn-sm btn-primary");
        a.href = "/hiring/interviews/" + encodeURIComponent(row.reference);
        li.appendChild(a);
      }
      return li;
    }

    function renderDays(rows) {
      var box = document.getElementById("iv-days");
      box.textContent = "";
      var groups = [];
      rows.forEach(function (r) {
        var g = groups[groups.length - 1];
        if (!g || g.date !== r.date) { g = { date: r.date, rows: [] }; groups.push(g); }
        g.rows.push(r);
      });
      groups.forEach(function (g) {
        var day = cell("div", "", "day");
        day.appendChild(cell("h2", dayTitle(g.date, data.today), "day-head"));
        var card = cell("div", "", "card");
        card.style.padding = "4px 18px";
        var ul = cell("ul", "", "list");
        g.rows.forEach(function (r) { ul.appendChild(rowItem(r)); });
        card.appendChild(ul);
        day.appendChild(card);
        box.appendChild(day);
      });
      box.setAttribute("aria-busy", "false");
    }

    function renderDecisions(rows) {
      var boxEl = document.getElementById("decision-box");
      var ul = document.getElementById("decision-list");
      ul.textContent = "";
      boxEl.hidden = !rows.length || !manage;
      rows.forEach(function (r) {
        var li = document.createElement("li");
        li.id = "iv-" + r.interview;
        var grow = cell("span", "", "grow");
        grow.appendChild(personLink(r));
        grow.appendChild(cell("span", " · " + text(r.job_title) + " · " + r.round + " · " + formatDate(r.date, { day: "numeric", month: "short" }), "muted small"));
        grow.appendChild(document.createElement("br"));
        var sm = cell("span", "", "small");
        var st = cell("span", stars(r.average_rating), "stars");
        st.setAttribute("aria-label", "Average " + r.average_rating + " out of 5");
        sm.appendChild(st);
        sm.appendChild(document.createTextNode(" " + r.recommend_count + " of " + r.feedback_count + " interviewers recommend"));
        grow.appendChild(sm);
        (r.feedback || []).forEach(function (f) {
          var p = cell("span", "", "small muted");
          p.style.display = "block";
          p.textContent = f.by + " (" + f.rating + "/5): " + (f.comments || "-");
          grow.appendChild(p);
        });
        li.appendChild(grow);
        li.appendChild(decideButtons(r));
        ul.appendChild(li);
      });
    }

    function render() {
      var tabs = document.getElementById("iv-tabs");
      tabs.textContent = "";
      var list;
      var names = data.mode === "hr"
        ? [["upcoming", "Upcoming"], ["feedback", "Waiting for feedback"], ["decision", "Waiting for decision"], ["past", "Past"]]
        : [["upcoming", "Upcoming"], ["past", "Past"]];
      names.forEach(function (t) {
        var n = data.mode === "hr" ? data.counts[t[0]] : data[t[0]].length;
        var a = cell("a", t[1]);
        a.href = "#";
        if (tab === t[0]) a.setAttribute("aria-current", "page");
        a.appendChild(cell("span", String(n), "n"));
        a.addEventListener("click", function (e) { e.preventDefault(); tab = t[0]; render(); });
        tabs.appendChild(a);
      });
      if (data.mode === "hr") {
        document.getElementById("iv-summary").textContent = data.this_week + " this week · " + data.counts.feedback +
          " waiting for feedback · " + data.counts.decision + " waiting for your decision";
        renderDecisions(tab === "upcoming" || tab === "decision" ? data.tabs.decision : []);
        list = tab === "decision" ? [] : data.tabs[tab];
        document.getElementById("iv-none").hidden = list.length > 0 || (tab === "decision" && data.tabs.decision.length > 0);
      } else {
        document.getElementById("iv-summary").textContent = data.upcoming.length + " upcoming · you see each candidate until 30 days after your last interview with them";
        list = data[tab];
        document.getElementById("iv-none").hidden = list.length > 0;
      }
      renderDays(list);
      var hash = window.location.hash.slice(1);
      if (hash.indexOf("iv-") === 0) {
        var el = document.getElementById(hash);
        if (el) { el.scrollIntoView(); el.style.background = "var(--surface-2)"; }
      }
    }

    function load() {
      return call("list_interviews").then(function (d) {
        data = d;
        if (d.reasons) fillReasons(d.reasons, "Did not clear the interview");
        var hash = window.location.hash.slice(1);
        if (hash.indexOf("iv-") === 0 && d.tabs) {
          Object.keys(d.tabs).forEach(function (k) {
            if (d.tabs[k].some(function (r) { return "iv-" + r.interview === hash; })) tab = k;
          });
        }
        render();
      }).catch(function () { document.getElementById("load-error").hidden = false; });
    }

    function decide(row, decision, reason, details, errorBox, sendEmail) {
      return call("decide_interview", { interview: row.interview, decision: decision, reason: reason || "", details: details || "",
                                        send_email: sendEmail ? "1" : "0" }, "POST").then(function () {
        if (decision === "next") {
          flash("Next round for " + row.applicant_name + ": choose the round and time.");
          return load().then(function () { openSchedule(null, row.reference, row.round); });
        }
        window.location.hash = "";
        flash(decision === "select" ? row.applicant_name + " is now Selected." : row.applicant_name + " has been rejected.");
        return load();
      }).catch(function (err) {
        var message = err.userMessage || "The decision could not be saved. Please refresh and try again.";
        if (errorBox) errorBox.textContent = message; else flash(message);
      });
    }

    // --- schedule / change form ---
    function el(id) { return document.getElementById(id); }

    function fillRounds(rounds, selected) {
      var select = el("sch-round");
      select.textContent = "";
      rounds.forEach(function (r) {
        var o = document.createElement("option");
        o.value = r;
        o.textContent = r;
        select.appendChild(o);
      });
      if (selected) select.value = selected;
    }

    function candidateFor(reference) {
      return (options.candidates || []).filter(function (c) { return c.reference === reference; })[0];
    }

    // A start time HR can actually book today: the next half hour at least 15
    // minutes away (review 2026-12-08: the fixed 11:00 was often already past).
    function pad2(n) { return (n < 10 ? "0" : "") + n; }
    function suggestTimes() {
      if (el("sch-date").value !== options.today) return;
      var now = new Date();
      var mins = now.getHours() * 60 + now.getMinutes() + 15;
      mins = Math.ceil(mins / 30) * 30;
      var startNow = el("sch-start").value.split(":");
      if (Number(startNow[0]) * 60 + Number(startNow[1]) > now.getHours() * 60 + now.getMinutes()) return;
      if (mins + 45 > 23 * 60 + 59) return;  // too late today: HR picks another day
      el("sch-start").value = pad2(Math.floor(mins / 60)) + ":" + pad2(mins % 60);
      var end = mins + 45;
      el("sch-end").value = pad2(Math.floor(end / 60)) + ":" + pad2(end % 60);
    }

    function openSchedule(row, reference, afterRound) {
      editing = row;
      var ready = options ? Promise.resolve() : call("schedule_options").then(function (o) {
        options = o;
        var cand = el("sch-cand");
        o.candidates.forEach(function (c) {
          var opt = document.createElement("option");
          opt.value = c.reference;
          opt.textContent = c.applicant_name + " - " + c.job_title + " - " + c.reference;
          cand.appendChild(opt);
        });
        cand.addEventListener("change", function () {
          var c = candidateFor(cand.value);
          fillRounds(c ? c.rounds : []);
        });
        o.modes.forEach(function (m) {
          var opt = document.createElement("option");
          opt.value = m;
          opt.textContent = m;
          el("sch-mode").appendChild(opt);
        });
        var panel = el("sch-panel");
        o.panel.forEach(function (p) {
          var label = cell("label", "", "check");
          var box = document.createElement("input");
          box.type = "checkbox";
          box.value = p.user;
          label.appendChild(box);
          label.appendChild(document.createTextNode(" " + p.name + " (" + p.role + ")"));
          panel.appendChild(label);
        });
        el("sch-date").min = o.today;
        el("sch-date").addEventListener("change", suggestTimes);
      });
      return ready.then(function () {
        el("sch-error").textContent = "";
        el("sch-title").textContent = row ? "Change interview" : "Schedule interview";
        el("sch-save").textContent = row ? "Save and send update" : "Schedule and send";
        el("sch-cand-field").hidden = !!row;
        el("sch-cand-fixed").hidden = !row;
        el("sch-round").disabled = !!row;
        if (row) {
          el("sch-cand-fixed").querySelector("strong").textContent = row.applicant_name + " - " + row.job_title + " - " + row.reference;
          fillRounds([row.round], row.round);
          el("sch-mode").value = row.mode;
          el("sch-date").value = row.date;
          el("sch-start").value = row.start;
          el("sch-end").value = row.end;
          el("sch-place").value = row.place || "";
          el("sch-remind-day").checked = row.reminders.indexOf("1 day before") >= 0;
          el("sch-remind-hour").checked = row.reminders.indexOf("1 hour before") >= 0;
          el("sch-panel").querySelectorAll("input").forEach(function (b) { b.checked = (row.panel || []).indexOf(b.value) >= 0; });
        } else {
          el("sch-cand").value = reference && candidateFor(reference) ? reference : "";
          var c = candidateFor(el("sch-cand").value);
          var rounds = c ? c.rounds : [];
          var next = afterRound ? rounds[rounds.indexOf(afterRound) + 1] : null;
          fillRounds(rounds, next || null);
          if (!el("sch-date").value) el("sch-date").value = options.today;
          suggestTimes();
          el("sch-panel").querySelectorAll("input").forEach(function (b) { b.checked = false; });
        }
        window.location.hash = "schedule";
      });
    }

    if (manage) {
      el("schedule-open").addEventListener("click", function (e) { e.preventDefault(); openSchedule(null); });
      el("sch-save").addEventListener("click", function () {
        var panel = [];
        el("sch-panel").querySelectorAll("input:checked").forEach(function (b) { panel.push(b.value); });
        var form = {
          round: el("sch-round").value, mode: el("sch-mode").value, date: el("sch-date").value,
          start: el("sch-start").value, end: el("sch-end").value, place: el("sch-place").value.trim(),
          interviewers: JSON.stringify(panel),
          remind_day: el("sch-remind-day").checked ? "1" : "0", remind_hour: el("sch-remind-hour").checked ? "1" : "0",
          send_invite: el("sch-invite").checked ? "1" : "0"
        };
        var errorBox = el("sch-error");
        errorBox.textContent = "";
        if (!editing && !el("sch-cand").value) { errorBox.textContent = "Choose a candidate."; return; }
        if (!panel.length) { errorBox.textContent = "Choose at least one interviewer."; return; }
        var method = editing ? "change_interview" : "schedule_interview";
        if (editing) form.interview = editing.interview; else form.reference = el("sch-cand").value;
        var button = el("sch-save");
        button.disabled = true;
        call(method, form, "POST").then(function () {
          window.location.hash = "";
          window.history.replaceState(null, "", window.location.pathname);
          flash(editing ? "Interview changed." + (form.send_invite === "1" ? " Everyone invited gets the update." : "")
                        : "Interview scheduled." + (form.send_invite === "1" ? " Invitations are on their way." : ""));
          tab = "upcoming";
          options = options && editing ? options : null;
          if (!editing) { el("sch-cand").length = 1; el("sch-mode").textContent = ""; el("sch-panel").textContent = ""; }
          return load();
        }).catch(function (err) {
          errorBox.textContent = err.userMessage || "The interview could not be saved. Please check the details and try again.";
        }).then(function () { button.disabled = false; });
      });
      el("can-confirm").addEventListener("click", function () {
        var button = el("can-confirm");
        button.disabled = true;
        call("cancel_interview", { interview: target.interview }, "POST").then(function () {
          window.location.hash = "";
          flash("Interview cancelled. Everyone invited has been told.");
          return load();
        }).catch(function (err) {
          el("can-error").textContent = err.userMessage || "The interview could not be cancelled. Please refresh and try again.";
        }).then(function () { button.disabled = false; });
      });
      el("dr-confirm").addEventListener("click", function () {
        var reason = el("dr-reason").value;
        var details = el("dr-details").value.trim();
        if (!reason) { el("dr-error").textContent = "Choose a reason."; return; }
        if (reason === "Other" && !details) { el("dr-error").textContent = "Please explain the reason."; return; }
        var button = el("dr-confirm");
        button.disabled = true;
        decide(target, "reject", reason, details, el("dr-error"), el("dr-email").checked).then(function () { button.disabled = false; });
      });
    }

    load().then(function () {
      if (manage && (params.get("schedule") || window.location.hash === "#schedule")) {
        openSchedule(null, params.get("schedule"));
      }
    });
  }

  // ----- Candidate page for interview panels (/hiring/interviews/<reference>) -----

  function interviewCandidate() {
    var reference = document.body.getAttribute("data-reference");

    function docLink(doc) {
      var item = cell(doc.can_open ? "a" : "span", "", "doc");
      if (doc.can_open) {
        item.href = "/api/method/recruitment_dashboard.hiring.api.open_document?" +
          new URLSearchParams({ reference: reference, slot: doc.slot }).toString();
        item.target = "_blank";
        item.rel = "noopener";
      } else item.setAttribute("aria-disabled", "true");
      item.appendChild(cell("span", doc.type, "ico " + (doc.type === "PDF" ? "pdf" : "img")));
      var wrap = document.createElement("span");
      wrap.appendChild(cell("span", doc.label, "t"));
      var line = cell("span", fileSize(doc.size) + " · ", "s");
      line.appendChild(scanBadge(doc.status));
      wrap.appendChild(line);
      item.appendChild(wrap);
      return item;
    }

    // What the panel has sent so far (every panel member sees it; agreed 2026-12-04).
    function panelFeedback(iv) {
      var given = iv.feedback || [];
      if (!given.length) return null;
      var box = cell("div", "", "panel-feedback");
      box.style.marginTop = "12px";
      var head = cell("p", "", "small");
      head.style.margin = "0";
      head.appendChild(cell("strong", "Panel feedback: "));
      head.appendChild(cell("span", stars(iv.average_rating), "stars"));
      head.appendChild(document.createTextNode(" " + iv.recommend_count + " of " + iv.feedback_count + " recommend"));
      box.appendChild(head);
      given.forEach(function (f) {
        var p = cell("p", "", "small");
        p.style.margin = "4px 0 0";
        p.style.whiteSpace = "pre-line";
        p.appendChild(cell("strong", f.by + " (" + (f.result === "Cleared" ? "recommends" : "does not recommend") + ", " + f.rating + "/5): "));
        p.appendChild(document.createTextNode(f.comments || "-"));
        box.appendChild(p);
      });
      return box;
    }

    function feedbackCard(iv, d) {
      var node = feedbackForm(iv, d);
      var box = panelFeedback(iv);
      if (box) node.appendChild(box);
      return node;
    }

    function feedbackForm(iv, d) {
      var node = document.getElementById("fb-tpl").content.firstElementChild.cloneNode(true);
      var q = function (k) { return node.querySelector('[data-f="' + k + '"]'); };
      var id = "fb-" + iv.interview;
      q("title").id = id;
      node.setAttribute("aria-labelledby", id);
      q("title").textContent = "Your feedback · " + iv.round;
      var day = formatDate(iv.date, { weekday: "short", day: "numeric", month: "short" });
      var form = q("form");
      if (iv.feedback_given) { q("state").textContent = "Thank you. Your feedback for " + day + " has been sent."; form.remove(); return node; }
      if (iv.status === "Cancelled") { q("state").textContent = "This interview was cancelled."; form.remove(); return node; }
      if (iv.decided) { q("state").textContent = "HR has already decided this round."; form.remove(); return node; }
      if (!iv.can_give_feedback) {
        q("state").textContent = d.is_hr && iv.interviewers.length === 0 ? "" : "You can send feedback once the interview has started (" + day + ", " + iv.start + ").";
        form.remove();
        return node;
      }
      q("state").textContent = "Interview on " + day + ", " + iv.start + ".";
      var skills = q("skills");
      iv.skills.forEach(function (skill, i) {
        var row = cell("div", "", "field");
        row.style.gridTemplateColumns = "1fr 90px";
        row.style.alignItems = "center";
        row.style.marginBottom = "6px";
        var sid = iv.interview + "-s" + i;
        var label = cell("label", skill);
        label.htmlFor = sid;
        label.style.fontWeight = "600";
        var select = document.createElement("select");
        select.id = sid;
        select.setAttribute("data-skill", skill);
        ["", "1", "2", "3", "4", "5"].forEach(function (v) {
          var o = document.createElement("option");
          o.value = v;
          o.textContent = v || "-";
          select.appendChild(o);
        });
        row.appendChild(label);
        row.appendChild(select);
        skills.appendChild(row);
      });
      node.querySelectorAll('[data-f="res"]').forEach(function (r) { r.name = "res-" + iv.interview; });
      q("comments").id = "c-" + iv.interview;
      q("fb-label").htmlFor = "c-" + iv.interview;
      form.addEventListener("submit", function () {
        var ratings = {}, missing = false;
        skills.querySelectorAll("select").forEach(function (s) {
          if (!s.value) missing = true;
          ratings[s.getAttribute("data-skill")] = s.value;
        });
        var res = form.querySelector('[data-f="res"]:checked');
        var errorBox = q("error");
        errorBox.textContent = "";
        if (missing) { errorBox.textContent = "Rate every skill from 1 to 5."; return; }
        if (!res) { errorBox.textContent = "Choose Recommend or Do not recommend."; return; }
        q("send").disabled = true;
        call("give_feedback", { interview: iv.interview, ratings: JSON.stringify(ratings), result: res.value, comments: q("comments").value.trim() }, "POST")
          .then(load).catch(function (err) {
            errorBox.textContent = err.userMessage || "Your feedback could not be sent. Please try again.";
            q("send").disabled = false;
          });
      });
      return node;
    }

    function render(d) {
      var initials = (d.applicant_name || "").split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join("").toUpperCase();
      setA("initials", initials);
      setA("applicant_name", d.applicant_name);
      setA("job_title", d.job_title);
      setA("reference", d.reference);
      setA("experience_text", d.is_fresher ? "Fresher" : months(d.experience_months) + " experience");
      var next = d.interviews.filter(function (iv) { return !iv.decided && iv.status !== "Cancelled"; }).slice(-1)[0] || d.interviews[0];
      setA("next_text", next ? next.round + " · " + formatDate(next.date, { weekday: "short", day: "numeric", month: "short" }) + ", " + next.start + " · " + next.mode : "");
      var note = document.getElementById("access-note");
      if (d.access_until && !d.is_hr) {
        note.querySelector("span").textContent = "Your access to this candidate ends on " +
          formatDate(d.access_until, { day: "numeric", month: "long", year: "numeric" }) + " (30 days after your last interview with them).";
        note.hidden = false;
      }
      setA("ctet_text", "CTET: " + (d.ctet ? "Yes" : "No"));
      setA("bed_text", "B.Ed.: " + (d.bed ? "Yes" : "No"));
      var qb = document.getElementById("qual-rows");
      qb.textContent = "";
      d.qualifications.forEach(function (q) {
        var tr = document.createElement("tr");
        [q.level, q.qualification, q.board, q.year, q.result].forEach(function (v, i) { tr.appendChild(cell("td", text(v), i === 3 ? "num" : "")); });
        qb.appendChild(tr);
      });
      setA("experience_total", d.is_fresher ? "Fresher" : "Total " + monthsLong(d.experience_months));
      var eb = document.getElementById("exp-rows");
      eb.textContent = "";
      d.experience.forEach(function (e) {
        var tr = document.createElement("tr");
        tr.appendChild(cell("td", text(e.designation)));
        tr.appendChild(cell("td", text(e.organization)));
        tr.appendChild(cell("td", monthText(e.from_month)));
        tr.appendChild(cell("td", e.current ? "Current job" : monthText(e.to_month)));
        eb.appendChild(tr);
      });
      document.getElementById("exp-table").hidden = !d.experience.length;
      document.getElementById("exp-none").hidden = d.experience.length > 0;
      var dl = document.getElementById("doc-list");
      dl.textContent = "";
      d.documents.forEach(function (doc) { dl.appendChild(docLink(doc)); });
      document.getElementById("docs-none").hidden = d.documents.length > 0;
      var col = document.getElementById("feedback-col");
      col.textContent = "";
      d.interviews.forEach(function (iv) { col.appendChild(feedbackCard(iv, d)); });
      if (!d.interviews.length) col.appendChild(cell("p", "You are not on an interview panel for this candidate.", "muted small"));
      document.getElementById("ivc").setAttribute("aria-busy", "false");
    }

    function load() {
      return call("get_interview_candidate", { reference: reference }).then(render).catch(function () {
        document.getElementById("load-error").hidden = false;
      });
    }
    load();
  }

  // --- Audit log (checkpoint 7) ---------------------------------------------

  function auditScreen() {
    var KEYS = ["who", "kind", "reference", "date_from", "date_to"];
    var state = { page: "1" };
    var timer = null;
    var params = new URLSearchParams(window.location.search);
    KEYS.forEach(function (k) { state[k] = params.get(k) || ""; document.getElementById(k).value = state[k]; });
    var filled = false;

    function fillOptions(data) {
      if (filled) return;
      filled = true;
      var who = document.getElementById("who");
      data.people.forEach(function (p) {
        var o = cell("option", p.name);
        o.value = p.user;
        who.appendChild(o);
      });
      var kind = document.getElementById("kind");
      data.kinds.forEach(function (k) {
        var o = cell("option", k.label);
        o.value = k.key;
        kind.appendChild(o);
      });
      who.value = state.who;
      kind.value = state.kind;
    }

    function actionText(r) {
      if (r.action === "Stage changed" && r.to_stage) return "Stage: " + (r.from_stage || "New") + " → " + r.to_stage;
      return r.action;
    }

    function render(data) {
      var body = document.getElementById("audit-rows");
      body.textContent = "";
      data.rows.forEach(function (r) {
        var tr = document.createElement("tr");
        tr.appendChild(cell("td", when(r.at, true), "nowrap"));
        tr.appendChild(cell("td", text(r.who)));
        tr.appendChild(cell("td", actionText(r)));
        var ref = cell("td", "", "mono");
        if (r.reference) {
          var a = cell("a", r.reference);
          a.href = "/hiring/applications/" + encodeURIComponent(r.reference);
          ref.appendChild(a);
        } else {
          ref.textContent = "-";
        }
        tr.appendChild(ref);
        tr.appendChild(cell("td", text(r.detail), "small"));
        tr.appendChild(cell("td", text(r.ip), "mono small"));
        body.appendChild(tr);
      });
      body.setAttribute("aria-busy", "false");
      document.getElementById("audit-none").hidden = data.rows.length > 0;
      document.getElementById("audit-total").textContent = data.total + (data.total === 1 ? " entry" : " entries");
      var from = data.total ? (data.page - 1) * data.page_size + 1 : 0;
      var to = Math.min(data.total, data.page * data.page_size);
      document.getElementById("audit-showing").textContent = "Showing " + from + "-" + to + " of " + data.total;
      document.getElementById("audit-prev").disabled = data.page <= 1;
      document.getElementById("audit-next").disabled = data.page >= data.page_count;
    }

    function load() {
      var q = { page: state.page };
      var url = new URLSearchParams();
      KEYS.forEach(function (k) { if (state[k]) { q[k] = state[k]; url.set(k, state[k]); } });
      window.history.replaceState(null, "", window.location.pathname + (url.toString() ? "?" + url : ""));
      document.getElementById("audit-error").textContent = "";
      call("list_audit", q).then(function (data) {
        document.getElementById("load-error").hidden = true;
        state.page = String(data.page);
        fillOptions(data);
        render(data);
      }).catch(function (err) {
        if (err.status === 417) {
          document.getElementById("audit-error").textContent = "Please check the filters (reference like SQF-261203-AB12CD; From before To).";
        } else {
          document.getElementById("load-error").hidden = false;
        }
      });
    }

    KEYS.forEach(function (k) {
      var input = document.getElementById(k);
      var handler = function () { state[k] = input.value.trim(); state.page = "1"; load(); };
      if (k === "reference") {
        input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(handler, 400); });
      } else {
        input.addEventListener("change", handler);
      }
    });
    document.getElementById("audit-prev").addEventListener("click", function () {
      state.page = String(Math.max(1, Number(state.page) - 1)); load();
    });
    document.getElementById("audit-next").addEventListener("click", function () {
      state.page = String(Number(state.page) + 1); load();
    });
    load();
  }

  // --- Settings: HR team (checkpoint 7) ---------------------------------------

  function settingsScreen() {
    call("get_team").then(function (data) {
      document.getElementById("session-h").textContent = String(Number(data.session_hours) || 8);
      document.getElementById("code-min").textContent = String(data.code_minutes);
      var body = document.getElementById("team-rows");
      body.textContent = "";
      data.team.forEach(function (p) {
        var tr = document.createElement("tr");
        tr.appendChild(cell("td", p.name));
        tr.appendChild(cell("td", p.email, "small"));
        tr.appendChild(cell("td", p.role));
        tr.appendChild(cell("td", p.email_code ? "Required" : "Not required", p.email_code ? "yes" : "no"));
        tr.appendChild(cell("td", p.last_sign_in ? when(p.last_sign_in, true) : "Never", "nowrap"));
        var status = !p.active ? "Switched off" : p.locked ? "Locked (wrong tries)" : "Active";
        tr.appendChild(cell("td", status, p.active && !p.locked ? "yes" : "no"));
        body.appendChild(tr);
      });
      body.setAttribute("aria-busy", "false");
    }).catch(function () {
      document.getElementById("load-error").hidden = false;
    });
    cleanOut();
  }

  // --- Settings: clearing out old applications (checkpoint 8) ------------------

  function cleanOut() {
    var $ = function (id) { return document.getElementById(id); };
    function dateOnly(iso) { return iso ? when(iso, true).split(",")[0] : "-"; }
    function refLink(ref) {
      var a = cell("a", ref, "mono");
      a.href = "/hiring/applications/" + encodeURIComponent(ref);
      return a;
    }
    function table(rowsId, tableId, noneId, items, cells) {
      var body = $(rowsId);
      body.textContent = "";
      items.forEach(function (item) {
        var tr = document.createElement("tr");
        cells(item).forEach(function (c) {
          var td = document.createElement("td");
          if (typeof c === "string") td.textContent = c; else td.appendChild(c);
          tr.appendChild(td);
        });
        body.appendChild(tr);
      });
      $(tableId).hidden = !items.length;
      $(noneId).hidden = items.length > 0;
    }
    function renderLog(log) {
      table("log-rows", "log-table", "log-none", log, function (r) {
        return [when(r.at, true), r.reference, r.why || "-", r.who];
      });
    }
    function load() {
      return call("get_clean_out").then(function (d) {
        $("m-rejected").textContent = d.months.rejected;
        $("m-talent").textContent = d.months.talent;
        $("m-undecided").textContent = d.months.undecided;
        $("due-count").textContent = d.due.length ? "(" + d.due.length + ")" : "";
        table("due-rows", "due-table", "due-none", d.due, function (r) {
          return [refLink(r.reference), text(r.job_title), dateOnly(r.rejected_at),
                  r.talent_pool ? d.months.talent + " months (talent pool)" : d.months.rejected + " months"];
        });
        table("und-rows", "und-table", "und-none", d.undecided, function (r) {
          return [refLink(r.reference), text(r.job_title), r.stage, dateOnly(r.since)];
        });
        var reason = $("del-reason");
        if (!reason.options.length) {
          reason.appendChild(new Option("Choose a reason", ""));
          d.reasons.forEach(function (o) { reason.appendChild(new Option(o.label, o.key)); });
        }
        renderLog(d.log);
      }).catch(function () { $("load-error").hidden = false; });
    }

    var found = null;
    function reset() {
      found = null;
      $("del-box").hidden = true;
      $("del-confirm").value = "";
    }
    $("del-ref").addEventListener("input", function () { reset(); $("del-error").textContent = ""; });
    $("del-form").addEventListener("submit", function () {
      var ref = $("del-ref").value.trim().toUpperCase();
      $("del-ref").value = ref;
      $("del-error").textContent = "";
      $("del-done").textContent = "";
      reset();
      if (!/^SQF-\d{6}-[A-Z0-9]{6}$/.test(ref)) { $("del-error").textContent = "Type a reference number like SQF-261203-AB12CD."; return; }
      if (!$("del-reason").value) { $("del-error").textContent = "Choose a reason."; return; }
      call("check_deletion", { reference: ref }).then(function (r) {
        found = r;
        $("del-what").textContent = r.reference + " · " + text(r.job_title) + " · " + r.stage + " · applied " + dateOnly(r.applied_at);
        $("del-problem").textContent = r.problem || "";
        $("del-problem").hidden = r.can_delete;
        $("del-go").hidden = !r.can_delete;
        $("del-box").hidden = false;
        if (r.can_delete) $("del-confirm").focus();
      }).catch(function (err) {
        $("del-error").textContent = err.status === 404 ? "No application has this reference number." :
          (err.userMessage || "The application could not be found. Please try again.");
      });
    });
    $("del-yes").addEventListener("click", function () {
      if (!found) return;
      var btn = this;
      $("del-error").textContent = "";
      if ($("del-confirm").value.trim().toUpperCase() !== found.reference) {
        $("del-error").textContent = "The reference numbers do not match.";
        return;
      }
      btn.disabled = true;
      call("delete_on_request", { reference: found.reference, confirm: found.reference, reason: $("del-reason").value }, "POST").then(function (r) {
        $("del-done").textContent = r.reference + " was deleted.";
        $("del-ref").value = "";
        $("del-reason").value = "";
        reset();
        return load();
      }).catch(function (err) {
        $("del-error").textContent = err.userMessage || "The application could not be deleted. Please try again.";
      }).then(function () { btn.disabled = false; });
    });
    load();
  }

  var screens = { home: home, applications: applications, applicant: applicant, cv: cvScreen, documents: viewerScreen,
                  interviews: interviewsScreen, interview_candidate: interviewCandidate,
                  audit: auditScreen, settings: settingsScreen };
  var screen = document.body.getAttribute("data-screen");
  if (screens[screen]) screens[screen]();
})();
