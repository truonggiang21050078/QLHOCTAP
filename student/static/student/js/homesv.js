document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.homeDashboardApi || "";

  const el = {
    studentName: document.getElementById("homeStudentName"),
    studentCode: document.getElementById("homeStudentCode"),
    welcomeTitle: document.getElementById("homeWelcomeTitle"),
    semesterBadge: document.getElementById("homeSemesterBadge"),
    academicYearText: document.getElementById("homeAcademicYearText"),
    warningWrapper: document.getElementById("homeWarningWrapper"),
    warningPanel: document.getElementById("homeWarningPanel"),
    warningIcon: document.getElementById("homeWarningIcon"),
    warningTitle: document.getElementById("homeWarningTitle"),
    warningMessage: document.getElementById("homeWarningMessage"),
    earnedCreditsText: document.getElementById("homeEarnedCreditsText"),
    earnedDelta: document.getElementById("homeEarnedDelta"),
    earnedProgressBar: document.getElementById("homeEarnedProgressBar"),
    progressCircle: document.getElementById("homeProgressCircle"),
    progressPercentText: document.getElementById("homeProgressPercentText"),
    estimatedGraduation: document.getElementById("homeEstimatedGraduation"),
    gpaText: document.getElementById("homeGpaText"),
    gpaDelta: document.getElementById("homeGpaDelta"),
    gpaTrendNotice: document.getElementById("homeGpaTrendNotice"),
    rankBadge: document.getElementById("homeRankBadge"),
    rankBadgeValue: document.getElementById("homeRankBadgeValue"),
    currentCoursesBody: document.getElementById("homeCurrentCoursesBody"),
    currentCoursesRangeLabel: document.getElementById("homeCurrentCoursesRangeLabel"),
    currentCoursesPrevButton: document.getElementById("homeCurrentCoursesPrevButton"),
    currentCoursesNextButton: document.getElementById("homeCurrentCoursesNextButton"),
    currentCoursesPageButtons: document.getElementById("homeCurrentCoursesPageButtons"),
    goalTermBadge: document.getElementById("homeGoalTermBadge"),
    creditBadge: document.getElementById("creditBadge"),
    creditSliderWrap: document.getElementById("creditSliderWrap"),
    creditSlider: document.getElementById("creditSlider"),
    creditTick0: document.getElementById("creditTick0"),
    creditTick1: document.getElementById("creditTick1"),
    creditTick2: document.getElementById("creditTick2"),
    creditTick3: document.getElementById("creditTick3"),
    creditTick4: document.getElementById("creditTick4"),
    creditProgressText: document.getElementById("creditProgressText"),
    creditProgress: document.getElementById("creditProgress"),
    goalTip: document.getElementById("homeGoalTip"),
  };

  const state = {
    payload: null,
    busy: false,
    currentCoursesRows: [],
    currentCoursesPage: 1,
    currentCoursesPageSize: 10,
  };

  function parseInitialPayload() {
    const node = document.getElementById("homeInitialPayload");
    if (!node || !node.textContent) return null;
    try {
      return JSON.parse(node.textContent);
    } catch (_error) {
      return null;
    }
  }

  function readJsonSafe(response) {
    return response.json().catch(function () {
      return {};
    });
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function renderProfile(payload) {
    const profile = (payload && payload.profile) || {};
    const term = (payload && payload.term) || {};

    if (el.studentName) el.studentName.textContent = String(profile.full_name || "Sinh viên");
    if (el.studentCode) el.studentCode.textContent = `MSSV: ${String(profile.student_code || "--")}`;
    if (el.welcomeTitle) el.welcomeTitle.textContent = `Chào mừng trở lại, ${String(profile.full_name || "Sinh viên")}!`;
    if (el.semesterBadge) el.semesterBadge.textContent = String(term.label || "Học kỳ hiện tại");
    if (el.goalTermBadge) el.goalTermBadge.textContent = String(term.label || "Học kỳ hiện tại");
    if (el.academicYearText) el.academicYearText.textContent = String(term.academic_year_label || "Năm học: --");
  }

  function applyWarningTone(tone) {
    if (!el.warningPanel || !el.warningIcon || !el.warningTitle || !el.warningMessage) return;

    if (tone === "safe") {
      el.warningPanel.className =
        "flex flex-1 flex-col items-start justify-between gap-4 rounded-xl border p-5 @[480px]:flex-row @[480px]:items-center border-emerald-200 bg-emerald-50 dark:bg-emerald-900/20 dark:border-emerald-900/50";
      el.warningIcon.className = "p-2 rounded-lg bg-emerald-100 dark:bg-emerald-800 text-emerald-600 dark:text-emerald-300";
      el.warningTitle.className = "text-base font-bold leading-tight text-emerald-800 dark:text-emerald-200";
      el.warningMessage.className = "text-sm font-normal leading-normal text-emerald-700 dark:text-emerald-300";
      el.warningIcon.innerHTML = '<span class="material-symbols-outlined">check_circle</span>';
      return;
    }

    if (tone === "watch") {
      el.warningPanel.className =
        "flex flex-1 flex-col items-start justify-between gap-4 rounded-xl border p-5 @[480px]:flex-row @[480px]:items-center border-amber-200 bg-amber-50 dark:bg-amber-900/20 dark:border-amber-900/50";
      el.warningIcon.className = "p-2 rounded-lg bg-amber-100 dark:bg-amber-800 text-amber-600 dark:text-amber-300";
      el.warningTitle.className = "text-base font-bold leading-tight text-amber-800 dark:text-amber-200";
      el.warningMessage.className = "text-sm font-normal leading-normal text-amber-700 dark:text-amber-300";
      el.warningIcon.innerHTML = '<span class="material-symbols-outlined">warning</span>';
      return;
    }

    el.warningPanel.className =
      "flex flex-1 flex-col items-start justify-between gap-4 rounded-xl border p-5 @[480px]:flex-row @[480px]:items-center border-red-200 bg-red-50 dark:bg-red-900/20 dark:border-red-900/50";
    el.warningIcon.className = "p-2 rounded-lg bg-red-100 dark:bg-red-800 text-red-600 dark:text-red-300";
    el.warningTitle.className = "text-base font-bold leading-tight text-red-800 dark:text-red-200";
    el.warningMessage.className = "text-sm font-normal leading-normal text-red-700 dark:text-red-300";
    el.warningIcon.innerHTML = '<span class="material-symbols-outlined">warning</span>';
  }

  function renderWarning(payload) {
    const warning = (payload && payload.warning) || {};
    const hasAlert = Boolean(warning.has_alert);
    if (el.warningWrapper) {
      el.warningWrapper.classList.toggle("hidden", !hasAlert);
    }
    if (!hasAlert) return;
    applyWarningTone(String(warning.tone || "danger"));
    if (el.warningTitle) el.warningTitle.textContent = String(warning.title || "Không có cảnh báo");
    if (el.warningMessage) el.warningMessage.textContent = String(warning.message || "");
  }

  function renderStats(payload) {
    const stats = (payload && payload.stats) || {};
    const progressPercent = Math.max(0, Math.min(Number(stats.progress_percent || 0), 100));

    if (el.earnedCreditsText) {
      el.earnedCreditsText.textContent = `${Number(stats.earned_credits || 0)} / ${Number(stats.required_credits || 0)}`;
    }
    if (el.earnedDelta) {
      el.earnedDelta.textContent = String(stats.earned_delta_text || "+0 tín chỉ");
    }
    if (el.earnedProgressBar) {
      el.earnedProgressBar.style.width = `${progressPercent.toFixed(1)}%`;
    }
    if (el.progressCircle) {
      el.progressCircle.setAttribute("stroke-dasharray", `${progressPercent.toFixed(1)}, 100`);
    }
    if (el.progressPercentText) {
      el.progressPercentText.textContent = `${progressPercent.toFixed(1)}%`;
    }
    if (el.estimatedGraduation) {
      el.estimatedGraduation.textContent = String(stats.estimated_graduation || "--/----");
    }
    if (el.gpaText) {
      el.gpaText.textContent = `${Number(stats.gpa || 0).toFixed(2)} / 4.0`;
    }
    if (el.gpaDelta) {
      el.gpaDelta.textContent = "";
      el.gpaDelta.classList.add("hidden");
    }
    if (el.gpaTrendNotice) {
      const showNotice = Boolean(stats.gpa_decline_two_terms);
      el.gpaTrendNotice.textContent = String(stats.gpa_trend_notice || "Học tập giảm liên tiếp, cần chú ý");
      el.gpaTrendNotice.classList.toggle("hidden", !showNotice);
    }
    if (el.rankBadgeValue) {
      el.rankBadgeValue.textContent = String(stats.rank_label || "--");
    } else if (el.rankBadge) {
      el.rankBadge.textContent = `Xếp loại: ${String(stats.rank_label || "--")}`;
    }
  }

  function rowHtml(item) {
    return (
      '<tr class="hover:bg-gray-50 dark:hover:bg-[#212a36] transition-colors">' +
      '<td class="px-6 py-4 text-sm font-semibold">' +
      escapeHtml(item.subject_code || "") +
      "</td>" +
      '<td class="px-6 py-4">' +
      '<p class="font-bold text-sm">' +
      escapeHtml(item.subject_name || "") +
      "</p>" +
      "</td>" +
      '<td class="px-6 py-4 text-sm font-medium text-center">' +
      escapeHtml(item.credits || 0) +
      "</td>" +
      '<td class="px-6 py-4 text-sm text-center">' +
      '<span class="inline-flex items-center justify-center px-2 py-1 rounded text-xs font-bold ' +
      escapeHtml(item.status_class || "bg-blue-100 text-blue-700") +
      '">' +
      escapeHtml(item.status_label || "Đang học") +
      "</span></td>" +
      "</tr>"
    );
  }

  function createCurrentCoursesPageButton(page, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.page = String(page);
    button.className = isActive
      ? "w-8 h-8 flex items-center justify-center rounded border-none bg-primary text-white text-[10px] font-black"
      : "w-8 h-8 flex items-center justify-center rounded border border-slate-200 bg-white text-[10px] font-bold text-slate-600 hover:bg-slate-50";
    button.textContent = String(page);
    return button;
  }

  function createCurrentCoursesEllipsis() {
    const span = document.createElement("span");
    span.className = "w-8 h-8 inline-flex items-center justify-center text-slate-400 text-xs font-bold";
    span.textContent = "...";
    return span;
  }

  function buildCurrentCoursesPageItems(currentPage, totalPages) {
    if (totalPages <= 5) {
      return Array.from({ length: totalPages }, function (_item, index) {
        return index + 1;
      });
    }
    const items = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) items.push("ellipsis-start");
    for (let page = start; page <= end; page += 1) items.push(page);
    if (end < totalPages - 1) items.push("ellipsis-end");
    items.push(totalPages);
    return items;
  }

  function renderCurrentCoursesPagination(totalItems, startIndex, endIndex, totalPages) {
    if (el.currentCoursesRangeLabel) {
      el.currentCoursesRangeLabel.textContent =
        "Hiển thị " + startIndex + " - " + endIndex + " trong tổng số " + totalItems + " môn học";
    }

    if (el.currentCoursesPrevButton) {
      const hasPrev = state.currentCoursesPage > 1;
      el.currentCoursesPrevButton.disabled = !hasPrev;
      el.currentCoursesPrevButton.classList.toggle("opacity-40", !hasPrev);
      el.currentCoursesPrevButton.classList.toggle("cursor-not-allowed", !hasPrev);
    }
    if (el.currentCoursesNextButton) {
      const hasNext = state.currentCoursesPage < totalPages;
      el.currentCoursesNextButton.disabled = !hasNext;
      el.currentCoursesNextButton.classList.toggle("opacity-40", !hasNext);
      el.currentCoursesNextButton.classList.toggle("cursor-not-allowed", !hasNext);
    }

    if (!el.currentCoursesPageButtons) return;
    el.currentCoursesPageButtons.replaceChildren();
    const pageItems = buildCurrentCoursesPageItems(state.currentCoursesPage, totalPages);
    pageItems.forEach(function (item) {
      if (typeof item === "number") {
        el.currentCoursesPageButtons.appendChild(
          createCurrentCoursesPageButton(item, item === state.currentCoursesPage)
        );
      } else {
        el.currentCoursesPageButtons.appendChild(createCurrentCoursesEllipsis());
      }
    });
  }

  function renderCurrentCoursesFromState() {
    if (!el.currentCoursesBody) return;
    const rows = Array.isArray(state.currentCoursesRows) ? state.currentCoursesRows : [];
    if (!rows.length) {
      el.currentCoursesBody.innerHTML =
        '<tr><td colspan="4" class="px-6 py-6 text-sm text-[#617289]">Chưa có dữ liệu môn học hiện tại.</td></tr>';
      renderCurrentCoursesPagination(0, 0, 0, 1);
      return;
    }

    const totalItems = rows.length;
    const totalPages = Math.max(1, Math.ceil(totalItems / state.currentCoursesPageSize));
    state.currentCoursesPage = Math.min(Math.max(1, state.currentCoursesPage), totalPages);

    const start = (state.currentCoursesPage - 1) * state.currentCoursesPageSize;
    const endExclusive = Math.min(start + state.currentCoursesPageSize, totalItems);
    const visibleRows = rows.slice(start, endExclusive);

    el.currentCoursesBody.innerHTML = visibleRows.map(rowHtml).join("");
    renderCurrentCoursesPagination(totalItems, start + 1, endExclusive, totalPages);
  }

  function renderCurrentCourses(payload) {
    const rows = Array.isArray(payload && payload.current_courses) ? payload.current_courses : [];
    state.currentCoursesRows = rows;
    renderCurrentCoursesFromState();
  }

  function renderGoal(payload) {
    const goal = (payload && payload.credit_goal) || {};
    const maxCredits = Math.max(1, Number(goal.max_credits || 30));
    const currentCredits = Math.max(
      0,
      Number(goal.current_credits || goal.projected_credits || goal.slider_credits || goal.recommended_credits || 0)
    );
    const projectedScaleMax = Math.max(
      1,
      Math.min(maxCredits, Number(goal.projected_scale_max || Math.min(maxCredits, Math.max(20, currentCredits))))
    );
    const displayTopCredits = Math.max(0, Math.min(currentCredits, projectedScaleMax));
    const topPercent = Math.max(0, Math.min((displayTopCredits * 100) / projectedScaleMax, 100));
    const progressPercent = Math.max(0, Math.min((currentCredits * 100) / maxCredits, 100));

    function buildFriendlyTicks(maxValue) {
      const safeMax = Math.max(0, Math.round(maxValue || 0));
      if (safeMax <= 0) return [0, 0, 0, 0, 0];
      // Trường hợp phổ biến: max trong khoảng 15-20 (ví dụ 19) => 0-5-10-15-max
      if (safeMax >= 15 && safeMax <= 20) {
        return [0, 5, 10, 15, safeMax];
      }
      // Mặc định: chia 4 đoạn, làm tròn số nguyên để tránh mốc thập phân.
      const q1 = Math.round(safeMax * 0.25);
      const q2 = Math.round(safeMax * 0.5);
      const q3 = Math.round(safeMax * 0.75);
      return [0, q1, q2, q3, safeMax];
    }

    if (el.creditBadge) {
      el.creditBadge.textContent = `${currentCredits} tín chỉ`;
      if (el.creditSliderWrap && el.creditSliderWrap.clientWidth > 0) {
        const wrapWidth = el.creditSliderWrap.clientWidth;
        const badgeHalf = Math.max((el.creditBadge.offsetWidth || 88) / 2, 24);
        const rawPx = (topPercent / 100) * wrapWidth;
        const clampedPx = Math.max(badgeHalf, Math.min(rawPx, wrapWidth - badgeHalf));
        el.creditBadge.style.left = `${clampedPx}px`;
      } else {
        el.creditBadge.style.left = `${topPercent.toFixed(1)}%`;
      }
    }
    if (el.creditSlider) {
      el.creditSlider.max = String(projectedScaleMax);
      el.creditSlider.value = String(displayTopCredits);
    }
    const friendlyTicks = buildFriendlyTicks(projectedScaleMax);
    if (el.creditTick0) el.creditTick0.textContent = String(friendlyTicks[0]);
    if (el.creditTick1) el.creditTick1.textContent = String(friendlyTicks[1]);
    if (el.creditTick2) el.creditTick2.textContent = String(friendlyTicks[2]);
    if (el.creditTick3) el.creditTick3.textContent = String(friendlyTicks[3]);
    if (el.creditTick4) el.creditTick4.textContent = String(friendlyTicks[4]);
    if (el.creditProgressText) el.creditProgressText.textContent = `${Math.round(currentCredits)}/${maxCredits}`;
    if (el.creditProgress) el.creditProgress.style.width = `${progressPercent.toFixed(1)}%`;
    if (el.goalTip) {
      el.goalTip.innerHTML = `Bạn có thể đăng ký thêm tối đa <b>${Number(goal.available_to_add || 0)} tín chỉ</b>.`;
    }
  }

  function renderAll(payload) {
    state.payload = payload || {};
    requestAnimationFrame(function () {
      renderProfile(state.payload);
      renderWarning(state.payload);
      renderStats(state.payload);
      renderCurrentCourses(state.payload);
      renderGoal(state.payload);
    });
  }

  async function loadDashboard() {
    if (!dashboardApi || state.busy) return;
    state.busy = true;
    try {
      const response = await fetch(dashboardApi, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải dữ liệu trang chủ.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải dữ liệu trang chủ.");
    } finally {
      state.busy = false;
    }
  }

  function bindCurrentCoursesPaginationEvents() {
    if (el.currentCoursesPrevButton) {
      el.currentCoursesPrevButton.addEventListener("click", function () {
        if (state.currentCoursesPage <= 1) return;
        state.currentCoursesPage -= 1;
        renderCurrentCoursesFromState();
      });
    }
    if (el.currentCoursesNextButton) {
      el.currentCoursesNextButton.addEventListener("click", function () {
        const totalItems = Array.isArray(state.currentCoursesRows) ? state.currentCoursesRows.length : 0;
        const totalPages = Math.max(1, Math.ceil(totalItems / state.currentCoursesPageSize));
        if (state.currentCoursesPage >= totalPages) return;
        state.currentCoursesPage += 1;
        renderCurrentCoursesFromState();
      });
    }
    if (el.currentCoursesPageButtons) {
      el.currentCoursesPageButtons.addEventListener("click", function (event) {
        const button = event.target.closest("button[data-page]");
        if (!button) return;
        const nextPage = Number(button.dataset.page || "0");
        if (!Number.isFinite(nextPage) || nextPage <= 0) return;
        if (nextPage === state.currentCoursesPage) return;
        state.currentCoursesPage = nextPage;
        renderCurrentCoursesFromState();
      });
    }
  }

  bindCurrentCoursesPaginationEvents();
  const initialPayload = parseInitialPayload();
  if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }
});
