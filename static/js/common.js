document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".toggle-visibility").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-target");
      const input = document.getElementById(targetId);
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.textContent = showing ? "Show" : "Hide";
    });
  });

  document.querySelectorAll(".flash").forEach((flashEl, i) => {
    setTimeout(() => {
      flashEl.classList.add("flash-hide");
      setTimeout(() => flashEl.remove(), 400);
    }, 5000 + i * 200);
  });

  // --- Settings corner widget (fixed gear icon -> dropdown menu) ---
  const corner = document.getElementById("settings-corner");
  const cornerBtn = document.getElementById("settings-corner-btn");
  if (corner && cornerBtn) {
    const closeCorner = () => {
      corner.classList.remove("is-open");
      cornerBtn.classList.remove("is-open");
      cornerBtn.setAttribute("aria-expanded", "false");
    };
    cornerBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = corner.classList.toggle("is-open");
      cornerBtn.classList.toggle("is-open", open);
      cornerBtn.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("click", (e) => {
      if (!corner.contains(e.target)) closeCorner();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeCorner();
    });
  }
});
