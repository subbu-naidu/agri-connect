document.addEventListener("DOMContentLoaded", () => {
  const body = document.body;
  const menuToggle = document.querySelector(".admin-menu-toggle");
  const sidebar = document.querySelector(".admin-sidebar");
  const sidebarScrim = document.querySelector(".admin-sidebar-scrim");

  const closeSidebar = () => {
    body.classList.remove("admin-nav-open");
    if (menuToggle) menuToggle.setAttribute("aria-expanded", "false");
    if (menuToggle && window.matchMedia("(max-width: 740px)").matches) menuToggle.focus();
  };
  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", () => {
      const isOpen = body.classList.toggle("admin-nav-open");
      menuToggle.setAttribute("aria-expanded", String(isOpen));
      if (isOpen && window.matchMedia("(max-width: 740px)").matches) {
        sidebar.querySelector("a[href]")?.focus();
      }
    });
    sidebar.addEventListener("click", (event) => {
      if (
        event.target.closest("a[href]") &&
        window.matchMedia("(max-width: 740px)").matches
      ) {
        closeSidebar();
      }
    });
  }
  if (sidebarScrim) sidebarScrim.addEventListener("click", closeSidebar);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && body.classList.contains("admin-nav-open")) {
      closeSidebar();
      return;
    }
    if (event.key !== "Tab" || !body.classList.contains("admin-nav-open") || !sidebar) return;
    const focusable = sidebar.querySelectorAll('a[href], button:not([disabled])');
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  document.querySelectorAll(".password-toggle").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.parentElement.querySelector("input");
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
      button.setAttribute("aria-label", `${show ? "Hide" : "Show"} ${input.name.replaceAll("_", " ")}`);
      const icon = button.querySelector("i");
      if (icon) icon.className = `fa-regular ${show ? "fa-eye-slash" : "fa-eye"}`;
    });
  });

  document.querySelectorAll("[data-loading-form]").forEach((form) => {
    form.addEventListener("submit", () => {
      const submit = form.querySelector('button[type="submit"]');
      if (!submit) return;
      const originalContent = submit.innerHTML;
      submit.disabled = true;
      if (submit.dataset.loadingLabel) {
        submit.textContent = submit.dataset.loadingLabel;
        submit.setAttribute("aria-busy", "true");
        submit.classList.add("is-loading");
      }
      window.setTimeout(() => {
        submit.disabled = false;
        if (!submit.classList.contains("is-loading")) return;
        submit.innerHTML = originalContent;
        submit.removeAttribute("aria-busy");
        submit.classList.remove("is-loading");
      }, 12000);
    });
  });

  const modalElement = document.querySelector("#admin-confirm-modal");
  const confirmForm = document.querySelector("#admin-confirm-form");
  const modalTitle = document.querySelector("#admin-confirm-title");
  const modalMessage = document.querySelector("#admin-confirm-message");
  const modalSubmit = document.querySelector("#admin-confirm-submit");
  let lastConfirmTrigger = null;
  if (!window.bootstrap && modalElement) body.classList.add("admin-bootstrap-missing");
  const modal = modalElement && window.bootstrap
    ? window.bootstrap.Modal.getOrCreateInstance(modalElement)
    : null;
  if (modalElement) {
    modalElement.addEventListener("hidden.bs.modal", () => {
      if (lastConfirmTrigger) lastConfirmTrigger.focus();
    });
  }
  document.querySelectorAll("[data-confirm-action]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      if (!confirmForm || !modalElement) return;
      lastConfirmTrigger = trigger;
      confirmForm.action = trigger.dataset.confirmAction;
      modalTitle.textContent = trigger.dataset.confirmTitle || "Confirm this action";
      modalMessage.textContent = trigger.dataset.confirmMessage || "This action cannot be undone.";
      modalSubmit.textContent = trigger.dataset.confirmLabel || "Confirm";
      modalSubmit.classList.toggle("admin-btn-danger", trigger.dataset.confirmTone === "danger");
      modalSubmit.classList.toggle("admin-btn-secondary", trigger.dataset.confirmTone !== "danger");
      if (modal) modal.show();
      else {
        modalElement.classList.add("show");
        modalElement.removeAttribute("aria-hidden");
        modalElement.setAttribute("role", "dialog");
        modalElement.setAttribute("aria-modal", "true");
        document.body.classList.add("modal-open");
        modalElement.querySelector(".btn-close")?.focus();
      }
    });
  });
  if (!modal && modalElement) {
    const closeFallbackModal = () => {
      modalElement.classList.remove("show");
      modalElement.setAttribute("aria-hidden", "true");
      modalElement.removeAttribute("role");
      modalElement.removeAttribute("aria-modal");
      body.classList.remove("modal-open");
      if (lastConfirmTrigger) lastConfirmTrigger.focus();
    };
    modalElement.querySelectorAll('[data-bs-dismiss="modal"]').forEach((button) => {
      button.addEventListener("click", closeFallbackModal);
    });
    modalElement.addEventListener("click", (event) => {
      if (event.target === modalElement) closeFallbackModal();
    });
    document.addEventListener("keydown", (event) => {
      if (!modalElement.classList.contains("show")) return;
      if (event.key === "Escape") {
        closeFallbackModal();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = modalElement.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    });
  }

  document.querySelectorAll(".admin-toast-close").forEach((button) => {
    button.addEventListener("click", () => button.closest(".admin-toast")?.remove());
  });
  document.querySelectorAll(".admin-toast").forEach((toast) => {
    window.setTimeout(() => toast.remove(), 6500);
  });

  document.querySelectorAll(".admin-relative-time").forEach((element) => {
    const date = new Date(element.dateTime);
    if (Number.isNaN(date.getTime())) return;
    const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);
    const days = Math.floor(hours / 24);
    const relative = seconds < 60 ? "Just now"
      : minutes < 60 ? `${minutes}m ago`
        : hours < 24 ? `${hours}h ago`
          : days < 30 ? `${days}d ago` : date.toLocaleDateString();
    element.textContent = relative;
    element.title = date.toLocaleString();
  });

  document.querySelectorAll(".admin-local-table-toolbar").forEach((toolbar) => {
    const card = toolbar.closest(".admin-table-card");
    const search = toolbar.querySelector("[data-table-search]");
    const filter = toolbar.querySelector("[data-table-filter]");
    const count = toolbar.querySelector("[data-table-count]");
    const rows = card ? Array.from(card.querySelectorAll("tbody [data-table-row]")) : [];
    const emptyRow = card && card.querySelector(".admin-filter-empty");
    if (!rows.length) return;

    const updateRows = () => {
      const query = search ? search.value.trim().toLocaleLowerCase() : "";
      const selectedFilter = filter ? filter.value : "";
      let visibleCount = 0;
      rows.forEach((row) => {
        const matchesText = row.textContent.toLocaleLowerCase().includes(query);
        const matchesFilter = !selectedFilter || row.dataset.tableFilterValue === selectedFilter;
        const visible = matchesText && matchesFilter;
        row.hidden = !visible;
        if (visible) visibleCount += 1;
      });
      if (emptyRow) emptyRow.hidden = visibleCount > 0;
      if (count) count.textContent = `Showing ${visibleCount} of ${rows.length} on this page`;
    };

    if (search) search.addEventListener("input", updateRows);
    if (filter) filter.addEventListener("change", updateRows);
  });

  const chartWraps = document.querySelectorAll(".admin-chart-wrap");
  chartWraps.forEach((wrap) => wrap.classList.add("is-loading"));
  if (!window.Chart) {
    document.querySelectorAll(".admin-chart-wrap").forEach((wrap) => {
      const canvas = wrap.querySelector("canvas");
      const empty = wrap.querySelector(".admin-chart-empty");
      wrap.classList.remove("is-loading");
      if (canvas) canvas.hidden = true;
      if (empty) {
        empty.hidden = false;
        empty.textContent = "Charts could not load. Reload the page or check your connection.";
      }
    });
    return;
  }

  const chartColors = ["#1b5e20", "#c8a45c", "#963b35", "#62766a", "#88a374", "#a9b5aa", "#d4bd7b", "#637fa2"];
  const readData = (id) => {
    const source = document.getElementById(id);
    return source ? JSON.parse(source.textContent) : { labels: [], values: [] };
  };
  const options = {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 300 },
    plugins: {
      legend: { labels: { color: "#59665c", boxWidth: 9, boxHeight: 9, usePointStyle: true, font: { family: "system-ui", size: 10 } } },
      tooltip: { backgroundColor: "#183622", padding: 10, titleFont: { size: 10 }, bodyFont: { size: 10 } },
    },
  };
  const drawChart = (canvasId, dataId, type, config = {}) => {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const data = readData(dataId);
    const empty = canvas.parentElement.querySelector(".admin-chart-empty");
    if (!data.values.length || data.values.every((value) => value === 0)) {
      canvas.hidden = true;
      canvas.parentElement.classList.remove("is-loading");
      if (empty) empty.hidden = false;
      return;
    }
    if (empty) empty.hidden = true;
    const dataset = {
      label: config.label || "Records",
      data: data.values,
      backgroundColor: type === "line" ? "rgba(27,94,32,.12)" : chartColors,
      borderColor: type === "line" ? "#1b5e20" : "#ffffff",
      borderWidth: type === "line" ? 2 : 2,
      tension: .35,
      fill: type === "line",
      pointRadius: type === "line" ? 3 : undefined,
      pointHoverRadius: type === "line" ? 5 : undefined,
    };
    const chartOptions = {
      ...options,
      plugins: { ...options.plugins, legend: { ...options.plugins.legend, display: type !== "bar" && type !== "line" } },
      scales: type === "doughnut" ? undefined : {
        x: { grid: { display: false }, ticks: { color: "#59665c", font: { size: 9 } } },
        y: { beginAtZero: true, grid: { color: "#edf1ed" }, ticks: { precision: 0, color: "#59665c", font: { size: 9 } } },
      },
    };
    new window.Chart(canvas, { type, data: { labels: data.labels, datasets: [dataset] }, options: chartOptions });
    canvas.parentElement.classList.remove("is-loading");
  };

  try {
    drawChart("signup-chart", "signup-chart-data", "line", { label: "New signups" });
    drawChart("request-chart", "request-chart-data", "doughnut");
    drawChart("product-chart", "product-chart-data", "bar", { label: "Listings" });
    const financeSource = document.getElementById("finance-chart-data");
    if (financeSource) {
      const finance = JSON.parse(financeSource.textContent);
      const cumulative = [];
      finance.net.reduce((total, value, index) => {
        cumulative[index] = total + value;
        return cumulative[index];
      }, 0);
      const drawFinanceChart = (canvasId, labels, datasets, type, config = {}) => {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const empty = canvas.parentElement.querySelector(".admin-chart-empty");
        const hasValues = datasets.some((dataset) => dataset.data.some((value) => value !== null && value !== 0));
        if (!labels.length || !hasValues) {
          canvas.hidden = true;
          if (empty) empty.hidden = false;
          return;
        }
        if (empty) empty.hidden = true;
        new window.Chart(canvas, {
          type,
          data: { labels, datasets },
          options: {
            ...options,
            indexAxis: config.indexAxis || "x",
            plugins: {
              ...options.plugins,
              legend: {
                ...options.plugins.legend,
                display: type === "doughnut" || datasets.length > 1,
              },
            },
            scales: type === "doughnut" ? undefined : {
              x: { grid: { display: false }, ticks: { color: "#59665c", font: { size: 9 } } },
              y: { beginAtZero: true, grid: { color: "#edf1ed" }, ticks: { color: "#59665c", font: { size: 9 } } },
            },
          },
        });
        canvas.parentElement.classList.remove("is-loading");
      };
      drawFinanceChart("finance-gmv-chart", finance.labels, [
        { label: "GMV", data: finance.gmv, backgroundColor: "#1b5e20", borderRadius: 4 },
        { label: "Platform costs", data: finance.costs, backgroundColor: "#c8a45c", borderRadius: 4 },
      ], "bar");
      drawFinanceChart("finance-net-chart", finance.labels, [
        { label: "Net result", data: finance.net, backgroundColor: finance.net_colors, borderRadius: 4 },
      ], "bar");
      drawFinanceChart("finance-cumulative-chart", finance.labels, [
        { label: "Cumulative net", data: cumulative, backgroundColor: "rgba(27,94,32,.12)", borderColor: "#1b5e20", fill: true, tension: .3 },
      ], "line");
      drawFinanceChart("finance-category-chart", finance.category_labels, [
        { label: "Commission due", data: finance.category_values, backgroundColor: chartColors },
      ], "doughnut");
      drawFinanceChart("finance-farmer-chart", finance.farmer_labels, [
        { label: "Accepted sales value", data: finance.farmer_values, backgroundColor: "#6d8b72", borderRadius: 4 },
      ], "bar", { indexAxis: "y" });
      drawFinanceChart("finance-product-chart", finance.product_labels, [
        { label: "Accepted sales value", data: finance.product_values, backgroundColor: "#a9b5aa", borderRadius: 4 },
      ], "bar", { indexAxis: "y" });
    }
  } catch (error) {
    console.error("Could not render admin dashboard charts:", error);
    document.querySelectorAll(".admin-chart-wrap").forEach((wrap) => {
      const canvas = wrap.querySelector("canvas");
      const empty = wrap.querySelector(".admin-chart-empty");
      wrap.classList.remove("is-loading");
      if (canvas) canvas.hidden = true;
      if (empty) {
        empty.hidden = false;
        empty.textContent = "Chart data could not be displayed.";
      }
    });
  }
});
