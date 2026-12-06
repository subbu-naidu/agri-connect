document.addEventListener("DOMContentLoaded", () => {
  const hero = document.querySelector(".produce-hero");
  const frame = document.querySelector(".hero-frame");
  const stage = document.querySelector("#hero-slider");
  const slideTemplate = document.querySelector("#hero-slide-template");
  const tabList = document.querySelector(".hero-tabs");
  const cta = document.querySelector("[data-hero-product-link]");
  const nextButton = hero && hero.querySelector(".hero-arrow-next");
  const previousButton = hero && hero.querySelector(".hero-arrow-prev");
  if (!hero || !frame || !stage || !slideTemplate || !tabList || !cta) return;

  const categoryColors = {
    fruits: "#F3DA8A",
    vegetables: "#B4D58A",
    grains: "#E8D19A",
    pulses: "#C9D99A",
    spices: "#F2AFA0",
    dairy: "#C5DDE0",
    other: "#C2B0DC",
  };
  const categorySymbols = {
    fruits: "produce-mango",
    vegetables: "produce-spinach",
    grains: "produce-grain",
    pulses: "produce-pulse",
    spices: "produce-spice",
    dairy: "produce-dairy",
    other: "produce-carrot",
  };
  const demoSlides = JSON.parse(document.querySelector("#hero-demo-slides")?.textContent || "[]")
    .map((item) => makeInfo(item, true));
  const pieces = [
    { layer: "hero", x: 720, y: 440, width: 500, rotation: 0, mirror: false, mobile: { x: 320, y: 330, width: 370 } },
    { layer: "fruit", x: 238, y: 275, width: 165, rotation: -17, mirror: false, mobile: { x: 68, y: 177, width: 112 } },
    { layer: "fruit", x: 1190, y: 260, width: 170, rotation: 19, mirror: true, mobile: { x: 567, y: 188, width: 108 } },
    { layer: "fruit", x: 220, y: 590, width: 145, rotation: 12, mirror: true, mobile: { x: 74, y: 445, width: 96 } },
    { layer: "fruit", x: 1190, y: 595, width: 156, rotation: -13, mirror: false, mobile: { x: 567, y: 433, width: 101 } },
    { layer: "fruit", x: 935, y: 695, width: 132, rotation: 9, mirror: true, mobile: { x: 493, y: 516, width: 90 } },
    { layer: "corner", x: -55, y: 760, width: 410, rotation: 15, mirror: false, mobile: { x: -39, y: 533, width: 195 } },
    { layer: "corner", x: 1455, y: 5, width: 410, rotation: -16, mirror: true, mobile: { x: 664, y: 4, width: 190 } },
  ];
  const layerFactors = { word: 0.4, shadow: 0.3, hero: 0.15, fruit: 0.55, corner: 0.75 };
  const coveragePoints = [
    [0, 0], [.031, .006], [.134, .012], [.206, .023], [.278, .047],
    [.34, .07], [.412, .105], [.485, .158], [.546, .246], [.583, .55],
    [.62, .825], [.69, .9], [.79, .94], [.85, .956], [.93, .975], [1, 1],
  ];
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const entranceElements = Array.from(hero.querySelectorAll(".hero-entrance"));
  const warnedImageUrls = new Set();
  let slides = Array.from(stage.querySelectorAll("[data-produce-slide]"));
  let produce = slides.map(infoFromSlide);
  let tabs = [];
  let indicator = tabList.querySelector(".hero-tab-indicator");
  let activeIndex = 0;
  let transitioning = false;
  let lastInteraction = Date.now();
  let resizeTimer = 0;
  let pointerStart = null;
  let pendingProducts = null;
  let resizePending = false;
  let fetchInFlight = false;

  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const isMobileLayout = () => window.innerWidth <= 820 || window.matchMedia("(orientation: portrait)").matches;
  const currentFrameWidth = () => isMobileLayout() ? 640 : 1440;
  const currentScale = () => {
    if (isMobileLayout()) {
      return Math.max(.05, Math.min(window.innerWidth / 640, (window.innerHeight - 200) / 620));
    }
    return Math.max(.05, Math.min(window.innerWidth / 1440, window.innerHeight / 900));
  };

  function categoryKey(category) {
    const key = String(category || "").trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(categoryColors, key) ? key : "other";
  }

  function displayName(name) {
    const cleanName = String(name || "Produce").trim() || "Produce";
    return cleanName.length > 18 ? `${cleanName.slice(0, 17).trimEnd()}…` : cleanName;
  }

  function makeInfo(item, isDemo = false) {
    const category = String(item.category || "Other");
    const key = isDemo ? String(item.key) : String(item.id);
    const id = isDemo ? null : Number(item.id);
    const fullName = String(item.product_name || "Produce");
    const normalizedCategory = categoryKey(category);
    return {
      key,
      id,
      fullName,
      label: displayName(fullName),
      category,
      categoryKey: normalizedCategory,
      color: categoryColors[normalizedCategory],
      symbol: item.symbol || categorySymbols[normalizedCategory],
      price: isDemo ? null : Number(item.price),
      unit: isDemo ? "" : String(item.unit || ""),
      quantity: isDemo ? null : Number(item.quantity),
      location: isDemo ? "" : String(item.location || ""),
      imageUrl: isDemo ? null : String(item.image_url || ""),
      cutoutUrl: isDemo ? null : String(item.cutout_url || ""),
      detailsUrl: isDemo ? "" : String(item.details_url || ""),
      updatedAt: isDemo ? "" : String(item.updated_at || ""),
      isDemo,
      isSample: isDemo || Boolean(item.is_demo),
    };
  }

  function infoFromSlide(slide) {
    const data = slide.dataset;
    return makeInfo({
      key: data.slideKey,
      id: data.productId,
      product_name: data.productName,
      category: data.category,
      symbol: data.symbol,
      price: data.price,
      unit: data.unit,
      quantity: data.quantity,
      location: data.location,
      image_url: data.imageUrl,
      cutout_url: data.cutoutUrl,
      details_url: data.detailsUrl,
      updated_at: data.updatedAt,
      is_demo: data.sample === "true",
    }, data.demo === "true");
  }

  function setScale() {
    const scale = currentScale();
    document.documentElement.style.setProperty("--hero-u", String(scale));
    document.documentElement.style.setProperty("--hero-n", isMobileLayout() ? "1" : String(clamp(scale, .5, 1.3)));
    frame.dataset.layout = isMobileLayout() ? "mobile" : "desktop";
  }

  function safeLocalUrl(value) {
    if (!value) return null;
    try {
      const url = new URL(value, window.location.origin);
      return url.origin === window.location.origin ? url.href : null;
    } catch {
      return null;
    }
  }

  function svgArt(info) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 240 240");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#${info.symbol}`);
    svg.append(use);
    return svg;
  }

  function warnImageFailure(url) {
    if (warnedImageUrls.has(url)) return;
    warnedImageUrls.add(url);
    console.warn("[AgriConnect hero] A product photo could not be loaded; using its category illustration.");
  }

  function productArt(info, isMain, isActive) {
    const art = document.createElement("div");
    art.className = "hero-art";
    const cutoutUrl = safeLocalUrl(info.cutoutUrl);
    const originalUrl = safeLocalUrl(info.imageUrl);
    const imageUrl = cutoutUrl || originalUrl;
    if (!imageUrl) {
      art.append(svgArt(info));
      return art;
    }

    art.classList.add("hero-image-art", cutoutUrl ? "is-cutout" : "is-original");
    const image = document.createElement("img");
    image.alt = isMain ? info.fullName : "";
    image.width = 720;
    image.height = 720;
    image.decoding = "async";
    image.loading = isMain && isActive ? "eager" : "lazy";
    if (isMain && isActive) image.fetchPriority = "high";
    image.src = imageUrl;
    image.addEventListener("error", () => {
      if (cutoutUrl && originalUrl && cutoutUrl !== originalUrl) {
        art.classList.remove("is-cutout");
        art.classList.add("is-original");
        image.src = originalUrl;
        image.onerror = () => {
          warnImageFailure(image.src);
          art.classList.remove("hero-image-art", "is-original");
          image.remove();
          art.append(svgArt(info));
        };
        return;
      }
      warnImageFailure(image.src);
      art.classList.remove("hero-image-art", "is-cutout", "is-original");
      image.remove();
      art.append(svgArt(info));
    }, { once: true });
    art.append(image);
    return art;
  }

  function updateProductMeta(meta, info) {
    const text = document.createElement("span");
    if (info.isDemo) {
      text.textContent = "Sample produce";
    } else {
      const price = Number.isFinite(info.price) ? new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(info.price) : "";
      const quantity = Number.isFinite(info.quantity) ? new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(info.quantity) : "";
      text.textContent = `${info.isSample ? "SAMPLE · illustrative price · " : ""}₹${price}/${info.unit} · ${quantity} ${info.unit} · ${info.location}`;
    }
    meta.replaceChildren(text);
  }

  function createSlide(info, index, slide = null) {
    const element = slide || slideTemplate.content.firstElementChild.cloneNode(true);
    element.className = `hero-slide${index === activeIndex ? " is-active" : ""}`;
    element.dataset.produceSlide = "";
    element.dataset.slideKey = info.key;
    element.dataset.productId = info.id == null ? "" : String(info.id);
    element.dataset.productName = info.fullName;
    element.dataset.category = info.categoryKey;
    element.dataset.symbol = info.symbol;
    element.dataset.price = info.price == null ? "" : String(info.price);
    element.dataset.unit = info.unit;
    element.dataset.quantity = info.quantity == null ? "" : String(info.quantity);
    element.dataset.location = info.location;
    element.dataset.imageUrl = info.imageUrl || "";
    element.dataset.cutoutUrl = info.cutoutUrl || "";
    element.dataset.detailsUrl = info.detailsUrl || "";
    element.dataset.updatedAt = info.updatedAt || "";
    element.dataset.demo = String(info.isDemo);
    element.dataset.sample = String(info.isSample);
    element.style.setProperty("--slide-color", info.color);
    element.style.clipPath = "";
    element.style.zIndex = "";
    element.setAttribute("aria-label", `${index + 1} of ${produce.length}: ${info.fullName}`);
    element.setAttribute("aria-hidden", String(index !== activeIndex));

    const word = element.querySelector(".hero-word");
    word.textContent = info.label;
    updateProductMeta(element.querySelector("[data-hero-meta]"), info);

    const mainPiece = element.querySelector("[data-hero-piece]");
    mainPiece.dataset.itemIndex = "0";
    mainPiece.querySelector(".hero-art").replaceWith(productArt(info, true, index === activeIndex));
    const fruitLayer = element.querySelector('[data-layer="fruit"]');
    const cornerLayer = element.querySelector('[data-layer="corner"]');
    const shadowLayer = element.querySelector('[data-layer="shadow"]');
    fruitLayer.replaceChildren();
    cornerLayer.replaceChildren();
    shadowLayer.querySelectorAll(".hero-shadow-piece").forEach((shadow) => shadow.remove());

    pieces.forEach((piece, pieceIndex) => {
      const geometry = isMobileLayout() && piece.mobile ? piece.mobile : piece;
      const outer = piece.layer === "hero" ? mainPiece : document.createElement("div");
      if (piece.layer !== "hero") {
        outer.className = `hero-piece ${piece.layer === "corner" ? "hero-piece-corner" : "hero-piece-float"}`;
        const bob = document.createElement("div");
        bob.className = "hero-bob";
        bob.append(productArt(info, false, false));
        outer.append(bob);
        (piece.layer === "corner" ? cornerLayer : fruitLayer).append(outer);
      }
      outer.style.left = `${geometry.x}px`;
      outer.style.top = `${geometry.y}px`;
      outer.style.width = `${geometry.width}px`;
      outer.style.transform = `translate(-50%, -50%) rotate(${geometry.rotation}deg) scaleX(${geometry.mirror ? -1 : 1})`;
      if (piece.layer === "fruit") {
        const bob = outer.querySelector(".hero-bob");
        bob.style.setProperty("--bob-duration", `${(3.2 + Math.random() * 1.8).toFixed(2)}s`);
        bob.style.setProperty("--bob-delay", `${(-Math.random() * 5).toFixed(2)}s`);
      }

      const shadow = document.createElement("span");
      shadow.className = `hero-shadow hero-shadow-piece${piece.layer === "hero" ? " hero-shadow-main" : ""}`;
      shadow.style.left = `${geometry.x}px`;
      shadow.style.top = `${geometry.y + geometry.width * (piece.layer === "hero" ? .47 : .42)}px`;
      shadow.style.width = `${geometry.width * (piece.layer === "hero" ? .66 : .76)}px`;
      shadow.style.height = `${Math.max(14, geometry.width * .075)}px`;
      shadow.dataset.pieceIndex = String(pieceIndex);
      shadowLayer.append(shadow);
    });

    const heroPiece = pieces[0];
    const heroGeometry = isMobileLayout() ? heroPiece.mobile : heroPiece;
    mainPiece.style.left = `${heroGeometry.x}px`;
    mainPiece.style.top = `${heroGeometry.y}px`;
    mainPiece.style.width = `${heroGeometry.width}px`;
    mainPiece.style.transform = `translate(-50%, -50%) rotate(${heroGeometry.rotation}deg) scaleX(${heroGeometry.mirror ? -1 : 1})`;
    fitWord(element, info.label);
    return element;
  }

  function fitWord(slide, label) {
    const word = slide.querySelector(".hero-word");
    if (!word) return;
    const frameWidth = currentFrameWidth();
    const maxWidth = frameWidth * .92;
    const fontSize = 445;
    const canvas = fitWord.canvas || (fitWord.canvas = document.createElement("canvas"));
    const context = canvas.getContext("2d");
    if (!context) return;
    context.font = `700 ${fontSize}px Poppins, ui-sans-serif, system-ui, sans-serif`;
    const textWidth = context.measureText(label).width + label.length * fontSize * .015;
    const designSize = Math.min(fontSize, fontSize * maxWidth / textWidth);
    word.style.fontSize = `${designSize}px`;
    word.style.letterSpacing = `${designSize < fontSize ? -Math.min(50, (fontSize - designSize) * .32) : -26}px`;
    word.style.maxWidth = isMobileLayout()
      ? `${(window.innerWidth * .92) / currentScale()}px`
      : "";
  }

  function updateProductPreload() {
    const href = safeLocalUrl(produce[0] && (produce[0].cutoutUrl || produce[0].imageUrl));
    const existing = document.querySelector("link[data-hero-product-preload]");
    if (existing && existing.href === href) return;
    if (existing) existing.remove();
    if (!href) return;
    const preload = document.createElement("link");
    preload.rel = "preload";
    preload.as = "image";
    preload.href = href;
    preload.dataset.heroProductPreload = "";
    document.head.append(preload);
  }

  function updateCallToAction() {
    const current = produce[activeIndex];
    const label = cta.querySelector("[data-hero-cta-label]");
    if (!current || !label) return;
    if (current.isDemo) {
      cta.href = hero.dataset.farmerSignupUrl;
      label.textContent = "Join as Farmer";
    } else {
      cta.href = safeLocalUrl(current.detailsUrl) || hero.dataset.marketplaceUrl;
      label.textContent = "View product";
    }
  }

  function rebuildTabs() {
    tabs = [];
    indicator = tabList.querySelector(".hero-tab-indicator") || document.createElement("span");
    indicator.className = "hero-tab-indicator";
    indicator.setAttribute("aria-hidden", "true");
    const fragment = document.createDocumentFragment();
    produce.forEach((info) => {
      const tab = document.createElement("button");
      tab.className = "hero-tab";
      tab.type = "button";
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", "hero-slider");
      tab.setAttribute("aria-label", info.fullName);
      tab.title = info.fullName;
      tab.dataset.produceTab = info.key;
      const label = document.createElement("span");
      label.textContent = produce.length > 5
        ? "•"
        : info.fullName.length > 11 ? `${info.fullName.slice(0, 10).trimEnd()}…` : info.fullName;
      tab.append(label);
      fragment.append(tab);
      tabs.push(tab);
    });
    fragment.append(indicator);
    tabList.replaceChildren(fragment);
    tabList.classList.toggle("is-many", produce.length > 5);
    tabList.hidden = produce.length <= 1;
    if (nextButton) nextButton.hidden = produce.length <= 1;
    if (previousButton) previousButton.hidden = produce.length <= 1;
    updateTabs();
  }

  function updateTabs() {
    tabs.forEach((tab, index) => {
      const selected = index === activeIndex;
      tab.classList.toggle("is-active", selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      if (selected) tab.setAttribute("aria-current", "true");
      else tab.removeAttribute("aria-current");
    });
    const activeTab = tabs[activeIndex];
    if (activeTab && indicator) {
      indicator.style.setProperty("--tab-x", `${activeTab.offsetLeft}px`);
      indicator.style.setProperty("--tab-width", `${activeTab.offsetWidth}px`);
      if (tabList.classList.contains("is-many")) {
        const right = activeTab.offsetLeft + activeTab.offsetWidth;
        if (right > tabList.scrollLeft + tabList.clientWidth) {
          tabList.scrollLeft = right - tabList.clientWidth;
        } else if (activeTab.offsetLeft < tabList.scrollLeft) {
          tabList.scrollLeft = activeTab.offsetLeft;
        }
      }
    }
  }

  function setEntranceDelays() {
    entranceElements.forEach((element, index) => {
      element.style.setProperty("--entrance-delay", `${250 + index * 80}ms`);
    });
  }

  function noteInteraction() {
    lastInteraction = Date.now();
  }

  function easeOutQuad(value) {
    const progress = clamp(value, 0, 1);
    return 1 - (1 - progress) * (1 - progress);
  }

  function coverageAt(progress) {
    for (let index = 1; index < coveragePoints.length; index += 1) {
      const [endTime, endCoverage] = coveragePoints[index];
      if (progress <= endTime) {
        const [startTime, startCoverage] = coveragePoints[index - 1];
        const ratio = clamp((progress - startTime) / (endTime - startTime), 0, 1);
        const smooth = ratio * ratio * (3 - 2 * ratio);
        return startCoverage + (endCoverage - startCoverage) * smooth;
      }
    }
    return 1;
  }

  function layerElements(slide) {
    return {
      word: slide.querySelector('[data-layer="word"]'),
      shadow: slide.querySelector('[data-layer="shadow"]'),
      hero: slide.querySelector('[data-layer="hero"]'),
      fruit: slide.querySelector('[data-layer="fruit"]'),
      corner: slide.querySelector('[data-layer="corner"]'),
    };
  }

  function setLayerOffsets(slide, offsetForLayer) {
    const layers = layerElements(slide);
    Object.keys(layerFactors).forEach((name) => {
      if (layers[name]) layers[name].style.transform = `translate3d(${offsetForLayer(name)}px, 0, 0)`;
    });
  }

  function clearLayerOffsets(slide) {
    Object.values(layerElements(slide)).forEach((layer) => {
      if (layer) layer.style.transform = "";
    });
  }

  function applyPendingUpdates() {
    if (pendingProducts) {
      const latest = pendingProducts;
      pendingProducts = null;
      applyProductList(latest);
    }
    if (resizePending && !transitioning) {
      resizePending = false;
      setScale();
      updateSlidesAfterResize();
    }
  }

  function finishTransition(outgoing, incoming, nextIndex) {
    outgoing.classList.remove("is-outgoing");
    outgoing.style.clipPath = "";
    outgoing.style.zIndex = "";
    outgoing.setAttribute("aria-hidden", "true");
    clearLayerOffsets(outgoing);
    incoming.classList.remove("is-incoming");
    incoming.classList.add("is-active");
    incoming.setAttribute("aria-hidden", "false");
    incoming.style.zIndex = "";
    clearLayerOffsets(incoming);
    activeIndex = nextIndex;
    hero.style.backgroundColor = produce[activeIndex].color;
    transitioning = false;
    updateTabs();
    updateCallToAction();
    applyPendingUpdates();
  }

  function changeSlide(nextIndex, direction, isUserAction) {
    if (isUserAction) noteInteraction();
    if (transitioning || produce.length <= 1) return;
    const normalizedIndex = (nextIndex + produce.length) % produce.length;
    if (normalizedIndex === activeIndex) return;
    const outgoing = slides[activeIndex];
    const incoming = slides[normalizedIndex];
    if (!outgoing || !incoming) return;
    transitioning = true;
    incoming.classList.remove("is-active");
    incoming.classList.add("is-incoming");
    incoming.style.zIndex = "1";
    outgoing.classList.add("is-outgoing");
    outgoing.style.zIndex = "2";
    updateTabsFor(normalizedIndex);

    if (reducedMotion.matches) {
      finishTransition(outgoing, incoming, normalizedIndex);
      return;
    }

    const startTime = performance.now();
    const frameWidth = currentFrameWidth();
    const update = (now) => {
      const t = clamp((now - startTime) / 970, 0, 1);
      const coverage = coverageAt(t);
      const clipping = coverage * 100;
      outgoing.style.clipPath = direction > 0
        ? `inset(0 ${clipping}% 0 0)`
        : `inset(0 0 0 ${clipping}%)`;
      setLayerOffsets(outgoing, () => -direction * coverage * .14 * frameWidth);
      const incomingProgress = easeOutQuad((t - .5) / .42);
      setLayerOffsets(incoming, (name) => direction * (1 - incomingProgress) * layerFactors[name] * frameWidth);
      if (t < 1) {
        window.requestAnimationFrame(update);
        return;
      }
      finishTransition(outgoing, incoming, normalizedIndex);
    };
    window.requestAnimationFrame(update);
  }

  function updateTabsFor(index) {
    tabs.forEach((tab, tabIndex) => {
      const selected = tabIndex === index;
      tab.classList.toggle("is-active", selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      if (selected) tab.setAttribute("aria-current", "true");
      else tab.removeAttribute("aria-current");
    });
    const activeTab = tabs[index];
    if (activeTab && indicator) {
      indicator.style.setProperty("--tab-x", `${activeTab.offsetLeft}px`);
      indicator.style.setProperty("--tab-width", `${activeTab.offsetWidth}px`);
    }
  }

  function nextSlide() {
    changeSlide(activeIndex + 1, 1, true);
  }

  function previousSlide() {
    changeSlide(activeIndex - 1, -1, true);
  }

  function updateSlidesAfterResize() {
    if (transitioning) {
      resizePending = true;
      return;
    }
    slides = produce.map((info, index) => createSlide(info, index, slides[index]));
    stage.replaceChildren(...slides);
    updateTabs();
  }

  function productListSignature(items) {
    return JSON.stringify(items.map((item) => [
      item.key, item.fullName, item.category, item.price, item.unit, item.quantity,
      item.location, item.imageUrl, item.cutoutUrl, item.detailsUrl, item.updatedAt,
    ]));
  }

  function applyProductList(nextProducts) {
    if (transitioning) {
      pendingProducts = nextProducts;
      return;
    }
    if (productListSignature(produce) === productListSignature(nextProducts)) return;

    const currentKey = produce[activeIndex] && produce[activeIndex].key;
    const oldSlides = new Map(slides.map((slide) => [slide.dataset.slideKey, slide]));
    const keptIndex = nextProducts.findIndex((item) => item.key === currentKey);
    activeIndex = keptIndex >= 0 ? keptIndex : 0;
    produce = nextProducts;
    slides = produce.map((info, index) => createSlide(info, index, oldSlides.get(info.key)));
    stage.replaceChildren(...slides);
    hero.style.backgroundColor = produce[activeIndex].color;
    rebuildTabs();
    updateCallToAction();
    updateProductPreload();
  }

  function apiProductToInfo(item) {
    if (!item || !Number.isInteger(Number(item.id)) || typeof item.product_name !== "string") {
      return null;
    }
    return makeInfo(item);
  }

  async function refreshProducts() {
    if (fetchInFlight) return;
    fetchInFlight = true;
    try {
      const response = await fetch(hero.dataset.productsUrl, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (!payload || !Array.isArray(payload.products)) {
        throw new Error("The hero-products response was invalid.");
      }
      const productsFromApi = payload.products.slice(0, 8).map(apiProductToInfo);
      if (productsFromApi.some((product) => product === null)) {
        throw new Error("The hero-products response contained an invalid listing.");
      }
      applyProductList(productsFromApi.length ? productsFromApi : demoSlides);
    } catch (error) {
      console.warn(`[AgriConnect hero] Could not refresh product slides (${error.message || "request failed"}).`);
    } finally {
      fetchInFlight = false;
    }
  }

  tabList.addEventListener("click", (event) => {
    const tab = event.target.closest("[data-produce-tab]");
    if (!tab) return;
    const index = tabs.indexOf(tab);
    if (index >= 0) changeSlide(index, index > activeIndex ? 1 : -1, true);
  });
  if (nextButton) nextButton.addEventListener("click", nextSlide);
  if (previousButton) previousButton.addEventListener("click", previousSlide);
  hero.addEventListener("focusin", noteInteraction);

  document.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target instanceof HTMLElement && (
      event.target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)
    )) return;
    if (event.key === "ArrowRight") {
      event.preventDefault();
      nextSlide();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      previousSlide();
    }
  });

  stage.addEventListener("pointerdown", (event) => {
    if (event.isPrimary) pointerStart = { x: event.clientX, y: event.clientY };
  });
  stage.addEventListener("pointerup", (event) => {
    if (!pointerStart || !event.isPrimary) return;
    const deltaX = event.clientX - pointerStart.x;
    const deltaY = event.clientY - pointerStart.y;
    pointerStart = null;
    if (Math.abs(deltaX) > 45 && Math.abs(deltaX) > Math.abs(deltaY)) {
      if (deltaX < 0) nextSlide();
      else previousSlide();
    }
  });
  stage.addEventListener("pointercancel", () => { pointerStart = null; });

  window.addEventListener("resize", () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      if (transitioning) {
        resizePending = true;
        return;
      }
      setScale();
      updateSlidesAfterResize();
    }, 60);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") {
      pointerStart = null;
      return;
    }
    void refreshProducts();
  });
  window.setInterval(() => {
    if (document.visibilityState !== "visible" || transitioning || produce.length <= 1) return;
    if (Date.now() - lastInteraction < 6000) return;
    changeSlide(activeIndex + 1, 1, false);
  }, 2600);
  window.setInterval(() => {
    if (document.visibilityState === "visible") void refreshProducts();
  }, 60000);

  function showOpeningSequence() {
    setEntranceDelays();
    if (reducedMotion.matches) {
      hero.classList.add("hero-ready");
      return Promise.resolve();
    }
    transitioning = true;
    const firstSlide = slides[0];
    const layers = layerElements(firstSlide);
    const frameWidth = currentFrameWidth();
    const animations = Object.keys(layerFactors).map((name) => {
      const layer = layers[name];
      if (!layer) return Promise.resolve();
      const startX = layerFactors[name] * frameWidth;
      const animation = layer.animate(
        [{ transform: `translate3d(${startX}px, 0, 0)` }, { transform: "translate3d(0, 0, 0)" }],
        { duration: 900, easing: "cubic-bezier(.22,.8,.3,1)", fill: "both" }
      );
      return animation.finished.catch(() => {}).then(() => {
        animation.cancel();
        layer.style.transform = "";
      });
    });
    hero.classList.add("hero-ready");
    return Promise.all(animations).then(() => {
      transitioning = false;
      clearLayerOffsets(firstSlide);
      applyPendingUpdates();
    });
  }

  setScale();
  slides = produce.map((info, index) => createSlide(info, index, slides[index]));
  stage.replaceChildren(...slides);
  rebuildTabs();
  updateCallToAction();
  updateProductPreload();
  document.documentElement.classList.add("hero-js-ready");
  const fontsReady = document.fonts.ready.catch(() => {});
  const readiness = Promise.allSettled([fontsReady, refreshProducts()]);
  void Promise.race([
    readiness,
    new Promise((resolve) => window.setTimeout(resolve, 3000)),
  ]).then(() => {
    produce.forEach((info, index) => fitWord(slides[index], info.label));
    return showOpeningSequence();
  });
  void fontsReady.then(() => {
    produce.forEach((info, index) => fitWord(slides[index], info.label));
  });
});
