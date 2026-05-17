// =========================================================
// Tailwind config
// =========================================================
tailwind.config = {
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        primary: "#136dec",
        "background-light": "#f6f7f8",
        "background-dark": "#101822",
      },
      fontFamily: {
        display: ["Lexend", "sans-serif"],
      },
    },
  },
};

// =========================================================
// SIDEBAR PRODUCTION (ANTI JUMP - FINAL)
// =========================================================

// SAFE localStorage
function getSidebarState() {
  try {
    return localStorage.getItem("sidebarState");
  } catch (e) {
    return null;
  }
}

// Optional per-page reset: when the user reloads (F5), clear URL query/hash
// so the current page returns to its default state.
(function handleResetOnReload() {
  let shouldResetOnReload = false;
  try {
    if (document.body) {
      shouldResetOnReload = document.body.dataset.resetOnReload === "true";
    }
  } catch (e) {}
  if (!shouldResetOnReload) return;

  let navType = "";
  try {
    const navigationEntries = performance.getEntriesByType("navigation");
    if (navigationEntries && navigationEntries.length) {
      navType = navigationEntries[0].type || "";
    } else if (performance.navigation && performance.navigation.type === 1) {
      navType = "reload";
    }
  } catch (e) {}

  if (navType !== "reload") return;
  if (!window.location.search && !window.location.hash) return;

  window.location.replace(window.location.pathname);
})();

// PRELOAD (chạy ngay khi parse HTML)
(function () {
  const savedState = getSidebarState();

  if (savedState === "collapsed") {
    document.documentElement.classList.add("sidebar-preload-collapsed");
  }
})();

document.addEventListener("DOMContentLoaded", function () {
  const sidebar = document.getElementById("sidebar");
  const logoText = document.getElementById("logoText");
  const icon = document.getElementById("sidebarIcon");

  if (!sidebar) return;

  let isCollapsed = getSidebarState() === "collapsed";

  // MOBILE AUTO COLLAPSE
  if (window.innerWidth < 768) {
    isCollapsed = true;
  }

  applyState(isCollapsed);

  // Remove preload sau frame đầu
  requestAnimationFrame(() => {
    document.documentElement.classList.remove("sidebar-preload-collapsed");
  });

  // ===============================
  // APPLY STATE (DRY)
  // ===============================
  function applyState(collapsed) {
    document.body.classList.toggle("sidebar-collapsed", collapsed);
    document.body.classList.toggle("sidebar-expanded", !collapsed);

    if (logoText) logoText.classList.toggle("hidden", collapsed);
    if (icon) icon.classList.toggle("rotate-180", collapsed);
  }

  // ===============================
  // TOGGLE (GLOBAL)
  // ===============================
  window.toggleSidebar = function () {
    const collapsed = document.body.classList.toggle("sidebar-collapsed");

    document.body.classList.toggle("sidebar-expanded", !collapsed);

    try {
      localStorage.setItem(
        "sidebarState",
        collapsed ? "collapsed" : "expanded",
      );
    } catch (e) {}

    if (logoText) logoText.classList.toggle("hidden", collapsed);
    if (icon) icon.classList.toggle("rotate-180", collapsed);
  };
});
