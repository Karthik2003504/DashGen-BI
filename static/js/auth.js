(function () {
  const passwordInput = document.getElementById("password");
  const rules = document.getElementById("password-rules");
  if (!passwordInput || !rules) return;

  const checks = {
    length: (v) => v.length >= 8,
    upper: (v) => /[A-Z]/.test(v),
    lower: (v) => /[a-z]/.test(v),
    number: (v) => /[0-9]/.test(v),
    special: (v) => /[!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/.test(v),
  };

  passwordInput.addEventListener("input", () => {
    const value = passwordInput.value;
    Object.entries(checks).forEach(([key, test]) => {
      const li = rules.querySelector(`[data-rule="${key}"]`);
      if (!li) return;
      li.classList.toggle("valid", test(value));
    });
  });
})();
