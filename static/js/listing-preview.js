(() => {
  const preview = document.querySelector("[data-listing-hero-preview]");
  if (!preview) return;

  const art = preview.querySelector(".listing-preview-art");
  const image = preview.querySelector("[data-preview-image]");
  const placeholder = preview.querySelector("[data-preview-placeholder]");
  const namePreview = preview.querySelector("[data-preview-name]");
  const metaPreview = preview.querySelector("[data-preview-meta]");
  const notePreview = preview.querySelector("[data-preview-note]");
  const nameInput = document.querySelector("#product-name");
  const categoryInput = document.querySelector("#product-category");
  const priceInput = document.querySelector("#product-price");
  const quantityInput = document.querySelector("#product-quantity");
  const unitInput = document.querySelector("#product-unit");
  const locationInput = document.querySelector("#product-location");
  const fileInput = document.querySelector("#product-image");
  const costForm = document.querySelector(".product-form");
  const costMethod = costForm.querySelector("#cost-method");
  const costUnitInput = costForm.querySelector("#cost-per-unit");
  const costProfitPreviews = document.querySelectorAll("[data-cost-profit-preview]");
  const costWarnings = document.querySelectorAll("[data-cost-warning]");
  const originalImage = image.getAttribute("src") || "";
  const originalIsCutout = image.classList.contains("is-cutout");
  const originalNote = notePreview.textContent;
  let objectUrl = "";

  function updateText() {
    const fullName = nameInput.value.trim();
    const characters = Array.from(fullName);
    namePreview.textContent = characters.length > 18
      ? `${characters.slice(0, 18).join("")}…`
      : (fullName || "Your product name");
    image.alt = fullName || "Product photo preview";
    art.dataset.category = (categoryInput.value || "other").toLowerCase();

    const price = Number(priceInput.value);
    const quantity = Number(quantityInput.value);
    const unit = unitInput.value;
    if (priceInput.value && quantityInput.value && unit && Number.isFinite(price) && Number.isFinite(quantity)) {
      const location = locationInput.value.trim();
      metaPreview.textContent = `₹${priceInput.value}/${unit} · ${quantityInput.value} ${unit}${location ? ` · ${location}` : ""}`;
    } else {
      metaPreview.textContent = "Enter price and quantity to preview the listing details.";
    }

    const enteredPrice = Number(priceInput.value);
    let unitCost = null;
    if (costMethod.value === "simple" && costUnitInput.value !== "") {
      const value = Number(costUnitInput.value);
      if (Number.isFinite(value) && value >= 0) unitCost = value;
    } else if (costMethod.value === "itemized") {
      const total = Array.from(costForm.querySelectorAll("input[name='cost_amount']"))
        .reduce((sum, input) => sum + (Number(input.value) || 0), 0);
      const initialQuantity = Number(costForm.dataset.costQuantity);
      const denominator = costForm.dataset.existingProduct === "true"
        ? initialQuantity
        : Number(quantityInput.value);
      if (total > 0 && denominator > 0 && Number.isFinite(denominator)) {
        unitCost = total / denominator;
      }
    }
    if (unitCost === null || !Number.isFinite(enteredPrice) || enteredPrice <= 0) {
      costProfitPreviews.forEach((element) => { element.textContent = "Add cost to see profit."; });
      costWarnings.forEach((element) => { element.hidden = true; });
      return;
    }
    const profitPerUnit = enteredPrice - unitCost;
    const margin = profitPerUnit / enteredPrice * 100;
    const previewText = `Profit per unit ₹${profitPerUnit.toFixed(2)} · margin ${margin.toFixed(2)}% · break-even ₹${unitCost.toFixed(2)}`;
    costProfitPreviews.forEach((element) => { element.textContent = previewText; });
    if (profitPerUnit < 0) {
      const warning = `Listed price is below break-even. You would lose ₹${Math.abs(profitPerUnit).toFixed(2)} per unit at this price.`;
      costWarnings.forEach((element) => {
        element.textContent = warning;
        element.hidden = false;
      });
    } else {
      costWarnings.forEach((element) => { element.hidden = true; });
    }
  }

  function updateImage() {
    if (objectUrl) {
      URL.revokeObjectURL(objectUrl);
      objectUrl = "";
    }
    const file = fileInput.files && fileInput.files[0];
    if (file) {
      objectUrl = URL.createObjectURL(file);
      image.src = objectUrl;
      image.hidden = false;
      image.classList.remove("is-cutout");
      image.classList.add("is-original");
      if (placeholder) placeholder.hidden = true;
      notePreview.textContent = "Selected photo preview; a transparent cut-out is generated after saving when available.";
    } else if (originalImage) {
      image.src = originalImage;
      image.hidden = false;
      image.classList.toggle("is-cutout", originalIsCutout);
      image.classList.toggle("is-original", !originalIsCutout);
      if (placeholder) placeholder.hidden = true;
      notePreview.textContent = originalNote;
    } else {
      image.removeAttribute("src");
      image.hidden = true;
      image.classList.remove("is-original");
      if (placeholder) placeholder.hidden = false;
      notePreview.textContent = "Category artwork is used when no photo is added.";
    }
  }

  [nameInput, categoryInput, priceInput, quantityInput, unitInput, locationInput]
    .forEach((input) => input.addEventListener("input", updateText));
  costForm.addEventListener("input", updateText);
  costForm.addEventListener("change", updateText);
  costForm.addEventListener("click", (event) => {
    if (event.target.closest("[data-add-cost-row], .cost-row-remove")) {
      window.setTimeout(updateText, 0);
    }
  });
  categoryInput.addEventListener("change", updateText);
  fileInput.addEventListener("change", updateImage);
  window.addEventListener("pagehide", () => {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  }, { once: true });

  updateText();
})();
