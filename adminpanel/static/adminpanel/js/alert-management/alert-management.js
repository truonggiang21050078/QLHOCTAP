document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const endpoint = body.dataset.alertDashboardApi || "";
  const scoreManagementUrl = body.dataset.scoreManagementUrl || "#";

  const el = {
    termFilter: document.getElementById("alertTermFilter"),
    termFilterDropdown: document.getElementById("alertTermFilterDropdown"),
    termFilterTrigger: document.getElementById("alertTermFilterTrigger"),
    termFilterLabel: document.getElementById("alertTermFilterLabel"),
    termFilterArrow: document.getElementById("alertTermFilterArrow"),
    termFilterMenu: document.getElementById("alertTermFilterMenu"),
    levelFilter: document.getElementById("alertLevelFilter"),
    levelFilterDropdown: document.getElementById("alertLevelFilterDropdown"),
    levelFilterTrigger: document.getElementById("alertLevelFilterTrigger"),
    levelFilterLabel: document.getElementById("alertLevelFilterLabel"),
    levelFilterArrow: document.getElementById("alertLevelFilterArrow"),
    levelFilterMenu: document.getElementById("alertLevelFilterMenu"),
    reasonFilter: document.getElementById("alertReasonFilter"),
    reasonFilterDropdown: document.getElementById("alertReasonFilterDropdown"),
    reasonFilterTrigger: document.getElementById("alertReasonFilterTrigger"),
    reasonFilterLabel: document.getElementById("alertReasonFilterLabel"),
    reasonFilterArrow: document.getElementById("alertReasonFilterArrow"),
    reasonFilterMenu: document.getElementById("alertReasonFilterMenu"),
    majorFilter: document.getElementById("alertMajorFilter"),
    majorFilterDropdown: document.getElementById("alertMajorFilterDropdown"),
    majorFilterTrigger: document.getElementById("alertMajorFilterTrigger"),
    majorFilterLabel: document.getElementById("alertMajorFilterLabel"),
    majorFilterArrow: document.getElementById("alertMajorFilterArrow"),
    majorFilterMenu: document.getElementById("alertMajorFilterMenu"),
    resetFilterButton: document.getElementById("alertResetFilterButton"),
    summaryTotal: document.getElementById("alertSummaryTotal"),
    summaryTotalTrend: document.getElementById("alertSummaryTotalTrend"),
    summaryNew: document.getElementById("alertSummaryNew"),
    summaryNewIcon: document.getElementById("alertSummaryNewIcon"),
    summaryNewTrend: document.getElementById("alertSummaryNewTrend"),
    summaryImprove: document.getElementById("alertSummaryImprove"),
    summaryImproveBar: document.getElementById("alertSummaryImproveBar"),
    distributionChart: document.getElementById("alertDistributionChart"),
    tableBody: document.getElementById("alertTableBody"),
    rangeLabel: document.getElementById("alertRangeLabel"),
    pagePrevButton: document.getElementById("alertPagePrevButton"),
    pageButtons: document.getElementById("alertPageButtons"),
    pageNextButton: document.getElementById("alertPageNextButton"),
  };

  if (!endpoint || !el.tableBody) {
    document.documentElement.classList.remove("alert-hydrating");
    return;
  }

  const state = {
    requestId: 0,
    controller: null,
    hydrated: false,
    page: 1,
    currentPagination: {
      page: 1,
      total_pages: 1,
      has_previous: false,
      has_next: false,
    },
  };

  function releaseHydration() {
    if (state.hydrated) return;
    state.hydrated = true;
    document.documentElement.classList.remove("alert-hydrating");
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatDate(value) {
    if (!value) return "--";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "--";
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).format(date);
  }

  function setBusy(isBusy) {
    el.tableBody.setAttribute("aria-busy", isBusy ? "true" : "false");
    [
      el.termFilter,
      el.termFilterTrigger,
      el.levelFilterTrigger,
      el.reasonFilterTrigger,
      el.majorFilterTrigger,
      el.levelFilter,
      el.reasonFilter,
      el.majorFilter,
      el.resetFilterButton,
      el.pagePrevButton,
      el.pageButtons,
      el.pageNextButton,
    ].forEach(function (node) {
      if (!node) return;
      node.disabled = Boolean(isBusy);
      node.classList.toggle("opacity-70", Boolean(isBusy));
      node.classList.toggle("cursor-not-allowed", Boolean(isBusy));
    });
  }

  function setTermMenuOpen(open) {
    if (!el.termFilterDropdown || !el.termFilterMenu || !el.termFilterTrigger) return;
    el.termFilterDropdown.classList.toggle("is-open", Boolean(open));
    el.termFilterMenu.classList.toggle("hidden", !open);
    el.termFilterTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncTermFilterDropdown() {
    if (!el.termFilter || !el.termFilterMenu || !el.termFilterLabel) return;
    const options = Array.from(el.termFilter.options || []);
    const selectedValue = String(el.termFilter.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    });
    el.termFilterLabel.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Tất cả học kỳ";

    el.termFilterMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const active = value === selectedValue;
        return (
          '<button type="button" class="alert-term-option' +
          (active ? " is-active" : "") +
          '" data-value="' +
          escapeHtml(value) +
          '" role="option" aria-selected="' +
          (active ? "true" : "false") +
          '">' +
          escapeHtml(label) +
          "</button>"
        );
      })
      .join("");
  }

  function setLevelMenuOpen(open) {
    if (!el.levelFilterDropdown || !el.levelFilterMenu || !el.levelFilterTrigger) return;
    el.levelFilterDropdown.classList.toggle("is-open", Boolean(open));
    el.levelFilterMenu.classList.toggle("hidden", !open);
    el.levelFilterTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncLevelFilterDropdown() {
    if (!el.levelFilter || !el.levelFilterMenu || !el.levelFilterLabel) return;
    const options = Array.from(el.levelFilter.options || []);
    const selectedValue = String(el.levelFilter.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    });
    el.levelFilterLabel.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Tất cả mức độ";

    el.levelFilterMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const active = value === selectedValue;
        return (
          '<button type="button" class="alert-level-option' +
          (active ? " is-active" : "") +
          '" data-value="' +
          escapeHtml(value) +
          '" role="option" aria-selected="' +
          (active ? "true" : "false") +
          '">' +
          escapeHtml(label) +
          "</button>"
        );
      })
      .join("");
  }

  function setReasonMenuOpen(open) {
    if (!el.reasonFilterDropdown || !el.reasonFilterMenu || !el.reasonFilterTrigger) return;
    el.reasonFilterDropdown.classList.toggle("is-open", Boolean(open));
    el.reasonFilterMenu.classList.toggle("hidden", !open);
    el.reasonFilterTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncReasonFilterDropdown() {
    if (!el.reasonFilter || !el.reasonFilterMenu || !el.reasonFilterLabel) return;
    const options = Array.from(el.reasonFilter.options || []);
    const selectedValue = String(el.reasonFilter.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    });
    el.reasonFilterLabel.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Tất cả lý do";

    el.reasonFilterMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const active = value === selectedValue;
        return (
          '<button type="button" class="alert-reason-option' +
          (active ? " is-active" : "") +
          '" data-value="' +
          escapeHtml(value) +
          '" role="option" aria-selected="' +
          (active ? "true" : "false") +
          '">' +
          escapeHtml(label) +
          "</button>"
        );
      })
      .join("");
  }

  function setMajorMenuOpen(open) {
    if (!el.majorFilterDropdown || !el.majorFilterMenu || !el.majorFilterTrigger) return;
    el.majorFilterDropdown.classList.toggle("is-open", Boolean(open));
    el.majorFilterMenu.classList.toggle("hidden", !open);
    el.majorFilterTrigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncMajorFilterDropdown() {
    if (!el.majorFilter || !el.majorFilterMenu || !el.majorFilterLabel) return;
    const options = Array.from(el.majorFilter.options || []);
    const selectedValue = String(el.majorFilter.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    });
    el.majorFilterLabel.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Tất cả lớp/khoá";

    el.majorFilterMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const active = value === selectedValue;
        return (
          '<button type="button" class="alert-major-option' +
          (active ? " is-active" : "") +
          '" data-value="' +
          escapeHtml(value) +
          '" role="option" aria-selected="' +
          (active ? "true" : "false") +
          '">' +
          escapeHtml(label) +
          "</button>"
        );
      })
      .join("");
  }

  function parseTermValue(termValue) {
    const text = String(termValue || "").trim();
    if (!text) {
      return { academicYear: "", semester: "" };
    }
    const parts = text.split("|");
    return {
      academicYear: String(parts[0] || "").trim(),
      semester: String(parts[1] || "").trim(),
    };
  }

  function getSelectedFilters() {
    const term = parseTermValue(el.termFilter ? el.termFilter.value : "");
    return {
      academic_year: term.academicYear,
      semester: term.semester,
      level: String(el.levelFilter ? el.levelFilter.value : "").trim(),
      reason: String(el.reasonFilter ? el.reasonFilter.value : "").trim(),
      major: String(el.majorFilter ? el.majorFilter.value : "").trim(),
    };
  }

  function buildDashboardUrl() {
    const url = new URL(endpoint, window.location.origin);
    const filters = getSelectedFilters();
    if (filters.academic_year) url.searchParams.set("academic_year", filters.academic_year);
    if (filters.semester) url.searchParams.set("semester", filters.semester);
    if (filters.level) url.searchParams.set("level", filters.level);
    if (filters.reason) url.searchParams.set("reason", filters.reason);
    if (filters.major) url.searchParams.set("major", filters.major);
    url.searchParams.set("page", String(state.page || 1));
    return url.toString();
  }

  function setSelectOptions(select, options, selectedValue, allLabel, mapOption) {
    if (!select) return;
    const mapped = Array.isArray(options)
      ? options.map(function (item) {
          if (typeof mapOption === "function") return mapOption(item);
          return {
            value: String(item || "").trim(),
            label: String(item || "").trim(),
          };
        })
      : [];

    const merged = [{ value: "", label: allLabel }].concat(
      mapped.filter(function (item) {
        return item && item.value !== "";
      }),
    );

    select.innerHTML = merged
      .map(function (item) {
        return '<option value="' + escapeHtml(item.value) + '">' + escapeHtml(item.label) + "</option>";
      })
      .join("");

    const selectedText = String(selectedValue || "");
    const exists = merged.some(function (item) {
      return item.value === selectedText;
    });
    select.value = exists ? selectedText : "";
  }

  function syncFilterOptions(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};

    setSelectOptions(el.termFilter, filters.terms || [], "", "Tất cả học kỳ", function (term) {
      return {
        value: String(term.academic_year || "") + "|" + String(term.semester || ""),
        label: String(term.label || ""),
      };
    });

    setSelectOptions(el.levelFilter, filters.levels || [], selected.level || "", "Tất cả mức độ", function (item) {
      return {
        value: String(item.key || ""),
        label: String(item.label || ""),
      };
    });
    syncLevelFilterDropdown();

    setSelectOptions(el.reasonFilter, filters.reasons || [], selected.reason || "", "Tất cả lý do", function (item) {
      return {
        value: String(item.key || ""),
        label: String(item.label || ""),
      };
    });
    syncReasonFilterDropdown();

    setSelectOptions(el.majorFilter, filters.majors || [], selected.major || "", "Tất cả lớp/khoá", null);
    syncMajorFilterDropdown();

    const semesterText = Number(selected.semester || 0) > 0 ? String(selected.semester) : "";
    const selectedTermValue = selected.academic_year && semesterText ? selected.academic_year + "|" + semesterText : "";
    if (el.termFilter) {
      const termExists = Array.from(el.termFilter.options).some(function (option) {
        return option.value === selectedTermValue;
      });
      el.termFilter.value = termExists ? selectedTermValue : "";
    }
    syncTermFilterDropdown();
  }

  function renderSummary(payload) {
    const summary = (payload && payload.summary) || {};
    if (el.summaryTotal) el.summaryTotal.textContent = String(summary.total_alert_students || 0);
    if (el.summaryTotalTrend) {
      const totalTrendText = String(summary.total_alert_trend_text || "0 so với kỳ trước");
      const totalTrendType = String(summary.total_alert_trend_type || "same");
      el.summaryTotalTrend.textContent = totalTrendText;
      el.summaryTotalTrend.classList.remove(
        "text-red-500",
        "text-amber-600",
        "text-emerald-600",
        "text-[#617289]",
        "inline-flex",
        "items-center",
        "gap-1.5",
        "rounded-full",
        "px-2.5",
        "py-1.5",
        "text-[12px]",
        "font-medium",
      );
      if (totalTrendType === "increase") {
        el.summaryTotalTrend.classList.add("text-red-500");
      } else if (totalTrendType === "decrease") {
        el.summaryTotalTrend.classList.add("text-emerald-600");
      } else {
        el.summaryTotalTrend.classList.add("text-[#617289]");
      }
    }
    if (el.summaryNew) el.summaryNew.textContent = String(summary.new_cases_in_term || 0);
    if (el.summaryNewTrend) {
      const newTrendText = String(summary.new_cases_trend_text || "0 so với kỳ trước");
      const trendType = String(summary.new_cases_trend_type || "same");
      el.summaryNewTrend.textContent = newTrendText;
      el.summaryNewTrend.classList.remove(
        "text-amber-600",
        "text-emerald-600",
        "text-[#617289]",
        "inline-flex",
        "items-center",
        "gap-1.5",
        "rounded-full",
        "px-2.5",
        "py-1.5",
        "text-[12px]",
        "font-medium",
      );
      if (trendType === "increase") {
        el.summaryNewTrend.classList.add("text-amber-600");
      } else if (trendType === "decrease") {
        el.summaryNewTrend.classList.add("text-emerald-600");
      } else {
        el.summaryNewTrend.classList.add("text-[#617289]");
      }
    }
    if (el.summaryNewIcon) {
      const trendType = String(summary.new_cases_trend_type || "same");
      el.summaryNewIcon.classList.remove(
        "text-amber-600",
        "bg-amber-500/10",
        "text-emerald-600",
        "bg-emerald-500/10",
        "text-slate-600",
        "bg-slate-500/10",
      );
      if (trendType === "increase") {
        el.summaryNewIcon.textContent = "trending_up";
        el.summaryNewIcon.classList.add("text-amber-600", "bg-amber-500/10");
      } else if (trendType === "decrease") {
        el.summaryNewIcon.textContent = "trending_down";
        el.summaryNewIcon.classList.add("text-emerald-600", "bg-emerald-500/10");
      } else {
        el.summaryNewIcon.textContent = "remove";
        el.summaryNewIcon.classList.add("text-slate-600", "bg-slate-500/10");
      }
    }
    const improveRate = Math.max(0, Math.min(100, Number(summary.improved_gpa_rate || 0)));
    if (el.summaryImprove) el.summaryImprove.textContent = String(Math.round(improveRate)) + "%";
    if (el.summaryImproveBar) {
      el.summaryImproveBar.style.width = String(improveRate) + "%";
    }
  }

  function renderDistribution(payload) {
    if (!el.distributionChart) return;
    const distribution = Array.isArray(payload && payload.distribution) ? payload.distribution : [];
    el.distributionChart.classList.remove("justify-center", "justify-between", "justify-start");

    if (!distribution.length) {
      el.distributionChart.classList.add("justify-center");
      el.distributionChart.innerHTML =
        '<div class="w-full h-full flex items-center justify-center text-sm text-[#617289] dark:text-gray-400">Chưa có dữ liệu phân bố cảnh báo.</div>';
      return;
    }

    if (distribution.length <= 3) {
      el.distributionChart.classList.add("justify-center");
    } else {
      el.distributionChart.classList.add("justify-between");
    }

    const maxTotal = Math.max.apply(
      null,
      distribution.map(function (item) {
        return Number(item.total || item.count || 0);
      }),
    );
    function niceMaxY(value) {
      const n = Math.max(0, Number(value || 0));
      if (n <= 5) return 5;
      if (n <= 10) return 10;
      if (n <= 20) return 20;
      if (n <= 30) return 30;
      if (n <= 40) return 40;
      return Math.ceil(n / 10) * 10;
    }
    const maxY = niceMaxY(maxTotal);
    const chartTop = 35;
    const chartBottom = 26;
    const computedChartStyle = window.getComputedStyle(el.distributionChart);
    const paddingTop = Number.parseFloat(computedChartStyle.paddingTop || "0") || 0;
    const paddingBottom = Number.parseFloat(computedChartStyle.paddingBottom || "0") || 0;
    const containerHeight = Math.max(0, (el.distributionChart.clientHeight || 256) - paddingTop - paddingBottom);
    const chartHeight = Math.max(0, containerHeight - chartTop - chartBottom);
    const chartBottomPx = chartTop + chartHeight;
    function y(value) {
      if (maxY <= 0) return chartBottomPx;
      return chartBottomPx - (Math.max(0, Number(value || 0)) / maxY) * chartHeight;
    }
    const tickStep = maxY <= 5 ? 1 : maxY <= 10 ? 2 : maxY <= 20 ? 5 : 10;
    const yTicks = [];
    for (let tick = 0; tick <= maxY; tick += tickStep) {
      yTicks.push(tick);
    }
    if (yTicks[yTicks.length - 1] !== maxY) yTicks.push(maxY);
    const gridHtml =
      '<div class="alert-chart-grid">' +
      yTicks
        .map(function (tick) {
          const bottom = chartBottomPx - y(tick) + paddingBottom;
          return '<span class="alert-chart-grid-line" style="bottom:' + bottom + 'px;"></span>';
        })
        .join("") +
      "</div>";

    const yTickHtml =
      '<div class="alert-chart-y-ticks">' +
      yTicks
        .map(function (tick) {
          const bottom = chartBottomPx - y(tick) + paddingBottom;
          return '<span class="alert-chart-y-tick-label" style="bottom:' + bottom + 'px;">' + tick + "</span>";
        })
        .join("") +
      "</div>";

    const barsHtml = distribution
      .map(function (item) {
        const normal = Number(item.normal || 0);
        const watch = Number(item.watch || 0);
        const risk = Number(item.risk || 0);
        const danger = Number(item.danger || 0);
        const count = Number(item.total || item.count || 0);
        const safeTotal = Math.max(0, count);
        const barTop = y(safeTotal);
        const barHeight = Math.max(0, chartBottomPx - barTop);
        const colClass = distribution.length === 1 ? "alert-chart-col is-single" : "alert-chart-col";
        const segments = [
          { value: normal, color: "#22c55e" },
          { value: watch, color: "#facc15" },
          { value: risk, color: "#f59e0b" },
          { value: danger, color: "#ef4444" },
        ]
          .filter(function (segment) {
            return segment.value > 0;
          })
          .map(function (segment) {
            return {
              value: segment.value,
              color: segment.color,
              height: maxY > 0 ? (segment.value / maxY) * chartHeight : 0,
            };
          });
        if (segments.length) {
          const drawnHeight = segments.reduce(function (sum, segment) {
            return sum + segment.height;
          }, 0);
          const delta = barHeight - drawnHeight;
          segments[segments.length - 1].height = Math.max(0, segments[segments.length - 1].height + delta);
        }
        const segmentsHtml = segments
          .map(function (segment) {
            return (
              '<span class="alert-chart-segment" style="height:' +
              String(segment.height) +
              "px; background:" +
              segment.color +
              ';">' +
              '<span class="alert-chart-segment-value">' +
              segment.value +
              "</span></span>"
            );
          })
          .join("");

        return (
          '<div class="' +
          colClass +
          '" title="' +
          escapeHtml(
            "Lớp: " +
              item.major +
              " | Bình thường: " +
              normal +
              " | Cần theo dõi: " +
              watch +
              " | Nguy cơ: " +
              risk +
              " | Nguy hiểm: " +
              danger,
          ) +
          '">' +
          '<div class="alert-chart-bar" style="top:' +
          String(barTop) +
          "px; height:" +
          String(barHeight) +
          'px;">' +
          segmentsHtml +
          "</div>" +
          '<span class="alert-chart-class-label">' +
          escapeHtml(item.major || "--") +
          "</span>" +
          "</div>"
        );
      })
      .join("");
    el.distributionChart.innerHTML = gridHtml + yTickHtml + barsHtml;
  }

  function badgeClass(level) {
    if (level === "danger") {
      return "px-3 py-1 bg-red-100 text-red-600 dark:bg-red-900/40 dark:text-red-400 text-[10px] font-bold rounded-full";
    }
    return "px-3 py-1 bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-400 text-[10px] font-bold rounded-full";
  }

  function renderRows(payload) {
    const rows = Array.isArray(payload && payload.rows) ? payload.rows : [];
    if (!rows.length) {
      el.tableBody.innerHTML =
        '<tr><td colspan="6" class="px-6 py-8 text-center text-sm text-[#617289] dark:text-gray-400">Không có dữ liệu cảnh báo theo bộ lọc hiện tại.</td></tr>';
      return;
    }

    el.tableBody.innerHTML = rows
      .map(function (row) {
        return (
          '<tr class="hover:bg-[#f0f2f4]/30 dark:hover:bg-gray-800/30 transition-colors">' +
          '<td class="px-6 py-4 text-sm font-bold text-primary">' +
          escapeHtml(row.student_code) +
          "</td>" +
          '<td class="px-6 py-4 text-sm font-medium">' +
          escapeHtml(row.full_name) +
          "</td>" +
          '<td class="px-6 py-4"><span class="' +
          badgeClass(row.level) +
          '">' +
          escapeHtml(row.level_label) +
          "</span></td>" +
          '<td class="px-6 py-4 text-sm text-[#617289] dark:text-gray-400">' +
          escapeHtml(row.reason_detail || row.reason_label) +
          "</td>" +
          '<td class="px-6 py-4 text-sm text-center">' +
          escapeHtml(formatDate(row.updated_at)) +
          "</td>" +
          '<td class="px-6 py-4 text-right"><div class="flex justify-end gap-1">' +
          '<a href="' +
          escapeHtml(scoreManagementUrl) +
          '" class="p-2 text-[#617289] hover:text-primary" title="Xem chi tiết điểm">' +
          '<span class="material-symbols-outlined">visibility</span></a>' +
          "</div></td>" +
          "</tr>"
        );
      })
      .join("");
  }

  function createPageButton(pageNumber, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.page = String(pageNumber);
    button.className = isActive
      ? "size-8 flex items-center justify-center rounded bg-primary text-white text-sm font-bold shadow-sm"
      : "size-8 flex items-center justify-center rounded border border-[#f0f2f4] dark:border-gray-700 text-[#617289] hover:bg-white dark:hover:bg-gray-800 text-sm font-bold transition-colors";
    button.textContent = String(pageNumber);
    return button;
  }

  function createEllipsis() {
    const span = document.createElement("span");
    span.className = "size-8 inline-flex items-center justify-center text-[#617289] text-sm font-bold";
    span.textContent = "...";
    return span;
  }

  function buildPageItems(currentPage, totalPages) {
    if (totalPages <= 5) {
      return Array.from({ length: totalPages }, function (_item, index) {
        return index + 1;
      });
    }
    const items = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) items.push("ellipsis-start");
    for (let pageIndex = start; pageIndex <= end; pageIndex += 1) items.push(pageIndex);
    if (end < totalPages - 1) items.push("ellipsis-end");
    items.push(totalPages);
    return items;
  }

  function renderPagination(payload) {
    const pg = (payload && payload.pagination) || {};
    const page = Number(pg.page || 1);
    const totalPages = Math.max(Number(pg.total_pages || 1), 1);
    state.page = page;

    state.currentPagination = {
      page: page,
      total_pages: totalPages,
      has_previous: Boolean(pg.has_previous),
      has_next: Boolean(pg.has_next),
    };

    if (el.rangeLabel) {
      el.rangeLabel.textContent =
        "Hiển thị " +
        String(pg.start_index || 0) +
        " - " +
        String(pg.end_index || 0) +
        " trong tổng số " +
        String(pg.total_count || 0) +
        " môn học";
    }

    if (el.pageButtons) {
      el.pageButtons.replaceChildren();
      const pageItems = buildPageItems(page, totalPages);
      pageItems.forEach(function (item) {
        if (typeof item === "number") {
          el.pageButtons.appendChild(createPageButton(item, item === page));
        } else {
          el.pageButtons.appendChild(createEllipsis());
        }
      });
    }

    if (el.pagePrevButton) {
      el.pagePrevButton.disabled = !Boolean(pg.has_previous);
      el.pagePrevButton.classList.toggle("opacity-40", !Boolean(pg.has_previous));
      el.pagePrevButton.classList.toggle("cursor-not-allowed", !Boolean(pg.has_previous));
    }
    if (el.pageNextButton) {
      el.pageNextButton.disabled = !Boolean(pg.has_next);
      el.pageNextButton.classList.toggle("opacity-40", !Boolean(pg.has_next));
      el.pageNextButton.classList.toggle("cursor-not-allowed", !Boolean(pg.has_next));
    }
  }

  async function fetchDashboard() {
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    state.requestId += 1;
    const requestId = state.requestId;

    setBusy(true);
    try {
      const response = await fetch(buildDashboardUrl(), {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
        signal: state.controller.signal,
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (requestId !== state.requestId) return;

      syncFilterOptions(payload);
      renderSummary(payload);
      renderDistribution(payload);
      renderRows(payload);
      renderPagination(payload);
    } catch (error) {
      if (error.name !== "AbortError") {
        el.tableBody.innerHTML =
          '<tr><td colspan="6" class="px-6 py-8 text-center text-sm text-[#617289] dark:text-gray-400">Không thể tải dữ liệu cảnh báo lúc này.</td></tr>';
      }
    } finally {
      if (requestId === state.requestId) {
        setBusy(false);
        releaseHydration();
      }
    }
  }

  function bindEvents() {
    [el.termFilter, el.levelFilter, el.reasonFilter, el.majorFilter].forEach(function (control) {
      if (!control) return;
      control.addEventListener("change", function () {
        state.page = 1;
        fetchDashboard();
      });
    });

    if (el.termFilter) {
      el.termFilter.addEventListener("change", syncTermFilterDropdown);
    }
    if (el.levelFilter) {
      el.levelFilter.addEventListener("change", syncLevelFilterDropdown);
    }
    if (el.reasonFilter) {
      el.reasonFilter.addEventListener("change", syncReasonFilterDropdown);
    }
    if (el.majorFilter) {
      el.majorFilter.addEventListener("change", syncMajorFilterDropdown);
    }

    if (el.termFilterTrigger && el.termFilterMenu) {
      el.termFilterTrigger.addEventListener("click", function () {
        const willOpen = el.termFilterMenu.classList.contains("hidden");
        setTermMenuOpen(willOpen);
      });

      el.termFilterMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".alert-term-option");
        if (!option || !el.termFilter) return;
        const nextValue = String(option.getAttribute("data-value") || "");
        if (String(el.termFilter.value || "") !== nextValue) {
          el.termFilter.value = nextValue;
          el.termFilter.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncTermFilterDropdown();
        }
        setTermMenuOpen(false);
      });

      document.addEventListener("click", function (event) {
        if (!el.termFilterDropdown) return;
        if (!el.termFilterDropdown.contains(event.target)) {
          setTermMenuOpen(false);
        }
      });
    }

    if (el.levelFilterTrigger && el.levelFilterMenu) {
      el.levelFilterTrigger.addEventListener("click", function () {
        const willOpen = el.levelFilterMenu.classList.contains("hidden");
        setLevelMenuOpen(willOpen);
      });

      el.levelFilterMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".alert-level-option");
        if (!option || !el.levelFilter) return;
        const nextValue = String(option.getAttribute("data-value") || "");
        if (String(el.levelFilter.value || "") !== nextValue) {
          el.levelFilter.value = nextValue;
          el.levelFilter.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncLevelFilterDropdown();
        }
        setLevelMenuOpen(false);
      });

      document.addEventListener("click", function (event) {
        if (!el.levelFilterDropdown) return;
        if (!el.levelFilterDropdown.contains(event.target)) {
          setLevelMenuOpen(false);
        }
      });
    }

    if (el.reasonFilterTrigger && el.reasonFilterMenu) {
      el.reasonFilterTrigger.addEventListener("click", function () {
        const willOpen = el.reasonFilterMenu.classList.contains("hidden");
        setReasonMenuOpen(willOpen);
      });

      el.reasonFilterMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".alert-reason-option");
        if (!option || !el.reasonFilter) return;
        const nextValue = String(option.getAttribute("data-value") || "");
        if (String(el.reasonFilter.value || "") !== nextValue) {
          el.reasonFilter.value = nextValue;
          el.reasonFilter.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncReasonFilterDropdown();
        }
        setReasonMenuOpen(false);
      });

      document.addEventListener("click", function (event) {
        if (!el.reasonFilterDropdown) return;
        if (!el.reasonFilterDropdown.contains(event.target)) {
          setReasonMenuOpen(false);
        }
      });
    }

    if (el.majorFilterTrigger && el.majorFilterMenu) {
      el.majorFilterTrigger.addEventListener("click", function () {
        const willOpen = el.majorFilterMenu.classList.contains("hidden");
        setMajorMenuOpen(willOpen);
      });

      el.majorFilterMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".alert-major-option");
        if (!option || !el.majorFilter) return;
        const nextValue = String(option.getAttribute("data-value") || "");
        if (String(el.majorFilter.value || "") !== nextValue) {
          el.majorFilter.value = nextValue;
          el.majorFilter.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncMajorFilterDropdown();
        }
        setMajorMenuOpen(false);
      });

      document.addEventListener("click", function (event) {
        if (!el.majorFilterDropdown) return;
        if (!el.majorFilterDropdown.contains(event.target)) {
          setMajorMenuOpen(false);
        }
      });
    }

    if (el.resetFilterButton) {
      el.resetFilterButton.addEventListener("click", function () {
        if (el.termFilter) el.termFilter.value = "";
        if (el.levelFilter) el.levelFilter.value = "";
        if (el.reasonFilter) el.reasonFilter.value = "";
        if (el.majorFilter) el.majorFilter.value = "";
        state.page = 1;
        fetchDashboard();
      });
    }

    if (el.pagePrevButton) {
      el.pagePrevButton.addEventListener("click", function () {
        if (!state.currentPagination.has_previous) return;
        state.page = Math.max(1, state.currentPagination.page - 1);
        fetchDashboard();
      });
    }

    if (el.pageNextButton) {
      el.pageNextButton.addEventListener("click", function () {
        if (!state.currentPagination.has_next) return;
        state.page = Math.min(state.currentPagination.total_pages, state.currentPagination.page + 1);
        fetchDashboard();
      });
    }

    if (el.pageButtons) {
      el.pageButtons.addEventListener("click", function (event) {
        const button = event.target.closest("button[data-page]");
        if (!button) return;
        const nextPage = Number(button.dataset.page || "0");
        if (!Number.isFinite(nextPage) || nextPage <= 0) return;
        if (nextPage === state.currentPagination.page) return;
        state.page = nextPage;
        fetchDashboard();
      });
    }
  }

  bindEvents();
  syncTermFilterDropdown();
  syncLevelFilterDropdown();
  syncReasonFilterDropdown();
  syncMajorFilterDropdown();
  fetchDashboard();
});
