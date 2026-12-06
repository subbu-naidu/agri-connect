(() => {
  document.querySelectorAll("[data-product-cost-form]").forEach((form) => {
    const method = form.querySelector("[name='cost_method']");
    const simple = form.querySelector("[data-simple-cost]");
    const itemized = form.querySelector("[data-itemized-costs]");
    const rows = form.querySelector("[data-cost-rows]");
    const addButton = form.querySelector("[data-add-cost-row]");
    if (!method || !simple || !itemized) return;

    const updateMethod = () => {
      const useItemized = method.value === "itemized";
      simple.hidden = useItemized;
      itemized.hidden = !useItemized;
    };
    method.addEventListener("change", updateMethod);
    updateMethod();

    if (addButton && rows) {
      addButton.addEventListener("click", () => {
        const row = rows.querySelector(".cost-entry-row");
        if (!row) return;
        const clone = row.cloneNode(true);
        clone.querySelectorAll("input").forEach((input) => { input.value = ""; });
        const select = clone.querySelector("select");
        if (select) select.selectedIndex = 0;
        rows.appendChild(clone);
      });
    }

    form.addEventListener("click", (event) => {
      const button = event.target.closest(".cost-row-remove");
      if (!button || !rows || !rows.contains(button)) return;
      const row = button.closest(".cost-entry-row");
      if (rows.querySelectorAll(".cost-entry-row").length > 1) {
        row.remove();
      } else {
        row.querySelectorAll("input").forEach((input) => { input.value = ""; });
        const select = row.querySelector("select");
        if (select) select.selectedIndex = 0;
      }
    });
  });
})();
