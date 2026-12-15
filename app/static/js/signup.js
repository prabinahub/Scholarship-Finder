// Sign-up wizard: shows one step at a time. All steps are inside ONE form,
// which is posted once, when the last step is finished or skipped.
(function () {
  var form = document.getElementById("signup-form");
  if (!form) return;

  var card = document.getElementById("signup-card");
  var steps = form.querySelectorAll(".signup-step");
  var dots = form.querySelectorAll(".stepper .dot");
  var bars = form.querySelectorAll(".stepper .bar");
  var label = document.getElementById("step-label");
  var prevBtn = document.getElementById("btn-prev");
  var nextBtn = document.getElementById("btn-next");
  var skipBtn = document.getElementById("skip-btn");
  var total = steps.length;
  var current = 1;

  // Show step n and update the dots, the title and the buttons
  function show(n) {
    current = n;
    steps.forEach(function (s) {
      s.classList.toggle("active", Number(s.dataset.step) === n);
    });
    dots.forEach(function (d, i) { d.classList.toggle("done", i + 1 <= n); });
    bars.forEach(function (b, i) { b.classList.toggle("done", i + 1 < n); });
    label.textContent = "Step " + n + " of " + total + ": " + steps[n - 1].dataset.title;
    prevBtn.disabled = (n === 1);
    nextBtn.textContent = (n === total) ? "Create account" : "Next";
    // No Skip on step 1: the account details are always needed.
    // "hidden" keeps the space, so the dots do not jump when Skip appears.
    skipBtn.style.visibility = (n === 1) ? "hidden" : "visible";
  }

  // The boxes of step n
  function fieldsOf(n) {
    return form.querySelectorAll(
      '.signup-step[data-step="' + n + '"] input, ' +
      '.signup-step[data-step="' + n + '"] select');
  }

  // The first box of step n that breaks its rules (required, email, min length...)
  function firstInvalid(n) {
    var fields = fieldsOf(n);
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i].checkValidity()) return fields[i];
    }
    return null;
  }

  // Skipping a step means "I am not giving these details": empty its boxes
  function clearStep(n) {
    fieldsOf(n).forEach(function (f) { f.value = ""; });
  }

  // Send the form. The account step must be valid first (it matters when the
  // page was reopened after a server error and the password box is empty).
  function send() {
    var bad = firstInvalid(1);
    if (bad) { show(1); bad.reportValidity(); return; }
    form.submit();
  }

  nextBtn.addEventListener("click", function () {
    var bad = firstInvalid(current);
    if (bad) { bad.reportValidity(); return; }
    if (current < total) { show(current + 1); } else { send(); }
  });

  prevBtn.addEventListener("click", function () {
    if (current > 1) show(current - 1);
  });

  // Skip: forget this step and go to the next one; on the last step, finish
  skipBtn.addEventListener("click", function () {
    if (current === 1) return;
    clearStep(current);
    if (current < total) { show(current + 1); } else { send(); }
  });

  // Enter key = Next, so it never sends the form half way through
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    nextBtn.click();
  });
  form.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.tagName !== "BUTTON") {
      e.preventDefault();
      nextBtn.click();
    }
  });

  // After a server-side error the page opens at the step that has the problem
  show(Number(card.dataset.startStep) || 1);
})();