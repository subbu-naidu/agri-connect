document.addEventListener("DOMContentLoaded", () => {
  const source = document.getElementById("farmer-finance-chart-data");
  if (source && window.Chart) {
    try {
      const data = JSON.parse(source.textContent);
      const colors = ["#1b5e20", "#c8a45c", "#62766a", "#b42318", "#88a374", "#637fa2", "#a9b5aa"];
      const baseOptions = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: "#59665c", font: { size: 10 } } },
          tooltip: { backgroundColor: "#183622" },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: "#59665c", font: { size: 9 } } },
          y: { beginAtZero: true, grid: { color: "#edf1ed" }, ticks: { color: "#59665c", font: { size: 9 } } },
        },
      };
      const draw = (canvasId, labels, datasets, type, showLegend = datasets.length > 1) => {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        const empty = canvas.parentElement.querySelector(".profit-chart-empty");
        const hasData = datasets.some((dataset) => dataset.data.some((value) => value !== null && value !== 0));
        if (!labels.length || !hasData) {
          canvas.hidden = true;
          if (empty) empty.hidden = false;
          return;
        }
        if (empty) empty.hidden = true;
        new window.Chart(canvas, {
          type,
          data: { labels, datasets },
          options: {
            ...baseOptions,
            plugins: {
              ...baseOptions.plugins,
              legend: { ...baseOptions.plugins.legend, display: showLegend },
            },
            scales: type === "doughnut" ? undefined : baseOptions.scales,
          },
        });
      };

      draw("farmer-product-profit-chart", data.product_labels, [{
        label: "Realised profit or loss",
        data: data.profit_values,
        backgroundColor: data.profit_colors,
        borderRadius: 4,
      }], "bar", false);
      draw("farmer-monthly-chart", data.monthly_labels, [
        { label: "Agreed sales value", data: data.monthly_revenue, backgroundColor: "#6d8b72", borderRadius: 4 },
        { label: "Known cost of goods", data: data.monthly_cost, backgroundColor: "#c8a45c", borderRadius: 4 },
        { label: "Realised profit", data: data.monthly_profit, type: "line", borderColor: "#1b5e20", backgroundColor: "rgba(27,94,32,.1)", spanGaps: false, tension: .25 },
      ], "bar", true);
      draw("farmer-cost-chart", data.cost_breakdown.labels, [{
        label: "Itemized costs",
        data: data.cost_breakdown.values,
        backgroundColor: colors,
      }], "doughnut", true);
      draw("farmer-price-chart", data.price_labels, [
        { label: "Listed price", data: data.listed_prices, backgroundColor: "#6d8b72", borderRadius: 4 },
        { label: "Break-even price", data: data.break_even_prices, backgroundColor: "#c8a45c", borderRadius: 4 },
      ], "bar", true);
    } catch (error) {
      console.error("Could not render farmer finance charts:", error);
      document.querySelectorAll(".profit-chart-empty").forEach((empty) => {
        empty.hidden = false;
        empty.textContent = "Charts could not be displayed.";
      });
    }
  }

  const productSelect = document.querySelector("[data-what-if-product]");
  const priceInput = document.querySelector("[data-what-if-price]");
  const costInput = document.querySelector("[data-what-if-cost]");
  const quantityInput = document.querySelector("[data-what-if-quantity]");
  const result = document.querySelector("[data-what-if-result]");
  if (!productSelect || !priceInput || !costInput || !quantityInput || !result) return;

  const calculate = () => {
    const price = Number(priceInput.value);
    const cost = Number(costInput.value);
    const quantity = Number(quantityInput.value);
    if (!priceInput.value || !costInput.value || !Number.isFinite(price + cost + quantity) || quantity < 0) {
      result.textContent = "Add cost and choose a product to calculate a scenario.";
      return;
    }
    const perUnit = price - cost;
    const total = perUnit * quantity;
    result.textContent = `Projected ${perUnit < 0 ? "loss" : "profit"} per unit: ₹${perUnit.toFixed(2)}. Projected result for this unsold quantity: ₹${total.toFixed(2)}. Scenario only, not guaranteed.`;
    result.classList.toggle("profit-negative", total < 0);
    result.classList.toggle("profit-positive", total >= 0);
  };
  productSelect.addEventListener("change", () => {
    const option = productSelect.selectedOptions[0];
    if (!option || !option.value) return;
    priceInput.value = option.dataset.price || "";
    costInput.value = option.dataset.cost || "";
    quantityInput.value = option.dataset.quantity || "";
    calculate();
  });
  [priceInput, costInput, quantityInput].forEach((input) => input.addEventListener("input", calculate));
});
