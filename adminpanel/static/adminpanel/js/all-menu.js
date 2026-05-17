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
// SESSION KEEPALIVE (idle-based timeout)
// =========================================================
(function adminSessionKeepAlive() {
  const KEEPALIVE_URL = "/adminpanel/session/keepalive/";
  const MIN_INTERVAL_MS = 45 * 1000;
  let lastPingAt = 0;
  let pingInFlight = false;

  function pingKeepalive() {
    const now = Date.now();
    if (pingInFlight) return;
    if (now - lastPingAt < MIN_INTERVAL_MS) return;

    pingInFlight = true;
    fetch(`${KEEPALIVE_URL}?_=${now}`, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .catch(() => {})
      .finally(() => {
        lastPingAt = Date.now();
        pingInFlight = false;
      });
  }

  const activityEvents = ["click", "keydown", "pointerdown", "touchstart", "scroll"];
  activityEvents.forEach((eventName) => {
    window.addEventListener(eventName, pingKeepalive, { passive: true });
  });

  window.addEventListener("focus", pingKeepalive);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) pingKeepalive();
  });
})();

// =========================================================
// GLOBAL SCROLL POSITION PERSISTENCE (ADMINPANEL)
// =========================================================
(function adminPanelScrollPersistence() {
  const pagePath = window.location.pathname;
  const scrollStorageKey = `adminpanel:scroll:${pagePath}`;

  function resolveScrollContainer() {
    const directCandidates = [
      document.getElementById("mainContent"),
      document.querySelector("main.flex-1.min-w-0.overflow-y-auto"),
      document.querySelector("main"),
    ].filter(Boolean);

    const nestedCandidates = Array.from(
      document.querySelectorAll(
        "main .overflow-y-auto, main [class*='overflow-y-auto'], #mainContent .overflow-y-auto"
      )
    );

    const candidates = [...directCandidates, ...nestedCandidates];
    if (!candidates.length) return window;

    const firstScrollable = candidates.find((node) => {
      if (!(node instanceof HTMLElement)) return false;
      return node.scrollHeight > node.clientHeight + 4;
    });

    return firstScrollable || candidates[0] || window;
  }

  function getScrollTop(target) {
    if (!target || target === window) return Number(window.scrollY || 0);
    return Number(target.scrollTop || 0);
  }

  function setScrollTop(target, value) {
    const safeTop = Number.isFinite(value) && value >= 0 ? value : 0;
    if (!target || target === window) {
      window.scrollTo(0, safeTop);
      return;
    }
    target.scrollTop = safeTop;
  }

  function saveScrollPosition() {
    const target = resolveScrollContainer();
    const top = getScrollTop(target);
    try {
      sessionStorage.setItem(scrollStorageKey, String(top));
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let raw = "";
    try {
      raw = sessionStorage.getItem(scrollStorageKey) || "";
    } catch (_error) {
      raw = "";
    }
    if (!raw) return;

    const top = Number(raw);
    if (!Number.isFinite(top) || top < 0) return;

    const target = resolveScrollContainer();
    setScrollTop(target, top);
    window.requestAnimationFrame(() => {
      setScrollTop(target, top);
    });
  }

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  document.addEventListener("DOMContentLoaded", function () {
    restoreScrollPosition();

    const target = resolveScrollContainer();
    let ticking = false;
    const onScroll = function () {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(() => {
        saveScrollPosition();
        ticking = false;
      });
    };

    if (target && target !== window && typeof target.addEventListener === "function") {
      target.addEventListener("scroll", onScroll, { passive: true });
    } else {
      window.addEventListener("scroll", onScroll, { passive: true });
    }

    document.addEventListener("submit", saveScrollPosition, true);
    document.addEventListener(
      "click",
      function (event) {
        const targetEl = event.target;
        if (!(targetEl instanceof Element)) return;
        const actionable = targetEl.closest("a, button");
        if (!actionable) return;
        saveScrollPosition();
      },
      true
    );
  });

  window.addEventListener("beforeunload", saveScrollPosition, { passive: true });
  window.addEventListener("pagehide", saveScrollPosition);
})();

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

// =========================================================
// SIDEBAR
// =========================================================

// // 1 Áp trạng thái NGAY LẬP TỨC (chạy càng sớm càng tốt)
// (function () {
//   const savedState = localStorage.getItem("sidebarState");

//   if (savedState === "collapsed") {
//     document.documentElement.classList.add("sidebar-preload-collapsed");
//   }
// })();

// // 2 Khi DOM sẵn sàng thì hoàn tất setup
// document.addEventListener("DOMContentLoaded", function () {
//   const sidebar = document.getElementById("sidebar");
//   const logoText = document.getElementById("logoText");
//   const icon = document.getElementById("sidebarIcon");

//   if (!sidebar) return;

//   const savedState = localStorage.getItem("sidebarState");

//   if (savedState === "collapsed") {
//     sidebar.classList.remove("sidebar-expanded");
//     sidebar.classList.add("sidebar-collapsed");

//     if (logoText) logoText.classList.add("hidden");
//     if (icon) icon.classList.add("rotate-180");
//   }

//   // Sau khi xử lý xong thì xóa preload class
//   document.documentElement.classList.remove("sidebar-preload-collapsed");
// });

// // 3 Toggle sidebar
// function toggleSidebar() {
//   const sidebar = document.getElementById("sidebar");
//   const logoText = document.getElementById("logoText");
//   const icon = document.getElementById("sidebarIcon");

//   if (!sidebar) return;

//   sidebar.classList.toggle("sidebar-collapsed");
//   sidebar.classList.toggle("sidebar-expanded");

//   const isCollapsed = sidebar.classList.contains("sidebar-collapsed");

//   localStorage.setItem("sidebarState", isCollapsed ? "collapsed" : "expanded");

//   if (logoText) logoText.classList.toggle("hidden", isCollapsed);
//   if (icon) icon.classList.toggle("rotate-180", isCollapsed);
// }
