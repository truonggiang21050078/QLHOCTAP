document.addEventListener("DOMContentLoaded", function () {
  const form = document.getElementById("updateHistoryFilterForm");
  const searchInput = document.getElementById("updateHistorySearchInput");
  const statusFilter = document.getElementById("updateHistoryStatusFilter");
  const statusFilterBtn = document.getElementById("updateHistoryStatusFilterBtn");
  const statusFilterText = document.getElementById("updateHistoryStatusFilterText");
  const statusFilterArrow = document.getElementById("updateHistoryStatusFilterArrow");
  const statusFilterMenu = document.getElementById("updateHistoryStatusFilterMenu");
  const dateFilter = document.getElementById("updateHistoryDateFilter");
  const tableBody = document.getElementById("updateHistoryTableBody");
  const emptyRow = document.getElementById("updateHistoryEmptyRow");
  const noSearchResultsRow = document.getElementById("updateHistoryNoSearchResultsRow");
  const historyRows = Array.from(document.querySelectorAll("tr[data-history-row='true']"));

  if (!form) return;

  let isSubmitting = false;
  let lastSubmittedDateValue = dateFilter ? normalizeDateValue(dateFilter.value) || "" : "";

  function normalizeDateValue(rawValue) {
    const text = String(rawValue || "").trim();
    if (!text) return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
      return text;
    }

    const slashMatch = text.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})$/);
    if (!slashMatch) return null;

    const day = slashMatch[1].padStart(2, "0");
    const month = slashMatch[2].padStart(2, "0");
    const year = slashMatch[3];
    const normalized = year + "-" + month + "-" + day;
    const parsed = new Date(normalized + "T00:00:00");
    if (Number.isNaN(parsed.getTime())) return null;
    if (
      parsed.getFullYear() !== Number(year) ||
      parsed.getMonth() + 1 !== Number(month) ||
      parsed.getDate() !== Number(day)
    ) {
      return null;
    }
    return normalized;
  }

  function submitFilters() {
    if (isSubmitting) return;
    isSubmitting = true;
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit();
      return;
    }
    form.submit();
  }

  form.addEventListener("submit", function () {
    isSubmitting = true;
  });

  function renderSearchResults() {
    if (!searchInput || !tableBody) return;
    const keyword = String(searchInput.value || "")
      .trim()
      .toLowerCase();

    let visibleCount = 0;
    historyRows.forEach(function (row) {
      const haystack = String(row.dataset.searchText || "").toLowerCase();
      const matched = !keyword || haystack.includes(keyword);
      row.classList.toggle("hidden", !matched);
      if (matched) visibleCount += 1;
    });

    if (noSearchResultsRow) {
      noSearchResultsRow.classList.toggle("hidden", visibleCount > 0 || !historyRows.length);
    }
    if (emptyRow) {
      emptyRow.classList.toggle("hidden", visibleCount > 0 || !!historyRows.length);
    }
  }

  function closeStatusMenu() {
    if (statusFilterMenu) statusFilterMenu.classList.add("hidden");
    if (statusFilterArrow) statusFilterArrow.style.transform = "rotate(0deg)";
  }

  function stabilizeStatusDropdownWidth() {
    if (!statusFilter || !statusFilterBtn || !statusFilterText || !statusFilterMenu) return;
    const labels = Array.from(statusFilter.options || [])
      .map(function (option) {
        return String(option.textContent || "").trim();
      })
      .filter(Boolean);
    if (!labels.length) return;

    const style = window.getComputedStyle(statusFilterText);
    const probe = document.createElement("span");
    probe.style.position = "absolute";
    probe.style.visibility = "hidden";
    probe.style.whiteSpace = "nowrap";
    probe.style.fontFamily = style.fontFamily;
    probe.style.fontSize = style.fontSize;
    probe.style.fontWeight = style.fontWeight;
    probe.style.letterSpacing = style.letterSpacing;
    probe.style.lineHeight = style.lineHeight;
    document.body.appendChild(probe);

    let maxTextWidth = 0;
    labels.forEach(function (label) {
      probe.textContent = label;
      maxTextWidth = Math.max(maxTextWidth, probe.getBoundingClientRect().width);
    });
    document.body.removeChild(probe);

    const buttonStyle = window.getComputedStyle(statusFilterBtn);
    const paddingLeft = Number.parseFloat(buttonStyle.paddingLeft || "0") || 0;
    const paddingRight = Number.parseFloat(buttonStyle.paddingRight || "0") || 0;
    const iconWidth = statusFilterArrow ? statusFilterArrow.getBoundingClientRect().width || 20 : 20;
    const gap = 8;
    const targetWidth = Math.ceil(maxTextWidth + paddingLeft + paddingRight + iconWidth + gap + 2);
    statusFilterBtn.style.width = targetWidth + "px";
    statusFilterMenu.style.minWidth = targetWidth + "px";
  }

  function renderStatusMenu() {
    if (!statusFilter || !statusFilterMenu || !statusFilterText) return;
    const selectedValue = String(statusFilter.value || "");
    const selectedOption = statusFilter.options[statusFilter.selectedIndex] || null;
    statusFilterText.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Tất cả trạng thái";
    statusFilterText.classList.add("text-primary");

    const fragment = document.createDocumentFragment();
    Array.from(statusFilter.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;
      const li = document.createElement("li");
      li.className = [
        "px-4 py-2.5 text-sm font-medium transition-colors cursor-pointer",
        isSelected ? "bg-blue-50 text-primary" : "text-slate-700 hover:bg-slate-50 hover:text-slate-900",
      ].join(" ");
      li.textContent = optionLabel;
      li.addEventListener("click", function () {
        if (optionValue === String(statusFilter.value || "")) {
          closeStatusMenu();
          return;
        }
        statusFilter.value = optionValue;
        closeStatusMenu();
        statusFilter.dispatchEvent(new Event("change", { bubbles: true }));
      });
      fragment.appendChild(li);
    });
    statusFilterMenu.replaceChildren(fragment);
    stabilizeStatusDropdownWidth();
  }

  if (searchInput) {
    searchInput.addEventListener("input", function () {
      renderSearchResults();
    });

    searchInput.addEventListener("keydown", function (event) {
      if (event.key !== "Enter") return;
      event.preventDefault();
      submitFilters();
    });
  }

  if (statusFilterBtn && statusFilterMenu) {
    statusFilterBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      const willOpen = statusFilterMenu.classList.contains("hidden");
      closeStatusMenu();
      if (willOpen) {
        statusFilterMenu.classList.remove("hidden");
        if (statusFilterArrow) statusFilterArrow.style.transform = "rotate(180deg)";
      }
    });
  }

  if (dateFilter) {
    function submitDateFilter() {
      const rawValue = String(dateFilter.value || "").trim();
      const normalized = normalizeDateValue(rawValue);
      if (!rawValue) {
        if (!lastSubmittedDateValue) return;
        lastSubmittedDateValue = "";
        submitFilters();
        return;
      }
      if (normalized === null || !normalized) return;
      if (normalized === lastSubmittedDateValue) return;
      lastSubmittedDateValue = normalized;
      submitFilters();
    }

    dateFilter.addEventListener("change", submitDateFilter);
    dateFilter.addEventListener("keydown", function (event) {
      if (event.key !== "Enter") return;
      event.preventDefault();
      submitDateFilter();
    });
  }

  [statusFilter].forEach(function (field) {
    if (!field) return;
    field.addEventListener("change", function () {
      renderStatusMenu();
      submitFilters();
    });
    field.addEventListener("input", submitFilters);
  });

  document.addEventListener("click", function (event) {
    if (statusFilterBtn && statusFilterBtn.contains(event.target)) return;
    if (statusFilterMenu && statusFilterMenu.contains(event.target)) return;
    closeStatusMenu();
  });

  window.addEventListener("resize", function () {
    stabilizeStatusDropdownWidth();
  });

  renderStatusMenu();
  renderSearchResults();
});
