document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.subjectRegistrationDashboardApi || "";
  const addApi = body.dataset.subjectRegistrationAddApi || "";
  const removeApi = body.dataset.subjectRegistrationRemoveApi || "";
  const cancelApi = body.dataset.subjectRegistrationCancelApi || "";
  const confirmApi = body.dataset.subjectRegistrationConfirmApi || "";

  const semesterLabel = document.getElementById("subjectRegistrationSemesterLabel");
  const academicYearLabel = document.getElementById("subjectRegistrationAcademicYearLabel");
  const recommendedList = document.getElementById("subjectRegistrationRecommendedList");
  const openSectionBody = document.getElementById("subjectRegistrationOpenSectionBody");
  const cartCountBadge = document.getElementById("subjectRegistrationCartCountBadge");
  const cartList = document.getElementById("subjectRegistrationCartList");
  const cartToggleButton = document.getElementById("subjectRegistrationCartToggle");
  const cartToggleIcon = document.getElementById("subjectRegistrationCartToggleIcon");
  const cartContent = document.getElementById("subjectRegistrationCartContent");
  const registeredCountBadge = document.getElementById("subjectRegistrationRegisteredCountBadge");
  const registeredList = document.getElementById("subjectRegistrationRegisteredList");
  const registeredCredits = document.getElementById("subjectRegistrationRegisteredCredits");
  const registeredToggleButton = document.getElementById("subjectRegistrationRegisteredToggle");
  const registeredToggleIcon = document.getElementById("subjectRegistrationRegisteredToggleIcon");
  const registeredContent = document.getElementById("subjectRegistrationRegisteredContent");
  const selectedCount = document.getElementById("subjectRegistrationSelectedCount");
  const selectedCredits = document.getElementById("subjectRegistrationSelectedCredits");
  const tuitionAmount = document.getElementById("subjectRegistrationTuitionAmount");
  const tuitionNote = document.getElementById("subjectRegistrationTuitionNote");
  const maxCredits = document.getElementById("subjectRegistrationMaxCredits");
  const maxCreditsScope = document.getElementById("subjectRegistrationMaxCreditsScope");
  const hintText = document.getElementById("subjectRegistrationHintText");
  const confirmButton = document.getElementById("subjectRegistrationConfirmButton");
  const minCreditsNote = document.getElementById("subjectRegistrationMinCreditsNote");
  const deadlineDays = document.getElementById("subjectRegistrationDeadlineDays");
  const deadlineHours = document.getElementById("subjectRegistrationDeadlineHours");
  const deadlineMinutes = document.getElementById("subjectRegistrationDeadlineMinutes");
  const deadlineText = document.getElementById("subjectRegistrationDeadlineText");
  const paginationSummary = document.getElementById("subjectPaginationSummary");
  const prevPageButton = document.getElementById("subjectPrevPageButton");
  const pageButtons = document.getElementById("subjectPageButtons");
  const nextPageButton = document.getElementById("subjectNextPageButton");
  const scrollContainer =
    document.getElementById("mainContent") ||
    document.querySelector("main.flex-1.min-w-0.overflow-y-auto") ||
    document.querySelector("main");
  const pageStateStorageKey = `student.subject-registration.ui-state:${window.location.pathname}`;
  const scrollStateStorageKey = `student.subject-registration.scroll:${window.location.pathname}`;

  const SUBJECT_ROWS_PER_PAGE = 6;
  const MIN_REGISTRATION_CREDITS = 10;
  const DASHBOARD_AUTO_REFRESH_MS = 5000;
  const state = {
    openSections: [],
    currentPage: 1,
    selectedCredits: 0,
    selectedCount: 0,
    enforceMinRegistrationCredits: true,
    minRegistrationCredits: MIN_REGISTRATION_CREDITS,
    isLoadingDashboard: false,
    autoRefreshTimer: null,
    cartExpanded: true,
    registeredExpanded: true,
  };

  function readPageFromUrl() {
    try {
      const url = new URL(window.location.href);
      const raw = Number(url.searchParams.get("page") || 0);
      if (Number.isFinite(raw) && raw >= 1) {
        return Math.floor(raw);
      }
    } catch (_error) {}
    return 0;
  }

  function writePageToUrl(page) {
    try {
      const safePage = Math.max(1, Math.floor(Number(page) || 1));
      const url = new URL(window.location.href);
      url.searchParams.set("page", String(safePage));
      window.history.replaceState(window.history.state, "", url.toString());
    } catch (_error) {}
  }

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  function getScrollTop() {
    if (!scrollContainer) return Number(window.scrollY || 0);
    return Number(scrollContainer.scrollTop || 0);
  }

  function applyScrollTop(value) {
    const safeTop = Number.isFinite(value) && value >= 0 ? value : 0;
    if (!scrollContainer) {
      window.scrollTo(0, safeTop);
      return;
    }
    scrollContainer.scrollTop = safeTop;
  }

  function saveScrollPosition() {
    try {
      window.sessionStorage.setItem(
        scrollStateStorageKey,
        JSON.stringify({
          path: window.location.pathname,
          top: getScrollTop(),
        })
      );
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let raw = "";
    try {
      raw = window.sessionStorage.getItem(scrollStateStorageKey) || "";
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
    if (!parsed || String(parsed.path || "") !== window.location.pathname) return;
    const top = Number(parsed.top);
    if (!Number.isFinite(top) || top < 0) return;
    window.requestAnimationFrame(function () {
      applyScrollTop(top);
      window.requestAnimationFrame(function () {
        applyScrollTop(top);
      });
    });
  }

  function saveUiState() {
    try {
      window.sessionStorage.setItem(
        pageStateStorageKey,
        JSON.stringify({
          path: window.location.pathname,
          currentPage: Number(state.currentPage || 1),
          cartExpanded: Boolean(state.cartExpanded),
          registeredExpanded: Boolean(state.registeredExpanded),
        })
      );
    } catch (_error) {}
    writePageToUrl(state.currentPage);
  }

  function restoreUiState() {
    const pageFromUrl = readPageFromUrl();
    if (pageFromUrl >= 1) {
      state.currentPage = pageFromUrl;
    }
    let raw = "";
    try {
      raw = window.sessionStorage.getItem(pageStateStorageKey) || "";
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
    if (!parsed || String(parsed.path || "") !== window.location.pathname) return;
    const pageValue = Number(parsed.currentPage);
    if (pageFromUrl <= 0 && Number.isFinite(pageValue) && pageValue >= 1) {
      state.currentPage = Math.floor(pageValue);
    }
    state.cartExpanded = Boolean(parsed.cartExpanded !== false);
    state.registeredExpanded = Boolean(parsed.registeredExpanded !== false);
  }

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

  async function readJsonSafe(response) {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  }

  function formatScheduleDisplayText(rawText) {
    const text = String(rawText || "").trim();
    if (!text) return "--";
    const periodSlots = [
      ["07:00", "07:45"],
      ["07:50", "08:35"],
      ["08:55", "09:40"],
      ["09:45", "10:30"],
      ["10:35", "11:20"],
      ["13:00", "13:45"],
      ["13:50", "14:35"],
      ["14:55", "15:40"],
      ["15:45", "16:30"],
      ["16:35", "17:20"],
    ];
    return text.replace(/Thứ\s+(\d+)\s*-\s*Tiết\s*(\d+)\s*-\s*(\d+)/gi, function (full, dayText, startText, endText) {
      const startPeriod = Number.parseInt(startText, 10) || 0;
      const endPeriod = Number.parseInt(endText, 10) || 0;
      if (
        startPeriod <= 0 ||
        endPeriod < startPeriod ||
        startPeriod > periodSlots.length ||
        endPeriod > periodSlots.length
      ) {
        return full;
      }
      const startTime = periodSlots[startPeriod - 1][0];
      const endTime = periodSlots[endPeriod - 1][1];
      return "Thứ " + dayText + " (" + startTime + "-" + endTime + ")";
    });
  }

  function setBusy(button, busy, busyText) {
    if (!button) return;
    button.disabled = busy;
    button.classList.toggle("opacity-70", busy);
    button.classList.toggle("cursor-wait", busy);
    if (busyText) {
      if (busy) {
        button.dataset.originHtml = button.innerHTML;
        button.textContent = busyText;
      } else if (button.dataset.originHtml) {
        button.innerHTML = button.dataset.originHtml;
        delete button.dataset.originHtml;
      }
    }
  }

  function renderRecommended(recommended) {
    if (!recommendedList) return;
    const items = Array.isArray(recommended) ? recommended : [];
    const fragment = document.createDocumentFragment();

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className =
        "col-span-full bg-white dark:bg-[#1a222c] border border-[#dbe0e6] dark:border-[#2a3038] p-4 rounded-xl text-sm text-[#617289]";
      empty.textContent = "Hiện chưa có môn gợi ý phù hợp.";
      fragment.appendChild(empty);
    } else {
      items.forEach(function (item) {
        const card = document.createElement("div");
        card.className =
          "bg-white dark:bg-[#1a222c] border border-[#dbe0e6] dark:border-[#2a3038] p-4 rounded-xl shadow-sm hover:border-primary transition-all group";

        const title = document.createElement("h4");
        title.className = "font-bold text-sm mb-3";
        title.textContent = item.subject_name || "--";
        const header = document.createElement("div");
        header.className = "mb-3";
        header.appendChild(title);
        const corequisiteCodes = Array.isArray(item.corequisite_codes) ? item.corequisite_codes.filter(Boolean) : [];
        if (corequisiteCodes.length) {
          const note = document.createElement("p");
          note.className = "text-[10px] text-amber-600 dark:text-amber-300 mt-1";
          note.textContent = "Môn song hành: " + corequisiteCodes.join(", ");
          header.appendChild(note);
        }
        card.appendChild(header);

        const row = document.createElement("div");
        row.className = "flex justify-between items-center";

        const credit = document.createElement("span");
        credit.className = "text-xs bg-gray-100 dark:bg-gray-800 px-2 py-1 rounded";
        credit.textContent = `${item.credits || 0} Tín chỉ`;

        const button = document.createElement("button");
        button.type = "button";
        button.className = "text-xs font-bold text-primary flex items-center gap-1 group-hover:underline";
        button.innerHTML = 'Thêm nhanh <span class="material-symbols-outlined text-xs">add_circle</span>';
        button.addEventListener("click", function () {
          addToCart(item.section_id, button);
        });

        row.appendChild(credit);
        row.appendChild(button);
        card.appendChild(row);
        fragment.appendChild(card);
      });
    }
    recommendedList.replaceChildren(fragment);
  }

  function renderOpenSections(rows) {
    if (!openSectionBody) return;
    if (Array.isArray(rows)) {
      state.openSections = rows;
    }
    const items = Array.isArray(state.openSections) ? state.openSections : [];
    const total = items.length;
    const totalPages = Math.max(1, Math.ceil(total / SUBJECT_ROWS_PER_PAGE));
    state.currentPage = Math.min(Math.max(state.currentPage, 1), totalPages);
    const startIndex = total ? (state.currentPage - 1) * SUBJECT_ROWS_PER_PAGE : 0;
    const endIndex = total ? Math.min(startIndex + SUBJECT_ROWS_PER_PAGE, total) : 0;
    const pagedItems = items.slice(startIndex, endIndex);
    const fragment = document.createDocumentFragment();

    if (!pagedItems.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 6;
      td.className = "px-4 py-6 text-sm text-center text-[#617289]";
      td.textContent = "Không có lớp học mở phù hợp ở học kỳ hiện tại.";
      tr.appendChild(td);
      fragment.appendChild(tr);
    } else {
      pagedItems.forEach(function (item) {
        const tr = document.createElement("tr");
        tr.className = "hover:bg-gray-50 dark:hover:bg-[#212a36] transition-colors";
        const prerequisiteRecommendationLines = Array.isArray(item.prerequisite_recommendation_lines)
          ? item.prerequisite_recommendation_lines.filter(Boolean)
          : [];
        const corequisiteRecommendationLines = Array.isArray(item.corequisite_recommendation_lines)
          ? item.corequisite_recommendation_lines.filter(Boolean)
          : [];
        const corequisiteCodes = Array.isArray(item.corequisite_codes) ? item.corequisite_codes.filter(Boolean) : [];
        if (prerequisiteRecommendationLines.length || corequisiteRecommendationLines.length) {
          tr.classList.add("border-l-4", "border-l-amber-400");
        }

        const codeTd = document.createElement("td");
        codeTd.className = "align-middle px-4 py-2 text-xs font-medium whitespace-nowrap";
        codeTd.textContent = item.subject_code || "--";

        const nameTd = document.createElement("td");
        nameTd.className = "align-top px-4 py-2";
        const nameText = document.createElement("p");
        nameText.className = "font-bold text-sm leading-5 break-words";
        nameText.textContent = item.subject_name || "--";
        nameTd.appendChild(nameText);
        const sectionStatusText = String(item.section_status_label || "").trim();
        if (sectionStatusText) {
          const statusNote = document.createElement("p");
          statusNote.className = "mt-1 text-[10px] text-[#617289] dark:text-[#97a5b6]";
          statusNote.textContent = `Trạng thái lớp: ${sectionStatusText}`;
          nameTd.appendChild(statusNote);
        }
        prerequisiteRecommendationLines.forEach(function (line) {
          const note = document.createElement("p");
          note.className = "mt-1 text-[10px] text-amber-600 dark:text-amber-300";
          note.textContent = String(line || "");
          nameTd.appendChild(note);
        });
        if (corequisiteRecommendationLines.length) {
          corequisiteRecommendationLines.forEach(function (line) {
            const note = document.createElement("p");
            note.className = "mt-1 text-[10px] text-amber-600 dark:text-amber-300";
            note.textContent = String(line || "");
            nameTd.appendChild(note);
          });
        } else if (corequisiteCodes.length) {
          const note = document.createElement("p");
          note.className = "mt-1 text-[10px] text-amber-600 dark:text-amber-300";
          note.textContent = "Môn song hành: " + corequisiteCodes.join(", ");
          nameTd.appendChild(note);
        }
        if (item.already_registered) {
          const registeredBadge = document.createElement("p");
          registeredBadge.className = "mt-1 text-[10px] text-emerald-600 dark:text-emerald-300 font-semibold";
          registeredBadge.textContent = "Đã đăng ký";
          nameTd.appendChild(registeredBadge);
        }

        const creditTd = document.createElement("td");
        creditTd.className = "align-middle px-4 py-2 text-center text-sm";
        creditTd.textContent = String(item.credits || 0);

        const scheduleTd = document.createElement("td");
        scheduleTd.className = "align-top px-4 py-2 text-xs";
        scheduleTd.innerHTML = `
          <div class="flex flex-col items-start justify-start gap-1">
            <p class="font-medium leading-5 break-words">${formatScheduleDisplayText(item.schedule_text)}</p>
            <p class="text-[#617289] dark:text-[#97a5b6] leading-5 break-words">${item.room || ""}</p>
          </div>
        `;

        const capacityTd = document.createElement("td");
        capacityTd.className = "align-middle px-4 py-2 text-center text-xs font-medium whitespace-nowrap";
        capacityTd.textContent = `${item.capacity_left || 0}/${item.capacity_total || 0}`;

        const actionTd = document.createElement("td");
        actionTd.className = "align-middle px-4 py-2 text-center";
        const button = document.createElement("button");
        button.type = "button";
        if (item.already_registered) {
          if (item.can_cancel_registered && Number(item.registered_item_id || 0) > 0) {
            button.className = "bg-red-500 text-white p-1 rounded hover:bg-red-600 transition-colors";
            button.innerHTML = '<span class="material-symbols-outlined text-sm">close</span>';
            button.addEventListener("click", function () {
              cancelRegistered(item.registered_item_id, button);
            });
            button.title = "Hủy đăng ký";
            button.setAttribute("aria-label", "Hủy đăng ký");
          } else {
            button.className =
              "bg-gray-300 dark:bg-gray-700 text-gray-500 dark:text-gray-400 p-1 rounded cursor-not-allowed";
            button.innerHTML = '<span class="material-symbols-outlined text-sm">lock</span>';
            button.disabled = true;
            if (item.cancel_reason) {
              button.title = item.cancel_reason;
            }
          }
        } else if (item.can_add) {
          button.className = "bg-primary text-white p-1 rounded hover:bg-primary/90 transition-colors";
          button.innerHTML = '<span class="material-symbols-outlined text-sm">add</span>';
          button.addEventListener("click", function () {
            addToCart(item.section_id, button);
          });
        } else {
          button.className =
            "bg-gray-300 dark:bg-gray-700 text-gray-500 dark:text-gray-400 p-1 rounded cursor-not-allowed";
          button.innerHTML = '<span class="material-symbols-outlined text-sm">lock</span>';
          button.disabled = true;
          if (item.lock_reason) {
            button.title = String(item.lock_reason);
          }
        }
        button.classList.add("mx-auto");
        actionTd.appendChild(button);

        tr.appendChild(codeTd);
        tr.appendChild(nameTd);
        tr.appendChild(creditTd);
        tr.appendChild(scheduleTd);
        tr.appendChild(capacityTd);
        tr.appendChild(actionTd);
        fragment.appendChild(tr);
      });
    }
    openSectionBody.replaceChildren(fragment);
    renderSectionPagination(total, startIndex, endIndex, totalPages);
  }

  function renderSectionPagination(total, startIndex, endIndex, totalPages) {
    if (paginationSummary) {
      const startLabel = total ? startIndex + 1 : 0;
      const endLabel = total ? endIndex : 0;
      paginationSummary.textContent = `Hiển thị ${startLabel} - ${endLabel} trong tổng số ${total} môn học`;
    }

    if (prevPageButton) {
      prevPageButton.disabled = state.currentPage <= 1 || total === 0;
    }
    if (nextPageButton) {
      nextPageButton.disabled = state.currentPage >= totalPages || total === 0;
    }

    if (!pageButtons) return;
    const fragment = document.createDocumentFragment();
    if (total > 0) {
      for (let page = 1; page <= totalPages; page += 1) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = String(page);
        if (page === state.currentPage) {
          button.className =
            "h-8 min-w-[32px] px-2 inline-flex items-center justify-center rounded-md border text-xs font-semibold border-primary bg-primary text-white";
        } else {
          button.className =
            "h-8 min-w-[32px] px-2 inline-flex items-center justify-center rounded-md border text-xs font-semibold border-[#dbe0e6] dark:border-[#2a3038] bg-white dark:bg-[#1a222c] text-[#617289] dark:text-[#97a5b6] hover:bg-[#f8fafc] dark:hover:bg-[#212a36] transition-colors";
        }
        button.addEventListener("click", function () {
          if (state.currentPage === page) return;
          state.currentPage = page;
          saveUiState();
          saveScrollPosition();
          renderOpenSections();
        });
        fragment.appendChild(button);
      }
    }
    pageButtons.replaceChildren(fragment);
  }

  function renderCart(cartItems) {
    if (!cartList) return;
    const items = Array.isArray(cartItems) ? cartItems : [];
    const fragment = document.createDocumentFragment();

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "text-sm text-[#617289] text-center py-8";
      empty.textContent = "Chưa có môn đăng ký trong học kỳ này.";
      fragment.appendChild(empty);
    } else {
      items.forEach(function (item) {
        const card = document.createElement("div");
        const itemId = String(item.item_id || "");
        const sectionId = Number.parseInt(item.section_id, 10) || 0;
        const scheduleText = String(item.schedule_text || "");
        const isWishlistMode =
          String(item.registration_mode || "") === "wishlist" ||
          sectionId <= 0 ||
          itemId.startsWith("wishlist:") ||
          /nguyện vọng/i.test(scheduleText);
        card.className = isWishlistMode
          ? "flex flex-col gap-2 p-3 bg-amber-50/70 dark:bg-amber-900/15 rounded-lg border border-amber-200 dark:border-amber-800/40 hover:border-amber-300 dark:hover:border-amber-700 transition-all"
          : "flex flex-col gap-2 p-3 bg-gray-50 dark:bg-[#212a36] rounded-lg border border-transparent hover:border-gray-200 transition-all";

        const head = document.createElement("div");
        head.className = "flex justify-between items-start";
        const subjectCodeClass = isWishlistMode
          ? "text-amber-700 dark:text-amber-300"
          : "text-primary";
        head.innerHTML = `<div><p class="text-xs font-bold ${subjectCodeClass}">${item.subject_code || ""}</p><p class="text-sm font-bold">${item.subject_name || ""}</p></div>`;
        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "text-[#617289] hover:text-red-500";
        removeBtn.innerHTML = '<span class="material-symbols-outlined text-base">close</span>';
        removeBtn.addEventListener("click", function () {
          removeFromCart(item.item_id, removeBtn);
        });
        head.appendChild(removeBtn);

        const badges = document.createElement("div");
        badges.className = "flex flex-wrap items-center gap-1";

        const modeBadge = document.createElement("span");
        modeBadge.className = isWishlistMode
          ? "inline-flex rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"
          : "inline-flex rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-bold text-primary";
        modeBadge.textContent = String(
          item.registration_mode_label || (isWishlistMode ? "Đăng ký nguyện vọng" : "Đăng ký chính thức")
        );
        badges.appendChild(modeBadge);

        if (isWishlistMode) {
          const openingStatusLabel = String(item.opening_status_label || "").trim();
          if (openingStatusLabel) {
            const openingBadge = document.createElement("span");
            openingBadge.className =
              "inline-flex rounded-full bg-orange-100 px-2 py-0.5 text-[10px] font-bold text-orange-700 dark:bg-orange-900/40 dark:text-orange-300";
            openingBadge.textContent = openingStatusLabel;
            badges.appendChild(openingBadge);
          }

          const tuitionStatusLabel = String(item.tuition_status_label || "").trim();
          if (tuitionStatusLabel) {
            const tuitionBadge = document.createElement("span");
            tuitionBadge.className =
              "inline-flex rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-bold text-slate-700 dark:bg-slate-700 dark:text-slate-200";
            tuitionBadge.textContent = tuitionStatusLabel;
            badges.appendChild(tuitionBadge);
          }
        }

        const meta = document.createElement("div");
        meta.className = "flex justify-between items-center text-[11px] text-[#617289] dark:text-[#97a5b6]";
        meta.innerHTML = `<span>${formatScheduleDisplayText(item.schedule_text)}</span><span class="font-bold">${item.credits || 0} Tín chỉ</span>`;

        card.appendChild(head);
        card.appendChild(badges);
        card.appendChild(meta);
        if (isWishlistMode) {
          const wishlistNote = String(item.wishlist_note || "").trim();
          if (wishlistNote) {
            const note = document.createElement("p");
            note.className = "text-[10px] text-amber-700 dark:text-amber-300";
            note.textContent = wishlistNote;
            card.appendChild(note);
          }
        }
        fragment.appendChild(card);
      });
    }
    cartList.replaceChildren(fragment);
  }

  function renderRegistered(registeredData) {
    const data = registeredData || {};
    const items = Array.isArray(data.items) ? data.items : [];
    if (registeredCountBadge) {
      registeredCountBadge.textContent = `${Number(data.count || items.length || 0)} môn`;
    }
    if (registeredCredits) {
      registeredCredits.textContent = String(Number(data.credits || 0));
    }
    if (!registeredList) return;

    const fragment = document.createDocumentFragment();
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "text-sm text-[#617289] text-center py-3";
      empty.textContent = "Chưa có môn đã đăng ký trong học kỳ này.";
      fragment.appendChild(empty);
      registeredList.replaceChildren(fragment);
      return;
    }

    items.forEach(function (item) {
      const card = document.createElement("div");
      card.className =
        "flex flex-col gap-2 p-3 bg-emerald-50/60 dark:bg-emerald-900/10 rounded-lg border border-emerald-100 dark:border-emerald-900/30";

      const head = document.createElement("div");
      head.className = "flex justify-between items-start gap-2";
      head.innerHTML =
        `<div><p class="text-xs font-bold text-emerald-700 dark:text-emerald-300">${item.subject_code || ""}</p>` +
        `<p class="text-sm font-bold">${item.subject_name || ""}</p>` +
        `<p class="text-[10px] text-[#617289] dark:text-[#97a5b6] mt-1">${item.class_code || "--"}</p></div>`;

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      if (item.can_cancel) {
        cancelBtn.className = "text-red-500 hover:text-red-600";
        cancelBtn.innerHTML = '<span class="material-symbols-outlined text-base">close</span>';
        cancelBtn.title = "Hủy đăng ký";
        cancelBtn.addEventListener("click", function () {
          cancelRegistered(item.registration_item_id, cancelBtn);
        });
      } else {
        cancelBtn.className = "text-gray-400 cursor-not-allowed";
        cancelBtn.innerHTML = '<span class="material-symbols-outlined text-base">lock</span>';
        cancelBtn.disabled = true;
        if (item.cancel_reason) {
          cancelBtn.title = item.cancel_reason;
        }
      }
      head.appendChild(cancelBtn);

      const meta = document.createElement("div");
      meta.className = "flex justify-between items-center text-[11px] text-[#617289] dark:text-[#97a5b6]";
      meta.innerHTML = `<span>${formatScheduleDisplayText(item.schedule_text)}</span><span class="font-bold">${item.credits || 0} Tín chỉ</span>`;

      card.appendChild(head);
      card.appendChild(meta);
      if (String(item.registration_mode || "") === "wishlist") {
        const approval = document.createElement("div");
        const approvalStatus = String(item.approval_status || "").trim();
        let badgeClass =
          "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300";
        if (approvalStatus === "approved") {
          badgeClass =
            "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300";
        }
        approval.innerHTML =
          '<span class="inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ' +
          badgeClass +
          '">' +
          String(item.approval_status_label || "Chờ xét duyệt") +
          "</span>";
        card.appendChild(approval);
      }
      if (item.cancel_reason) {
        const note = document.createElement("p");
        note.className = "text-[10px] text-amber-600 dark:text-amber-300";
        note.textContent = item.cancel_reason;
        card.appendChild(note);
      }
      if (item.opening_notice) {
        const note = document.createElement("p");
        note.className = "text-[10px] text-emerald-700 dark:text-emerald-300";
        note.textContent = String(item.opening_notice);
        card.appendChild(note);
      }
      fragment.appendChild(card);
    });
    registeredList.replaceChildren(fragment);
  }

  function renderSummary(summary, payload) {
    const data = summary || {};
    state.selectedCount = Number(data.selected_count || 0);
    state.enforceMinRegistrationCredits = Boolean(
      data.enforce_min_registration_credits === undefined ? true : data.enforce_min_registration_credits
    );
    state.minRegistrationCredits = Number(data.min_registration_credits || MIN_REGISTRATION_CREDITS);
    if (cartCountBadge) cartCountBadge.textContent = `${state.selectedCount || 0} môn`;
    if (selectedCount) selectedCount.textContent = String(state.selectedCount || 0).padStart(2, "0");
    state.selectedCredits = Number(data.selected_credits || 0);
    if (selectedCredits) selectedCredits.textContent = String(state.selectedCredits || 0);
    if (tuitionAmount) tuitionAmount.textContent = data.tuition_amount || "0đ";
    const cartItems = Array.isArray(((payload || {}).cart || {}).items) ? ((payload || {}).cart || {}).items : [];
    const wishlistSelectedCount = cartItems.filter(function (item) {
      const itemId = String((item || {}).item_id || "");
      const sectionId = Number.parseInt((item || {}).section_id, 10) || 0;
      const scheduleText = String((item || {}).schedule_text || "");
      return (
        String((item || {}).registration_mode || "") === "wishlist" ||
        sectionId <= 0 ||
        itemId.startsWith("wishlist:") ||
        /nguyện vọng/i.test(scheduleText)
      );
    }).length;
    if (tuitionNote) {
      tuitionNote.textContent =
        String(data.tuition_note || "").trim() ||
        (wishlistSelectedCount > 0
          ? "Môn đăng ký nguyện vọng chưa có đơn giá học phí chính thức."
          : "Học phí dự kiến chỉ áp dụng cho lớp đã mở chính thức.");
    }
    const maxCreditsValueRaw = Number(data.max_credits);
    const maxCreditsValue = Number.isFinite(maxCreditsValueRaw) && maxCreditsValueRaw > 0 ? maxCreditsValueRaw : 0;
    if (maxCredits) maxCredits.textContent = maxCreditsValue > 0 ? String(maxCreditsValue) : "00";
    if (maxCreditsScope) {
      maxCreditsScope.textContent = String(data.max_credits_scope_text || "Chưa xác định cấu hình áp dụng.");
    }
    if (hintText) {
      const registrationClosed = Boolean(data.registration_closed);
      const registrationClosedReason = String(data.registration_closed_reason || "").trim();
      const convertedNotice = String(data.converted_notice || "").trim();
      hintText.textContent = registrationClosed
        ? "* " + (registrationClosedReason || "Đã chốt đăng ký môn học cho học kỳ hiện tại.")
        : convertedNotice
          ? "* " + convertedNotice
          : maxCreditsValue > 0 && Number(data.selected_credits || 0) > maxCreditsValue
            ? "* Vượt tín chỉ tối đa cho phép, vui lòng bỏ bớt môn."
            : "";
    }
    if (minCreditsNote) {
      minCreditsNote.textContent = `Số tín chỉ tối thiểu phải đăng ký là ${Number(state.minRegistrationCredits || MIN_REGISTRATION_CREDITS)} tín chỉ.`;
      const shouldShowMinCreditWarning =
        state.enforceMinRegistrationCredits &&
        Number(state.selectedCount || 0) > 0 &&
        Number(state.selectedCredits || 0) < Number(state.minRegistrationCredits || MIN_REGISTRATION_CREDITS);
      minCreditsNote.classList.toggle("hidden", !shouldShowMinCreditWarning);
    }
    if (confirmButton) {
      const registrationClosed = Boolean(data.registration_closed);
      const registrationClosedReason = String(data.registration_closed_reason || "").trim();
      const cartIsEmpty = Number(state.selectedCount || 0) <= 0;
      const shouldDisableConfirm = registrationClosed || cartIsEmpty;
      confirmButton.disabled = shouldDisableConfirm;
      confirmButton.classList.toggle("opacity-60", shouldDisableConfirm);
      confirmButton.classList.toggle("cursor-not-allowed", shouldDisableConfirm);
      if (shouldDisableConfirm && registrationClosed) {
        confirmButton.title = registrationClosedReason || "Đã chốt đăng ký môn học cho học kỳ hiện tại.";
      } else if (shouldDisableConfirm && cartIsEmpty) {
        confirmButton.title = "Vui lòng thêm môn học vào giỏ đăng ký.";
      } else {
        confirmButton.removeAttribute("title");
      }
    }
  }

  function renderTerm(term) {
    const rawAcademicYear = term && term.academic_year ? String(term.academic_year) : "--";
    const yearMatch = rawAcademicYear.match(/(20\d{2})\s*[-–—]\s*(20\d{2})/);
    const academicYear = yearMatch ? `${yearMatch[1]}-${yearMatch[2]}` : rawAcademicYear;
    const semester = term && Number(term.semester) > 0 ? Number(term.semester) : 0;
    if (semesterLabel) {
      semesterLabel.textContent = semester > 0 ? `Học kỳ ${semester}` : "Chưa có học kỳ mở";
    }
    if (academicYearLabel) {
      academicYearLabel.textContent = `Năm học: ${academicYear}`;
    }
  }

  function renderDeadline(deadline) {
    const data = deadline || {};
    if (deadlineDays) deadlineDays.textContent = String(data.days || 0).padStart(2, "0");
    if (deadlineHours) deadlineHours.textContent = String(data.hours || 0).padStart(2, "0");
    if (deadlineMinutes) deadlineMinutes.textContent = String(data.minutes || 0).padStart(2, "0");
    if (deadlineText) deadlineText.textContent = data.text || "--";
  }

  function setCollapsibleState(button, icon, content, expanded) {
    if (!button || !icon || !content) return;
    button.setAttribute("aria-expanded", expanded ? "true" : "false");
    icon.textContent = expanded ? "expand_more" : "chevron_right";
    content.classList.toggle("hidden", !expanded);
  }

  function bindCollapsibleToggle(button, icon, content, stateKey) {
    if (!button || !icon || !content) return;
    const initialExpanded = stateKey && stateKey in state ? Boolean(state[stateKey]) : true;
    setCollapsibleState(button, icon, content, initialExpanded);
    button.addEventListener("click", function () {
      const expanded = button.getAttribute("aria-expanded") === "true";
      const nextExpanded = !expanded;
      setCollapsibleState(button, icon, content, nextExpanded);
      if (stateKey && stateKey in state) {
        state[stateKey] = nextExpanded;
      }
      saveUiState();
      saveScrollPosition();
    });
  }

  function renderAll(payload) {
    const dashboardState = payload || {};
    const scrollTopBeforeRender = getScrollTop();
    requestAnimationFrame(function () {
      renderTerm(dashboardState.term || {});
      renderRecommended(dashboardState.recommended || []);
      if (!Array.isArray(dashboardState.sections) || !dashboardState.sections.length) {
        state.currentPage = 1;
      } else {
        const incomingPages = Math.max(1, Math.ceil(dashboardState.sections.length / SUBJECT_ROWS_PER_PAGE));
        state.currentPage = Math.min(Math.max(state.currentPage, 1), incomingPages);
      }
      writePageToUrl(state.currentPage);
      renderOpenSections(dashboardState.sections || []);
      renderCart((dashboardState.cart || {}).items || []);
      renderRegistered(dashboardState.registered || {});
      renderSummary(dashboardState.summary || {}, dashboardState);
      renderDeadline(dashboardState.deadline || {});
      applyScrollTop(scrollTopBeforeRender);
      saveUiState();
    });
  }

  async function loadDashboard() {
    if (!dashboardApi || state.isLoadingDashboard) return;
    state.isLoadingDashboard = true;
    const response = await fetch(dashboardApi, {
      method: "GET",
      cache: "no-store",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    try {
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải dữ liệu đăng ký môn.");
      renderAll(data);
    } finally {
      state.isLoadingDashboard = false;
    }
  }

  function startDashboardAutoRefresh() {
    if (state.autoRefreshTimer) {
      window.clearInterval(state.autoRefreshTimer);
    }
    state.autoRefreshTimer = window.setInterval(function () {
      if (document.visibilityState !== "visible") return;
      loadDashboard().catch(function (_error) {
        // Bỏ qua lỗi refresh nền để tránh spam alert.
      });
    }, DASHBOARD_AUTO_REFRESH_MS);
  }

  async function postAction(url, bodyData, button, busyText) {
    if (!url) return;
    setBusy(button, true, busyText);
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        credentials: "same-origin",
        body: new URLSearchParams(bodyData),
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể xử lý yêu cầu.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể xử lý yêu cầu.");
    } finally {
      setBusy(button, false, busyText);
    }
  }

  function addToCart(sectionId, button) {
    postAction(addApi, { section_id: String(sectionId || 0) }, button, "...");
  }

  function removeFromCart(itemId, button) {
    postAction(removeApi, { item_id: String(itemId || 0) }, button, "...");
  }

  function cancelRegistered(itemId, button) {
    if (!itemId) return;
    postAction(cancelApi, { item_id: String(itemId || 0) }, button, "...");
  }

  function confirmRegistration() {
    if (!confirmButton) return;
    if (Number(state.selectedCount || 0) <= 0) {
      return;
    }
    if (
      state.enforceMinRegistrationCredits &&
      Number(state.selectedCredits || 0) < Number(state.minRegistrationCredits || MIN_REGISTRATION_CREDITS)
    ) {
      if (minCreditsNote) {
        minCreditsNote.classList.remove("hidden");
      }
      window.alert(`Bạn phải đăng ký tối thiểu ${Number(state.minRegistrationCredits || MIN_REGISTRATION_CREDITS)} tín chỉ.`);
      return;
    }
    postAction(confirmApi, {}, confirmButton, "Đang xác nhận...");
  }

  if (confirmButton) {
    confirmButton.addEventListener("click", confirmRegistration);
  }
  if (prevPageButton) {
    prevPageButton.addEventListener("click", function () {
      if (state.currentPage <= 1) return;
      state.currentPage -= 1;
      saveUiState();
      saveScrollPosition();
      renderOpenSections();
    });
  }
  if (nextPageButton) {
    nextPageButton.addEventListener("click", function () {
      const total = Array.isArray(state.openSections) ? state.openSections.length : 0;
      const totalPages = Math.max(1, Math.ceil(total / SUBJECT_ROWS_PER_PAGE));
      if (state.currentPage >= totalPages) return;
      state.currentPage += 1;
      saveUiState();
      saveScrollPosition();
      renderOpenSections();
    });
  }

  restoreUiState();
  bindCollapsibleToggle(cartToggleButton, cartToggleIcon, cartContent, "cartExpanded");
  bindCollapsibleToggle(registeredToggleButton, registeredToggleIcon, registeredContent, "registeredExpanded");
  startDashboardAutoRefresh();

  window.addEventListener("storage", function (event) {
    if (String(event.key || "") !== "subjectRegistrationSyncSignal") return;
    loadDashboard().catch(function (_error) {
      // Bỏ qua lỗi đồng bộ nền.
    });
  });

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState !== "visible") return;
    loadDashboard().catch(function (_error) {
      // Bỏ qua lỗi khi tab vừa quay lại.
    });
  });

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
      { passive: true }
    );
  } else {
    window.addEventListener(
      "scroll",
      function () {
        saveScrollPosition();
      },
      { passive: true }
    );
  }

  window.addEventListener("beforeunload", function () {
    saveUiState();
    saveScrollPosition();
  });
  window.addEventListener("pagehide", saveScrollPosition);
  document.addEventListener("submit", saveScrollPosition, true);
  document.addEventListener(
    "click",
    function (event) {
      const target = event.target;
      if (!target || !(target instanceof Element)) return;
      const actionable = target.closest("a, button");
      if (!actionable) return;
      saveUiState();
      saveScrollPosition();
    },
    true
  );

  restoreScrollPosition();
  loadDashboard().catch(function (error) {
    window.alert(error.message || "Không thể tải dữ liệu đăng ký môn.");
  });
});
