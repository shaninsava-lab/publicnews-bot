document.addEventListener("error", event => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.dataset.fallback) return;
  const generic = new URL("/publicnews-bot/images/news-card.svg", location.origin).href;
  if (image.src === generic) return;
  if (image.src === image.dataset.fallback) {
    image.src = generic;
    return;
  }
  image.src = image.dataset.fallback;
  image.alt = "Новостная карточка WORLD NEWS";
  const panel = image.closest(".card-art, .feature-main, .card, .story");
  if (panel && !panel.querySelector(".photo-label")) {
    const label = document.createElement("span");
    label.className = "photo-label";
    label.textContent = "Новостная карточка";
    panel.append(label);
  }
  const caption = image.closest("figure")?.querySelector("figcaption");
  if (caption) {
    caption.textContent = "Новостная карточка WORLD NEWS · Фото с места события недоступно";
  }
}, true);
