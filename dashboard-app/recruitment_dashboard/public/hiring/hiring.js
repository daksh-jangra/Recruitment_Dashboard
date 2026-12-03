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

  var FILTER_KEYS = ["q", "job", "ctet", "bed", "exp_min", "exp_max", "applied"];
  var FILTER_LABELS = {
    q: "Search", job: "Job role", ctet: "CTET", bed: "B.Ed.", exp_min: "Experience from", exp_max: "Experience up to", applied: "Applied"
  };
  var APPLIED_LABELS = { today: "Today", week: "This week", "30days": "Last 30 days" };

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

  function writeState(state) {
    var params = new URLSearchParams();
    if (state.stage !== "active") params.set("stage", STAGES.indexOf(state.stage) >= 0 ? slug(state.stage) : state.stage);
    FILTER_KEYS.forEach(function (k) { if (state[k]) params.set(k, state[k]); });
    if (state.sort !== "applied") params.set("sort", state.sort);
    if (state.order) params.set("order", state.order);
    if (state.page !== "1") params.set("page", state.page);
    var qs = params.toString();
    window.history.replaceState(null, "", window.location.pathname + (qs ? "?" + qs : ""));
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
          (k === "ctet" || k === "bed") ? (state[k] === "yes" ? "Yes" : "No") : state[k];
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
      document.querySelector('[data-list="total"]').textContent = String(data.tabs.all);
    }

    function load() {
      writeState(state);
      renderPills();
      renderSort();
      document.getElementById("rows").setAttribute("aria-busy", "true");
      call("list_applications", query()).then(function (data) {
        state.page = String(data.page);
        document.getElementById("load-error").hidden = true;
        renderJobs(data.jobs);
        renderPills();
        renderTabs(data.tabs);
        renderRows(data);
      }).catch(function () {
        document.getElementById("load-error").hidden = false;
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
        setA("talent_text", d.candidate.talent_pool_consent ? "Agreed to be kept on file for 12 months" : "Not agreed");
      }

      if (d.qualifications) {
        setA("ctet_text", "CTET: " + (d.ctet ? "Yes" : "No"));
        setA("bed_text", "B.Ed.: " + (d.bed ? "Yes" : "No"));
        var qb = document.getElementById("qual-rows");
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
      document.getElementById("applicant").setAttribute("aria-busy", "false");
    }

    var polls = 0;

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
      document.getElementById("reveal-confirm").addEventListener("click", function () {
        var errorBox = document.getElementById("reveal-error");
        errorBox.textContent = "";
        call("reveal_personal", { reference: reference }, "POST").then(function (p) {
          var address = [p.address_line1, p.address_line2, p.city, p.state, p.pin_code].filter(Boolean).join(", ");
          var dob = p.date_of_birth ? new Date(p.date_of_birth + "T12:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : null;
          var values = { date_of_birth: dob, phone_number: p.phone_number, father_husband_name: p.father_husband_name, address: address };
          document.querySelectorAll("[data-p]").forEach(function (el) {
            el.textContent = text(values[el.getAttribute("data-p")]);
            el.classList.remove("masked");
          });
          document.getElementById("reveal-open").remove();
          document.getElementById("reveal-note").textContent = "Shown and recorded. The details hide again when you leave the page.";
          window.location.hash = "candidate";
          load();
        }).catch(function (err) {
          errorBox.textContent = err.userMessage || "The details could not be shown. Please try again.";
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
    call("mark_opened", { reference: reference }, "POST").catch(function () {}).then(load);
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
      stage.textContent = "";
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
      if (type === "PDF") {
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

  var screens = { home: home, applications: applications, applicant: applicant, documents: viewerScreen };
  var screen = document.body.getAttribute("data-screen");
  if (screens[screen]) screens[screen]();
})();
