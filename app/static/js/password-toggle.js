// Show/hide password: a button with data-toggle-password="<id of the password box>"
// switches that box between hidden dots and plain text.
document.addEventListener("click", function (e) {
  var btn = e.target.closest("[data-toggle-password]");
  if (!btn) return;

  var input = document.getElementById(btn.dataset.togglePassword);
  if (!input) return;

  var show = (input.type === "password");
  input.type = show ? "text" : "password";
  btn.textContent = show ? "Hide" : "Show";
  btn.setAttribute("aria-pressed", show ? "true" : "false");
});