// Sign-in page only: on the code step, say which address the code went to.
// Frappe's own line says "your registered email address", which is easy to mix
// up when signing in to two accounts (review 2026-12-08). The address shown is
// the one the person just typed, so nothing new is revealed.
(function () {
  if (!document.body || document.body.getAttribute("data-path") !== "login") return;
  var typed = "";
  function remember() {
    var field = document.getElementById("login_email");
    if (field && field.value.trim()) typed = field.value.trim();
  }
  ["input", "change", "click", "keydown", "submit"].forEach(function (name) {
    document.addEventListener(name, remember, true);
  });
  new MutationObserver(function () {
    var box = document.getElementById("otp_div");
    if (!box || !typed || !box.textContent.trim() || box.querySelector(".sqf-sent-to")) return;
    var line = document.createElement("div");
    line.className = "text-muted sqf-sent-to";
    line.style.paddingBottom = "15px";
    line.textContent = "Sent to " + typed + ". The code works for 5 minutes.";
    box.appendChild(line);
  }).observe(document.body, { childList: true, subtree: true });
})();
