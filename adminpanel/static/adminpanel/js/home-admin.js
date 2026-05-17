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
        "warning-normal": "#22c55e",
        "warning-watch": "#facc15",
        "warning-risk": "#f59e0b",
        "warning-danger": "#ef4444",
      },
      fontFamily: {
        display: ["Lexend", "sans-serif"],
      },
      borderRadius: {
        DEFAULT: "0.25rem",
        lg: "0.5rem",
        xl: "0.75rem",
        full: "9999px",
      },
    },
  },
};

document.addEventListener("DOMContentLoaded", function () {
  const refreshBtn = document.getElementById("homeRefreshBtn");
  if (refreshBtn) {
    refreshBtn.addEventListener("click", function () {
      if (refreshBtn.disabled) return;
      refreshBtn.disabled = true;
      refreshBtn.classList.add("opacity-80", "cursor-not-allowed");

      const iconNode = refreshBtn.querySelector("[data-refresh-icon]");
      const textNode = refreshBtn.querySelector("[data-refresh-text]");
      if (iconNode) iconNode.classList.add("animate-spin");
      if (textNode) textNode.textContent = "Đang làm mới...";

      const currentUrl = new URL(window.location.href);
      currentUrl.searchParams.set("_refresh", String(Date.now()));
      window.location.assign(currentUrl.toString());
    });
  }

  const barNodes = document.querySelectorAll("[data-bar-height]");
  const warningChartContainer = document.querySelector("[data-warning-chart-container]");
  const warningTooltip = document.getElementById("homeWarningBarTooltip");

  function hideWarningTooltip() {
    if (!warningTooltip) return;
    warningTooltip.classList.remove("opacity-100", "translate-y-0");
    warningTooltip.classList.add("opacity-0", "translate-y-1");
    setTimeout(function () {
      warningTooltip.classList.add("hidden");
    }, 120);
  }

  function positionWarningTooltip(event) {
    if (!warningTooltip || !warningChartContainer) return;
    const containerBox = warningChartContainer.getBoundingClientRect();
    const tooltipBox = warningTooltip.getBoundingClientRect();
    const cursorX = event.clientX - containerBox.left;
    const cursorY = event.clientY - containerBox.top;

    let left = cursorX + 14;
    let top = cursorY - tooltipBox.height - 12;

    if (left + tooltipBox.width > containerBox.width - 8) {
      left = cursorX - tooltipBox.width - 14;
    }
    if (left < 8) left = 8;
    if (top < 8) top = cursorY + 14;
    if (top + tooltipBox.height > containerBox.height - 8) {
      top = Math.max(8, containerBox.height - tooltipBox.height - 8);
    }

    warningTooltip.style.left = left + "px";
    warningTooltip.style.top = top + "px";
  }

  barNodes.forEach(function (node) {
    const raw = Number(node.getAttribute("data-bar-height"));
    const safe = Number.isFinite(raw) ? Math.max(0, Math.min(100, raw)) : 0;
    node.style.height = safe + "%";

    const labelNode = node.querySelector("[data-bar-label]");
    if (!labelNode) return;
    const count = Number(node.getAttribute("data-bar-count"));
    const percent = Number(node.getAttribute("data-bar-percent"));
    const tone = String(node.getAttribute("data-bar-tone") || "light");
    const status = String(node.getAttribute("data-bar-status") || "").trim().toLowerCase();
    const isWarningStatus =
      status === "cần theo dõi" || status === "nguy cơ" || status === "nguy hiểm";

    const safeCount = Number.isFinite(count) ? Math.max(0, Math.round(count)) : 0;
    const safePercent = Number.isFinite(percent) ? Math.max(0, Math.min(100, Math.round(percent))) : 0;
    if (safeCount <= 0) {
      labelNode.className = "hidden pointer-events-none";
      labelNode.textContent = "";
      return;
    }

    if (isWarningStatus) {
      const badgeTextColor = tone === "dark" ? "text-[#8a5a00]" : "text-[#334155]";
      labelNode.className =
        "pointer-events-none absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-white shadow-sm px-2 text-center text-[12px] font-bold leading-none whitespace-nowrap " +
        badgeTextColor;
      labelNode.textContent = String(safeCount);
      return;
    }

    if (warningTooltip && warningChartContainer) {
      const cohortLabel = String(node.getAttribute("data-bar-cohort") || "--").trim();
      const statusLabel = String(node.getAttribute("data-bar-status") || "--").trim();
      const tooltipHtml =
        '<div class="text-[12px] leading-[1.45] mb-1.5">' +
        '<span class="font-semibold text-[#ffffff]">' +
        cohortLabel +
        '</span><span class="font-normal text-[#e5e7eb]">: ' +
        statusLabel +
        "</span>" +
        "</div>" +
        '<div class="mt-1 text-[12px] font-normal text-[#e5e7eb] leading-[1.45]">Số lượng: ' +
        safeCount +
        "</div>" +
        '<div class="mt-1 text-[12px] font-normal text-[#e5e7eb] leading-[1.45]">Tỷ lệ: ' +
        safePercent +
        "%</div>";

      node.addEventListener("mouseenter", function (event) {
        if (safeCount <= 0) return;
        warningTooltip.innerHTML = tooltipHtml;
        warningTooltip.classList.remove("hidden");
        requestAnimationFrame(function () {
          warningTooltip.classList.remove("opacity-0", "translate-y-1");
          warningTooltip.classList.add("opacity-100", "translate-y-0");
          positionWarningTooltip(event);
        });
      });

      node.addEventListener("mousemove", function (event) {
        if (safeCount <= 0 || warningTooltip.classList.contains("hidden")) return;
        positionWarningTooltip(event);
      });

      node.addEventListener("mouseleave", function () {
        hideWarningTooltip();
      });
    }

    if (safe >= 18) {
      const textColorClass = tone === "dark" ? "text-[#111418]" : "text-white";
      labelNode.className =
        "pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-[13px] leading-tight font-bold " +
        textColorClass;
      labelNode.textContent = String(safeCount);
      return;
    }

    const pillTextColor = tone === "dark" ? "text-[#8a5a00]" : "text-[#334155]";
    labelNode.className =
      "pointer-events-none absolute top-0 left-1/2 -translate-x-1/2 mt-1 px-2 py-0.5 rounded-full bg-white/95 shadow-sm text-[11px] font-bold whitespace-nowrap " +
      pillTextColor;
    labelNode.textContent = String(safeCount);
  });

  const notificationNodes = Array.from(
    document.querySelectorAll("[data-home-notification-item]")
  );
  const loadMoreNotificationsBtn = document.getElementById(
    "homeLoadMoreNotificationsBtn"
  );
  if (notificationNodes.length > 0 && loadMoreNotificationsBtn) {
    const step = 3;
    const initialVisibleCount = Math.min(step, notificationNodes.length);
    function getVisibleCount() {
      return notificationNodes.filter(function (node) {
        return !node.classList.contains("hidden");
      }).length;
    }
    function showCount(count) {
      notificationNodes.forEach(function (node, index) {
        node.classList.toggle("hidden", index >= count);
      });
    }
    function syncLoadMoreState() {
      const visibleCount = getVisibleCount();
      loadMoreNotificationsBtn.hidden = notificationNodes.length <= initialVisibleCount;
      loadMoreNotificationsBtn.textContent =
        visibleCount >= notificationNodes.length
          ? "Thu gọn thông báo"
          : "Tải thêm thông báo";
    }
    loadMoreNotificationsBtn.addEventListener("click", function () {
      const visibleCount = getVisibleCount();
      if (visibleCount >= notificationNodes.length) {
        showCount(initialVisibleCount);
        syncLoadMoreState();
        return;
      }
      const nextVisibleCount = Math.min(
        visibleCount + step,
        notificationNodes.length
      );
      showCount(nextVisibleCount);
      syncLoadMoreState();
    });
    syncLoadMoreState();
  }

  const cohortSelect = document.getElementById("homeCohortFilter");
  const cohortBtn = document.getElementById("homeCohortBtn");
  const cohortText = document.getElementById("homeCohortText");
  const cohortArrow = document.getElementById("homeCohortArrow");
  const cohortMenu = document.getElementById("homeCohortMenu");
  const cohortCards = Array.from(document.querySelectorAll("[data-select-item]"));

  if (!cohortSelect || !cohortBtn || !cohortText || !cohortArrow || !cohortMenu) {
    return;
  }

  function setOpen(open) {
    cohortMenu.classList.toggle("hidden", !open);
    cohortBtn.setAttribute("aria-expanded", open ? "true" : "false");
    cohortArrow.classList.toggle("rotate-180", open);
    cohortBtn.classList.toggle("bg-blue-50", open);
    cohortBtn.classList.toggle("border-blue-300", open);
    cohortBtn.classList.toggle("shadow-md", open);
  }

  function renderCohortDropdown() {
    const options = Array.from(cohortSelect.options || []);
    const selectedValue = String(cohortSelect.value || "");
    const selectedOption =
      options.find(function (opt) {
        return String(opt.value || "") === selectedValue;
      }) || options[0];

    const selectedText = selectedOption ? String(selectedOption.textContent || "").trim() : "--";
    cohortText.textContent = selectedText;
    const hasSelectedOption = Boolean(
      selectedOption && selectedText && selectedText !== "--"
    );
    cohortText.className = hasSelectedOption
      ? "truncate text-primary font-bold"
      : "truncate text-slate-600 font-medium";

    cohortMenu.innerHTML = options
      .map(function (opt) {
        const value = String(opt.value || "");
        const text = String(opt.textContent || "").trim();
        const isSelected = value === selectedValue;
        return (
          '<li>' +
          '<button type="button" class="w-full rounded-lg border border-transparent px-3 py-2 text-left text-sm transition-all duration-150 ' +
          (isSelected
            ? "bg-blue-50 text-primary font-semibold border-blue-200 shadow-sm"
            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 hover:border-slate-200") +
          '" data-home-cohort-option="' +
          value.replace(/"/g, "&quot;") +
          '">' +
          text +
          "</button>" +
          "</li>"
        );
      })
      .join("");
    syncActiveCohortCard();
  }

  function syncActiveCohortCard() {
    if (!cohortCards.length) return;
    const selectedValue = String(cohortSelect.value || "").trim().toUpperCase();
    let hasMatched = false;

    cohortCards.forEach(function (card) {
      const label = String(card.getAttribute("data-cohort-label") || "").trim().toUpperCase();
      const isActive = Boolean(selectedValue) && label === selectedValue;
      card.setAttribute("data-active", isActive ? "true" : "false");
      if (isActive) hasMatched = true;
    });

    if (!hasMatched) {
      cohortCards.forEach(function (card, index) {
        card.setAttribute("data-active", index === 0 ? "true" : "false");
      });
    }
  }

  cohortBtn.addEventListener("click", function () {
    const willOpen = cohortMenu.classList.contains("hidden");
    setOpen(willOpen);
  });

  cohortMenu.addEventListener("click", function (event) {
    const optionBtn = event.target.closest("[data-home-cohort-option]");
    if (!optionBtn) return;
    const nextValue = String(optionBtn.getAttribute("data-home-cohort-option") || "");
    if (String(cohortSelect.value || "") !== nextValue) {
      cohortSelect.value = nextValue;
      cohortSelect.dispatchEvent(new Event("change", { bubbles: true }));
    }
    renderCohortDropdown();
    setOpen(false);
  });

  cohortSelect.addEventListener("change", renderCohortDropdown);

  cohortCards.forEach(function (card) {
    card.addEventListener("click", function () {
      const label = String(card.getAttribute("data-cohort-label") || "").trim();
      if (!label) return;
      const hasOption = Array.from(cohortSelect.options || []).some(function (opt) {
        return String(opt.value || "").trim() === label;
      });
      if (!hasOption) return;
      if (String(cohortSelect.value || "").trim() !== label) {
        cohortSelect.value = label;
        cohortSelect.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        syncActiveCohortCard();
      }
    });
  });
  document.addEventListener("click", function (event) {
    if (cohortBtn.contains(event.target)) return;
    if (cohortMenu.contains(event.target)) return;
    setOpen(false);
  });

  renderCohortDropdown();
});
