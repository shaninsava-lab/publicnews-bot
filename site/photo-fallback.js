document.addEventListener("error", event => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.dataset.fallback || image.src === image.dataset.fallback) return;
  image.src = image.dataset.fallback;
  image.alt = "Иллюстративное фото к новости";
  const panel = image.closest(".card-art, .feature-main, .card, .story");
  if (panel && !panel.querySelector(".photo-label")) {
    const label = document.createElement("span");
    label.className = "photo-label";
    label.textContent = "Иллюстративное фото";
    panel.append(label);
  }
  const caption = image.closest("figure")?.querySelector("figcaption");
  if (caption) {
    caption.textContent = "Иллюстративное фото — не место события · ";
    const link = document.createElement("a");
    link.href = image.dataset.fallbackCreditUrl || "https://commons.wikimedia.org/";
    link.textContent = image.dataset.fallbackCredit || "Wikimedia Commons";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    caption.append(link);
  }
}, true);
