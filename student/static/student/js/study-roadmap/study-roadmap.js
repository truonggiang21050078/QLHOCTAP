document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.studyRoadmapDashboardApi || "";
  const subjectRegistrationAddApi = body.dataset.subjectRegistrationAddApi || "";

  const el = {
    studentName: document.getElementById("roadmapStudentName"),
    studentCode: document.getElementById("roadmapStudentCode"),
    termLabel: document.getElementById("roadmapTermLabel"),
    creditBadge: document.getElementById("creditBadge"),
    creditSlider: document.getElementById("creditSlider"),
    sliderTick0: document.getElementById("roadmapSliderTick0"),
    sliderTick1: document.getElementById("roadmapSliderTick1"),
    sliderTick2: document.getElementById("roadmapSliderTick2"),
    sliderTick3: document.getElementById("roadmapSliderTick3"),
    sliderTick4: document.getElementById("roadmapSliderTick4"),
    creditProgressText: document.getElementById("creditProgressText"),
    creditProgress: document.getElementById("creditProgress"),
    tipText: document.getElementById("roadmapTipText"),
    completionPercent: document.getElementById("roadmapCompletionPercent"),
    completionBar: document.getElementById("roadmapCompletionBar"),
    completionCredits: document.getElementById("roadmapCompletionCredits"),
    remainingYears: document.getElementById("roadmapRemainingYears"),
    recommendationTitle: document.getElementById("roadmapRecommendationTitle"),
    recommendationYear: document.getElementById("roadmapRecommendationYear"),
    recommendedCourses: document.getElementById("roadmapRecommendedCourses"),
  };

  const state = {
    payload: null,
    busy: false,
    adding: false,
    groupExpandedMap: {},
    restoredScrollTop: null,
  };
  const scrollStorageKey = "student-study-roadmap-scroll-v1";
  const currentPath = window.location.pathname;
  const scrollContainer =
    document.getElementById("mainContent") ||
    document.querySelector("main.flex-1.min-w-0.overflow-y-auto") ||
    document.querySelector("main");

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  function getScrollTop() {
    if (!scrollContainer) return 0;
    return Number(scrollContainer.scrollTop || 0);
  }

  function applyScrollTop(nextTop) {
    if (!scrollContainer) return;
    const safeTop = Number.isFinite(nextTop) && nextTop >= 0 ? nextTop : 0;
    scrollContainer.scrollTop = safeTop;
  }

  function saveScrollPosition() {
    try {
      window.sessionStorage.setItem(
        scrollStorageKey,
        JSON.stringify({
          path: currentPath,
          top: getScrollTop(),
        }),
      );
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let raw = "";
    try {
      raw = window.sessionStorage.getItem(scrollStorageKey) || "";
    } catch (_error) {
      raw = "";
    }
    if (!raw) return;
    let parsed = null;
    try {
      parsed = JSON.parse(raw);
    } catch (_error) {
      parsed = null;
    }
    if (!parsed || String(parsed.path || "") !== currentPath) return;
    const top = Number(parsed.top);
    if (!Number.isFinite(top) || top < 0) return;
    state.restoredScrollTop = top;
    applyScrollTop(top);
    window.requestAnimationFrame(function () {
      applyScrollTop(top);
      window.requestAnimationFrame(function () {
        applyScrollTop(top);
      });
    });
  }
  const roadmapGroupOrder = ["retake", "mandatory", "elective"];
  const roadmapGroupMeta = {
    retake: {
      label: "Học lại",
      description: "Môn còn nợ từ các học kỳ trước hoặc đã học nhưng chưa đạt.",
      badge_class: "bg-rose-100 text-rose-700",
    },
    mandatory: {
      label: "Bắt buộc",
      description: "Môn bắt buộc của học kỳ hiện tại theo CTĐT.",
      badge_class: "bg-blue-100 text-blue-700",
    },
    elective: {
      label: "Tự chọn",
      description: "Môn tự chọn phù hợp trong học kỳ hiện tại.",
      badge_class: "bg-emerald-100 text-emerald-700",
    },
  };

  function getCsrfToken() {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.startsWith("csrftoken=")) {
        return decodeURIComponent(cookie.slice("csrftoken=".length));
      }
    }
    return "";
  }

  function parseInitialPayload() {
    const node = document.getElementById("studyRoadmapInitialPayload");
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
    if (el.studentName) {
      el.studentName.textContent = String(profile.full_name || "Sinh viên");
    }
    if (el.studentCode) {
      el.studentCode.textContent = "MSSV: " + String(profile.student_code || "--");
    }
  }

  function positionCreditBadge(maxCredits, registeredCredits) {
    if (!el.creditBadge || !el.creditSlider) return;
    const badgeContainer = el.creditBadge.offsetParent;
    if (!badgeContainer) return;

    const sliderRect = el.creditSlider.getBoundingClientRect();
    const containerRect = badgeContainer.getBoundingClientRect();
    const sliderWidth = Number(sliderRect.width || 0);
    const containerWidth = Number(badgeContainer.clientWidth || 0);
    if (sliderWidth <= 0 || containerWidth <= 0) return;

    const safeMaxCredits = Math.max(Number(maxCredits || 0), 1);
    const safeRegisteredCredits = Math.max(0, Math.min(Number(registeredCredits || 0), safeMaxCredits));
    const ratio = Math.max(0, Math.min(safeRegisteredCredits / safeMaxCredits, 1));

    const trackStartPx = Number(sliderRect.left - containerRect.left || 0);
    const rawCenterPx = trackStartPx + ratio * sliderWidth;
    const badgeHalf = Number(el.creditBadge.offsetWidth || 0) / 2;

    let clampedCenterPx = rawCenterPx;
    if (badgeHalf > 0) {
      const minCenterPx = badgeHalf;
      const maxCenterPx = containerWidth - badgeHalf;
      if (maxCenterPx < minCenterPx) {
        clampedCenterPx = containerWidth / 2;
      } else {
        clampedCenterPx = Math.max(minCenterPx, Math.min(rawCenterPx, maxCenterPx));
      }
    }

    el.creditBadge.style.left = `${clampedCenterPx}px`;
  }

  function renderSummary(payload) {
    const summary = (payload && payload.summary) || {};
    const term = (payload && payload.term) || {};

    const maxCredits = Math.max(Number(summary.max_credits || 20), 1);
    const registeredCreditsRaw = Number(summary.registered_credits || summary.slider_credits || 0);
    const registeredCredits = Math.max(0, Math.min(registeredCreditsRaw, maxCredits));
    const projectedScaleMax = Math.max(
      1,
      Math.min(maxCredits, Number(summary.projected_scale_max || Math.min(maxCredits, Math.max(20, registeredCredits))))
    );
    const displayTopCredits = Math.max(0, Math.min(registeredCredits, projectedScaleMax));
    const progressPercent = Math.max(0, Math.min(Number(summary.progress_percent || 0), 100));

    function buildFriendlyTicks(maxValue) {
      const safeMax = Math.max(0, Math.round(maxValue || 0));
      if (safeMax <= 0) return [0, 0, 0, 0, 0];
      if (safeMax >= 15 && safeMax <= 20) {
        return [0, 5, 10, 15, safeMax];
      }
      const q1 = Math.round(safeMax * 0.25);
      const q2 = Math.round(safeMax * 0.5);
      const q3 = Math.round(safeMax * 0.75);
      return [0, q1, q2, q3, safeMax];
    }

    if (el.termLabel) {
      el.termLabel.textContent = String(term.credit_goal_label || term.label || "Học kỳ hiện tại");
    }

    if (el.creditBadge) {
      el.creditBadge.textContent = `${registeredCredits} tín chỉ`;
    }

    if (el.creditSlider) {
      el.creditSlider.min = "0";
      el.creditSlider.max = String(projectedScaleMax);
      el.creditSlider.value = String(displayTopCredits);
    }

    const tickValues = buildFriendlyTicks(projectedScaleMax);
    if (el.sliderTick0) el.sliderTick0.textContent = String(tickValues[0]);
    if (el.sliderTick1) el.sliderTick1.textContent = String(tickValues[1]);
    if (el.sliderTick2) el.sliderTick2.textContent = String(tickValues[2]);
    if (el.sliderTick3) el.sliderTick3.textContent = String(tickValues[3]);
    if (el.sliderTick4) el.sliderTick4.textContent = String(tickValues[4]);

    if (el.creditProgressText) {
      el.creditProgressText.textContent = `${Math.round(registeredCredits)}/${maxCredits}`;
    }

    if (el.creditProgress) {
      const sliderPercent = Math.max(0, Math.min((registeredCredits * 100) / maxCredits, 100));
      el.creditProgress.style.width = `${sliderPercent.toFixed(1)}%`;
    }

    if (el.tipText) {
      const available = Number(summary.available_to_add || 0);
      el.tipText.innerHTML = `Bạn có thể đăng ký thêm tối đa <b>${available} tín chỉ</b>.`;
    }

    window.requestAnimationFrame(function () {
      positionCreditBadge(projectedScaleMax, displayTopCredits);
    });

    if (el.completionPercent) {
      el.completionPercent.textContent = `${progressPercent.toFixed(1)}%`;
    }

    if (el.completionBar) {
      el.completionBar.style.width = `${progressPercent.toFixed(1)}%`;
    }

    if (el.completionCredits) {
      const totalProgramCredits = Number(summary.total_program_credits || summary.required_credits || 0);
      el.completionCredits.textContent = `${Number(summary.completed_credits || 0)}/${totalProgramCredits}`;
    }

    if (el.remainingYears) {
      el.remainingYears.textContent = String(summary.remaining_years_text || "0 năm");
    }

    if (el.recommendationTitle) {
      if (term.academic_year && Number(term.semester || 0) > 0) {
        el.recommendationTitle.textContent = `Môn học đề xuất - Học kỳ ${Number(term.semester)}`;
      } else {
        el.recommendationTitle.textContent = "Môn học đề xuất";
      }
    }
    if (el.recommendationYear) {
      el.recommendationYear.textContent = term.academic_year
        ? `Năm học: ${String(term.academic_year)}`
        : "Năm học: --";
    }
  }

  function courseItemHtml(course) {
    const prerequisiteRecommendationLines = Array.isArray(course && course.prerequisite_recommendation_lines)
      ? course.prerequisite_recommendation_lines.filter(Boolean)
      : [];
    const corequisiteRecommendationLines = Array.isArray(course && course.corequisite_recommendation_lines)
      ? course.corequisite_recommendation_lines.filter(Boolean)
      : [];
    const prerequisiteWarning = prerequisiteRecommendationLines.length
      ? prerequisiteRecommendationLines
          .map(function (line) {
            return '<p class="mt-1 text-[10px] text-amber-600 dark:text-amber-300">' + escapeHtml(line) + "</p>";
          })
          .join("")
      : "";
    const corequisiteWarning = corequisiteRecommendationLines.length
      ? corequisiteRecommendationLines
          .map(function (line) {
            return '<p class="mt-1 text-[10px] text-amber-600 dark:text-amber-300">' + escapeHtml(line) + "</p>";
          })
          .join("")
      : "";

    const canAddToCart = Boolean(course && course.can_add_to_cart);
    const hasOpenSection = Boolean(course && course.has_open_section);
    const isWishlistModeCourse =
      !hasOpenSection &&
      String((course && course.registration_mode_label) || "").toLowerCase().indexOf("nguyện vọng") >= 0;
    const isWishlistAdded =
      isWishlistModeCourse &&
      !canAddToCart &&
      String((course && course.action_label) || "").toLowerCase().indexOf("đã thêm") >= 0;
    const isRegisteredState =
      String((course && course.action_label) || "").toLowerCase().indexOf("đã đăng ký") >= 0;
    const isAddedState =
      String((course && course.action_label) || "").toLowerCase().indexOf("đã thêm") >= 0;
    const isWaitingOpenRegistrationState =
      String((course && course.action_label) || "").toLowerCase().indexOf("chờ mở đăng ký") >= 0;
    const recommendationGroupKey = String((course && course.recommendation_group_key) || "").toLowerCase();
    const isRetakeSourceCourse = recommendationGroupKey === "retake";
    const isWishlistSourceCourse =
      String((course && course.registration_mode_label) || "").toLowerCase().indexOf("nguyện vọng") >= 0;
    const isWishlistOpenedCourse =
      !isWishlistSourceCourse &&
      (Number.parseInt(course && course.wishlist_registered_count, 10) || 0) > 0;
    const isWaitingOpenClass =
      !hasOpenSection &&
      String((course && course.registration_mode_label) || "").toLowerCase().indexOf("chờ mở lớp") >= 0;
    const isRetakeWishlistSource = isRetakeSourceCourse || isWishlistSourceCourse;
    const iconToneClass =
      isWaitingOpenClass
        ? "bg-slate-200 text-slate-600"
        : (isRetakeWishlistSource || isWishlistOpenedCourse)
        ? "bg-amber-100 text-amber-600"
        : "bg-primary/10 text-primary";
    const actionBadgeClass =
      isWaitingOpenClass || isWaitingOpenRegistrationState
        ? "bg-slate-200 text-slate-600"
        : (isWishlistSourceCourse || isWishlistOpenedCourse)
        ? "bg-amber-100 text-amber-700"
        : isRetakeWishlistSource && (isAddedState || isRegisteredState)
        ? "bg-amber-100 text-amber-700"
        : isWishlistAdded
        ? "bg-amber-100 text-amber-700"
        : isRegisteredState
          ? "bg-emerald-100 text-emerald-700"
        : String(course.action_badge_class || "bg-primary text-white");
    const openingStatusBadgeClass = isWaitingOpenClass
      ? "bg-slate-200 text-slate-600"
      : (isRetakeWishlistSource || isWishlistOpenedCourse)
      ? "bg-amber-100 text-amber-700"
      : String(course.opening_status_badge_class || "bg-slate-200 text-slate-600");
    const preferredSectionId = Number.parseInt(course && course.preferred_section_id, 10) || 0;
    const subjectId = Number.parseInt(course && course.subject_id, 10) || 0;
    const wishlistRegisteredCount = Number.parseInt(course && course.wishlist_registered_count, 10) || 0;
    const showHighDemandHint = Boolean(course && course.show_high_demand_hint);
    const shouldShowWishlistCount = !isWaitingOpenClass || wishlistRegisteredCount > 0;
    const wishlistInfo = hasOpenSection
      ? ""
      : [
          shouldShowWishlistCount
            ? [
                '<p class="text-[11px] text-[#617289] dark:text-[#97a5b6]">',
                escapeHtml(String(wishlistRegisteredCount)),
                " sinh viên",
                "</p>",
              ].join("")
            : "",
          showHighDemandHint
            ? '<p class="text-[10px] text-emerald-600 dark:text-emerald-300 font-semibold">' +
              escapeHtml(course.high_demand_hint_text || "Môn này có nhiều nhu cầu → khả năng mở cao") +
              "</p>"
            : "",
        ].join("");

    const actionControlSizeClass =
      isWaitingOpenClass || isWaitingOpenRegistrationState || isRegisteredState || isAddedState
        ? "px-3 min-w-[110px]"
        : "w-10";
    let actionControl = [
      '<span class="inline-flex items-center justify-center h-8 rounded-lg text-xs font-bold whitespace-nowrap ',
      actionControlSizeClass,
      " ",
      escapeHtml(actionBadgeClass),
      '">',
      (isRegisteredState
        ? "Đã đăng ký"
        : isAddedState
        ? "Đã đăng ký"
        : isWaitingOpenClass || isWaitingOpenRegistrationState
        ? escapeHtml(course.action_label || "Chờ mở đăng ký")
        : escapeHtml(course.action_label || "Thêm")),
      "</span>",
    ].join("");
    if (canAddToCart && preferredSectionId > 0) {
      actionControl = [
        '<button type="button" data-roadmap-add-section-id="',
        escapeHtml(preferredSectionId),
        '" class="inline-flex items-center justify-center h-8 px-3 min-w-[110px] rounded-lg text-xs font-bold ',
        escapeHtml(course.action_badge_class || "bg-primary text-white"),
        ' hover:opacity-90 transition-opacity">',
        "Đăng ký",
        "</button>",
      ].join("");
    } else if (canAddToCart && subjectId > 0) {
      actionControl = [
        '<button type="button" data-roadmap-add-subject-id="',
        escapeHtml(subjectId),
        '" class="inline-flex items-center justify-center h-8 px-3 min-w-[110px] rounded-lg text-xs font-bold bg-amber-700 text-white ',
        ' hover:opacity-90 transition-opacity">',
        "Đăng ký",
        "</button>",
      ].join("");
    }

    return [
      '<div class="course-item flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 p-4 bg-white dark:bg-[#1a202c] rounded-xl border border-[#f0f2f4] dark:border-[#2d3748] hover:shadow-md transition-shadow">',
      '<div class="flex items-center gap-4">',
      '<div class="size-10 flex items-center justify-center rounded-lg ' +
        escapeHtml(iconToneClass) +
        '">',
      '<span class="material-symbols-outlined">',
      escapeHtml(course.action_icon || "lock"),
      "</span>",
      "</div>",
      '<div class="flex flex-col gap-2">',
      '<div class="flex items-center gap-3">',
      '<span class="px-2 py-0.5 text-xs font-bold rounded ',
      escapeHtml(course.knowledge_block_badge_class || "bg-slate-200 text-slate-600"),
      '">',
      escapeHtml(course.knowledge_block_label || "Môn học"),
      "</span>",
      '<span class="text-sm text-slate-300"> • </span>',
      '<span class="px-2 py-0.5 text-xs font-bold rounded ',
      escapeHtml(openingStatusBadgeClass),
      '">',
      escapeHtml(course.opening_status_label || "Chưa mở lớp"),
      "</span>",
      '<span class="text-sm text-slate-300"> • </span>',
      '<span class="text-xs font-bold text-primary uppercase">',
      escapeHtml(course.subject_code || ""),
      "</span>",
      "</div>",
      '<p class="text-sm font-bold">',
      escapeHtml(course.subject_name || ""),
      "</p>",
      '<p class="text-[11px] text-[#617289] dark:text-[#97a5b6]">',
      escapeHtml(course.registration_mode_label || ""),
      "</p>",
      prerequisiteWarning,
      corequisiteWarning,
      wishlistInfo,
      "</div>",
      "</div>",
      '<div class="flex items-center justify-between sm:justify-end gap-4 sm:gap-8 w-full sm:w-auto">',
      '<div class="flex flex-col items-end">',
      '<p class="text-xs text-[#617289]">Số tín chỉ</p>',
      '<p class="text-sm font-bold">',
      escapeHtml(course.credits || 0),
      "</p>",
      "</div>",
      '<div class="sm:w-32 flex items-center justify-center">',
      actionControl,
      "</div>",
      "</div>",
      "</div>",
    ].join("");
  }

  function normalizeRecommendedGroups(payload) {
    const providedGroups = Array.isArray(payload && payload.recommended_groups)
      ? payload.recommended_groups
      : [];
    const providedMap = {};
    providedGroups.forEach(function (group) {
      const key = String((group && group.key) || "").trim();
      if (key) {
        providedMap[key] = group;
      }
    });

    if (providedGroups.length) {
      const orderedProvidedGroupKeys = roadmapGroupOrder.filter(function (groupKey) {
        return Object.prototype.hasOwnProperty.call(providedMap, groupKey);
      });
      return orderedProvidedGroupKeys.map(function (groupKey) {
        const provided = providedMap[groupKey] || {};
        const fallback = roadmapGroupMeta[groupKey] || {};
        return {
          key: groupKey,
          label: String(provided.label || fallback.label || groupKey),
          description: String(provided.description || fallback.description || ""),
          badge_class: String(provided.badge_class || fallback.badge_class || "bg-slate-100 text-slate-700"),
          courses: Array.isArray(provided.courses) ? provided.courses : [],
        };
      });
    }

    const flatRows = Array.isArray(payload && payload.recommended_courses)
      ? payload.recommended_courses
      : [];
    const flatMap = { retake: [], mandatory: [], elective: [] };
    flatRows.forEach(function (row) {
      const groupKey = String((row && row.recommendation_group_key) || "").trim();
      if (flatMap[groupKey]) {
        flatMap[groupKey].push(row);
      }
    });

    return roadmapGroupOrder.map(function (groupKey) {
      const fallback = roadmapGroupMeta[groupKey] || {};
      return {
        key: groupKey,
        label: String(fallback.label || groupKey),
        description: String(fallback.description || ""),
        badge_class: String(fallback.badge_class || "bg-slate-100 text-slate-700"),
        courses: flatMap[groupKey] || [],
      };
    });
  }

  function isRecommendationGroupExpanded(groupKey) {
    const key = String(groupKey || "").trim();
    if (!key) return true;
    if (!Object.prototype.hasOwnProperty.call(state.groupExpandedMap, key)) {
      return true;
    }
    return Boolean(state.groupExpandedMap[key]);
  }

  function setRecommendationGroupExpanded(groupKey, expanded) {
    const key = String(groupKey || "").trim();
    if (!key || !el.recommendedCourses) {
      return;
    }
    const normalizedExpanded = Boolean(expanded);
    state.groupExpandedMap[key] = normalizedExpanded;

    const toggleButton = el.recommendedCourses.querySelector('[data-roadmap-group-toggle="' + key + '"]');
    if (toggleButton) {
      toggleButton.setAttribute("aria-expanded", normalizedExpanded ? "true" : "false");
    }

    const iconNode = el.recommendedCourses.querySelector('[data-roadmap-group-icon="' + key + '"]');
    if (iconNode) {
      iconNode.textContent = normalizedExpanded ? "expand_more" : "chevron_right";
    }

    const contentNode = el.recommendedCourses.querySelector('[data-roadmap-group-content="' + key + '"]');
    if (contentNode) {
      contentNode.classList.toggle("hidden", !normalizedExpanded);
    }
  }

  function toggleRecommendationGroup(groupKey) {
    const key = String(groupKey || "").trim();
    if (!key) {
      return;
    }
    const nextExpanded = !isRecommendationGroupExpanded(key);
    setRecommendationGroupExpanded(key, nextExpanded);
  }

  function recommendationGroupSectionHtml(group) {
    const courses = Array.isArray(group && group.courses) ? group.courses : [];
    const groupKey = String((group && group.key) || "");
    const expanded = isRecommendationGroupExpanded(groupKey);
    const emptyTextByGroup = {
      retake: "Hiện không có môn cần học lại.",
      mandatory: "Hiện không có môn bắt buộc phù hợp trong học kỳ này.",
      elective: "Hiện không có môn tự chọn phù hợp trong học kỳ này.",
    };
    const emptyText = emptyTextByGroup[groupKey] || "Không có môn học phù hợp.";
    const coursesHtml = courses.length
      ? courses.map(courseItemHtml).join("")
      : '<div class="p-4 bg-white dark:bg-[#1a202c] rounded-xl border border-[#f0f2f4] dark:border-[#2d3748] text-sm text-[#617289]">' +
        escapeHtml(emptyText) +
      "</div>";
    const groupContentClass = expanded ? "grid gap-3" : "grid gap-3 hidden";
    const safeGroupKey = escapeHtml(groupKey);

    return [
      '<section class="space-y-3">',
      '<button type="button" data-roadmap-group-toggle="',
      safeGroupKey,
      '" aria-expanded="',
      expanded ? "true" : "false",
      '" class="w-full flex flex-wrap items-center justify-between gap-2 text-left rounded-lg px-1 py-1 hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors">',
      '<div class="flex items-center gap-2">',
      '<span class="inline-flex items-center rounded px-2 py-0.5 text-xs font-bold ',
      escapeHtml(group.badge_class || "bg-slate-100 text-slate-700"),
      '">',
      escapeHtml(group.label || "Nhóm môn học"),
      "</span>",
      '<span class="text-xs text-[#617289] dark:text-[#97a5b6]">',
      escapeHtml(String(courses.length)),
      " môn",
      "</span>",
      "</div>",
      '<p class="text-xs text-[#617289] dark:text-[#97a5b6]">',
      escapeHtml(group.description || ""),
      "</p>",
      "</button>",
      '<div data-roadmap-group-content="',
      safeGroupKey,
      '" class="',
      groupContentClass,
      '">',
      coursesHtml,
      "</div>",
      "</section>",
    ].join("");
  }

  function renderRecommendedCourses(payload) {
    if (!el.recommendedCourses) return;
    const groups = normalizeRecommendedGroups(payload).filter(function (group) {
      const groupKey = String((group && group.key) || "").trim();
      const courseCount = Array.isArray(group && group.courses) ? group.courses.length : 0;
      if (groupKey === "retake" && courseCount <= 0) {
        return false;
      }
      return true;
    });
    el.recommendedCourses.innerHTML = groups.map(recommendationGroupSectionHtml).join("");
  }

  function renderAll(payload) {
    state.payload = payload || {};
    requestAnimationFrame(function () {
      renderProfile(state.payload);
      renderSummary(state.payload);
      renderRecommendedCourses(state.payload);
      if (state.restoredScrollTop !== null) {
        applyScrollTop(Number(state.restoredScrollTop));
        state.restoredScrollTop = null;
      }
    });
  }

  async function loadDashboard(forceReload) {
    if (!dashboardApi || (state.busy && !forceReload)) return;
    state.busy = true;
    try {
      const response = await fetch(dashboardApi, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải dữ liệu lộ trình.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải dữ liệu lộ trình.");
    } finally {
      state.busy = false;
    }
  }

  async function addCourseToCart(options, triggerButton) {
    const normalizedSectionId = Number.parseInt(options && options.sectionId, 10) || 0;
    const normalizedSubjectId = Number.parseInt(options && options.subjectId, 10) || 0;
    if (
      !subjectRegistrationAddApi ||
      (normalizedSectionId <= 0 && normalizedSubjectId <= 0) ||
      state.adding
    ) {
      return;
    }
    state.adding = true;

    if (triggerButton) {
      triggerButton.disabled = true;
      triggerButton.classList.add("opacity-70", "cursor-wait");
    }

    try {
      const bodyData = new URLSearchParams();
      if (normalizedSectionId > 0) {
        bodyData.set("section_id", String(normalizedSectionId));
      } else {
        bodyData.set("subject_id", String(normalizedSubjectId));
      }
      const response = await fetch(subjectRegistrationAddApi, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        credentials: "same-origin",
        body: bodyData,
      });
      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể thêm môn học vào giỏ.");
      }
      await loadDashboard(true);
    } catch (error) {
      window.alert(error.message || "Không thể thêm môn học vào giỏ.");
    } finally {
      if (triggerButton && triggerButton.isConnected) {
        triggerButton.disabled = false;
        triggerButton.classList.remove("opacity-70", "cursor-wait");
      }
      state.adding = false;
    }
  }

  const initialPayload = parseInitialPayload();
  if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }

  if (scrollContainer) {
    let ticking = false;
    scrollContainer.addEventListener(
      "scroll",
      function () {
        if (ticking) return;
        ticking = true;
        window.requestAnimationFrame(function () {
          saveScrollPosition();
          ticking = false;
        });
      },
      { passive: true },
    );
  }
  window.addEventListener("beforeunload", saveScrollPosition, { passive: true });
  window.addEventListener("pagehide", saveScrollPosition);
  restoreScrollPosition();
  window.addEventListener("resize", function () {
    if (!state.payload) return;
    const summary = (state.payload && state.payload.summary) || {};
    const maxCredits = Math.max(Number(summary.max_credits || 20), 1);
    const registeredCreditsRaw = Number(summary.registered_credits || summary.slider_credits || 0);
    const registeredCredits = Math.max(0, Math.min(registeredCreditsRaw, maxCredits));
    const projectedScaleMax = Math.max(
      1,
      Math.min(maxCredits, Number(summary.projected_scale_max || Math.min(maxCredits, Math.max(20, registeredCredits))))
    );
    const displayTopCredits = Math.max(0, Math.min(registeredCredits, projectedScaleMax));
    positionCreditBadge(projectedScaleMax, displayTopCredits);
  });

  if (el.recommendedCourses) {
    el.recommendedCourses.addEventListener("click", function (event) {
      const toggleTrigger = event.target.closest("[data-roadmap-group-toggle]");
      if (toggleTrigger) {
        event.preventDefault();
        toggleRecommendationGroup(toggleTrigger.dataset.roadmapGroupToggle || "");
        return;
      }

      const trigger = event.target.closest("[data-roadmap-add-section-id], [data-roadmap-add-subject-id]");
      if (!trigger) {
        return;
      }
      event.preventDefault();
      const sectionId = Number.parseInt(trigger.dataset.roadmapAddSectionId || "0", 10) || 0;
      const subjectId = Number.parseInt(trigger.dataset.roadmapAddSubjectId || "0", 10) || 0;
      addCourseToCart({ sectionId: sectionId, subjectId: subjectId }, trigger);
    });
  }
});
