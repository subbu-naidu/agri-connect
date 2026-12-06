document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".main-nav");
  if (toggle && nav) {
    const closeMenu = () => {
      toggle.setAttribute("aria-expanded", "false");
      toggle.setAttribute("aria-label", "Open navigation");
      nav.classList.remove("nav-open");
    };
    toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!expanded));
      toggle.setAttribute("aria-label", expanded ? "Open navigation" : "Close navigation");
      nav.classList.toggle("nav-open", !expanded);
    });
    nav.addEventListener("click", (event) => {
      if (event.target.closest("a")) closeMenu();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
        closeMenu();
        toggle.focus();
      }
    });
  }

  const heroToggle = document.querySelector(".hero-menu-toggle");
  const heroNav = document.querySelector("#hero-account-links");
  if (heroToggle && heroNav) {
    const closeHeroMenu = () => {
      heroToggle.setAttribute("aria-expanded", "false");
      heroToggle.setAttribute("aria-label", "Open homepage navigation");
      heroNav.classList.remove("is-open");
    };
    heroToggle.addEventListener("click", () => {
      const expanded = heroToggle.getAttribute("aria-expanded") === "true";
      heroToggle.setAttribute("aria-expanded", String(!expanded));
      heroToggle.setAttribute("aria-label", expanded ? "Open homepage navigation" : "Close homepage navigation");
      heroNav.classList.toggle("is-open", !expanded);
    });
    heroNav.addEventListener("click", (event) => {
      if (event.target.closest("a")) closeHeroMenu();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && heroToggle.getAttribute("aria-expanded") === "true") {
        closeHeroMenu();
        heroToggle.focus();
      }
    });
  }

  document.addEventListener("click", (event) => {
    const choice = event.target.closest("[data-product-suggestion]");
    if (!choice) return;
    const form = choice.closest("form");
    const nameInput = form && form.querySelector('input[name="product_name"]');
    const categorySelect = form && form.querySelector('select[name="category"]');
    if (nameInput) nameInput.value = choice.dataset.productSuggestion;
    if (categorySelect) categorySelect.value = choice.dataset.suggestionCategory;
  });

  document.querySelectorAll(".password-toggle").forEach((button) => {
    button.addEventListener("click", () => {
      const input = button.parentElement.querySelector("input");
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
      button.setAttribute(
        "aria-label",
        `${show ? "Hide" : "Show"} ${input.name.replaceAll("_", " ")}`
      );
      const icon = button.querySelector("i");
      if (icon) icon.className = `fa-regular ${show ? "fa-eye-slash" : "fa-eye"}`;
    });
  });

  document.querySelectorAll("[data-loading-form]").forEach((form) => {
    form.addEventListener("submit", () => {
      const submit = form.querySelector('button[type="submit"]');
      if (!submit) return;
      submit.disabled = true;
      if (submit.dataset.loadingLabel) {
        submit.textContent = submit.dataset.loadingLabel;
      }
      window.setTimeout(() => { submit.disabled = false; }, 12000);
    });
  });

  const imageInput = document.querySelector("#product-image");
  const previewWrap = document.querySelector("#image-preview-wrap");
  const preview = document.querySelector("#image-preview");
  const analysis = document.querySelector("#image-analysis");
  const productName = document.querySelector("#product-name");
  const suggestion = document.querySelector("#ai-suggestion");
  if (imageInput && previewWrap && preview && analysis) {
    imageInput.addEventListener("change", async () => {
      const file = imageInput.files && imageInput.files[0];
      const listingForm = imageInput.closest("form");
      let analysisId = listingForm && listingForm.querySelector('input[name="analysis_id"]');
      if (analysisId) analysisId.value = "";
      if (!file) {
        previewWrap.hidden = true;
        return;
      }
      if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024) {
        analysis.textContent = "Choose a JPEG, PNG, or WebP image smaller than 5 MB.";
        previewWrap.hidden = false;
        return;
      }
      preview.src = URL.createObjectURL(file);
      previewWrap.hidden = false;
      analysis.textContent = "Checking image… detection may take a moment.";
      const formData = new FormData();
      formData.append("image", file);
      try {
        const response = await fetch("/api/ai/analyze", {
          method: "POST",
          headers: { "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content },
          body: formData,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Image analysis failed.");
        if (!analysisId && listingForm) {
          analysisId = document.createElement("input");
          analysisId.type = "hidden";
          analysisId.name = "analysis_id";
          listingForm.append(analysisId);
        }
        if (analysisId) analysisId.value = result.analysis_id;
        const suggestionText = result.detected_class
          ? `Possible match: ${result.detected_class} (${Math.round(result.confidence * 100)}% confidence). Confirm manually.`
          : `${result.detection_message}${result.confidence == null ? "" : ` Top confidence: ${Math.round(result.confidence * 100)}%.`}`;
        if (result.detected_class && productName && !productName.value.trim()) {
          productName.value = result.detected_class;
        }
        const categorySelect = listingForm && listingForm.querySelector('select[name="category"]');
        if (result.suggested_category && categorySelect && !categorySelect.value) {
          categorySelect.value = result.suggested_category;
        }
        if (suggestion) suggestion.textContent = suggestionText;
        if (suggestion && result.suggestions && result.suggestions.length) {
          const choices = document.createElement("div");
          choices.className = "ai-suggestion-list";
          result.suggestions.forEach((item) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "ai-suggestion-choice";
            button.dataset.productSuggestion = item.label;
            button.dataset.suggestionCategory = item.category;
            button.textContent = `${item.label}${item.count > 1 ? ` (${item.count} detected)` : ""}`;
            choices.append(button);
          });
          suggestion.append(choices);
        }
        const quality = `${result.quality.mode.replaceAll("_", " ")}: ${result.quality.message} ${result.quality.warning}`;
        analysis.innerHTML = "";
        const detected = document.createElement("p");
        detected.textContent = suggestionText;
        const disclaimer = document.createElement("p");
        disclaimer.textContent = `${quality} ${result.visual_screening.note} Dark pixels: ${result.visual_screening.dark_pixel_percent}%; brown pixels: ${result.visual_screening.brown_pixel_percent}%.`;
        analysis.append(detected, disclaimer);
        if (result.processed_image) {
          const processed = document.createElement("img");
          processed.src = result.processed_image;
          processed.alt = "AI-annotated image preview";
          processed.width = 800;
          processed.height = 800;
          processed.loading = "lazy";
          processed.className = "processed-preview";
          analysis.append(processed);
        }
        (result.crops || []).forEach((cropUrl, index) => {
          const crop = document.createElement("img");
          crop.src = cropUrl;
          crop.alt = `Detected object crop ${index + 1}`;
          crop.width = 160;
          crop.height = 140;
          crop.loading = "lazy";
          crop.className = "processed-preview";
          analysis.append(crop);
        });
      } catch (error) {
        analysis.textContent = `${error.message} You can still add your photo and choose details yourself.`;
      }
    });
  }
});
