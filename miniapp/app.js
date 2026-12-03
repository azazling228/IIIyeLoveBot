(() => {
  const telegram = window.Telegram?.WebApp;
  const main = document.getElementById("main");
  const toastNode = document.getElementById("toast");
  const photoCache = new Map();
  const mediaCache = new Map();
  const themeStorageKey = "shue-miniapp-theme";
  const visualThemeStorageKey = "shue-miniapp-visual-theme";
  const state = {
    tab: "feed",
    profile: null,
    likes: [],
    partner: null,
    messages: [],
    poll: null,
    me: null,
    pendingFile: null,
    quiz: null,
    quizGender: "all",
    nativeBackAction: null,
  };

  applyTheme(
    localStorage.getItem(themeStorageKey)
      || (telegram?.colorScheme === "light" ? "light" : "dark"),
  );
  applyVisualTheme(localStorage.getItem(visualThemeStorageKey) || "aero");
  telegram?.ready();
  telegram?.expand();
  updateSafeAreaInsets();
  telegram?.onEvent?.("safeAreaChanged", updateSafeAreaInsets);
  telegram?.onEvent?.("contentSafeAreaChanged", updateSafeAreaInsets);
  telegram?.BackButton?.onClick(() => state.nativeBackAction?.());
  telegram?.onEvent?.("homeScreenAdded", () => {
    showToast("Ярлык приложения добавлен на главный экран");
  });
  document.addEventListener("click", (event) => {
    if (event.target instanceof Element && event.target.closest("button")) {
      telegram?.HapticFeedback?.impactOccurred("light");
    }
  });

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[character]);
  }

  function displayName(profile) {
    return `<span class="display-name">
      <span class="display-name-text">${escapeHtml(profile.name)}</span>${renderQuizTitle(
        profile.quiz_title,
        profile.quiz_percent,
        profile.gender,
      )}
    </span>`;
  }

  function renderQuizTitle(title, percent, gender) {
    if (!title) return "";
    const hasPercent = percent !== null && percent !== undefined && percent !== "";
    const percentValue = hasPercent && Number.isFinite(Number(percent))
      ? Number(percent)
      : "";
    return `<span class="user-title-inline ${quizTitleClass(title)}"
      role="button" tabindex="0" data-quiz-title data-percent="${percentValue}"
      data-title="${escapeHtml(title)}"
      data-gender="${escapeHtml(gender || "")}"
      aria-label="Звание: ${escapeHtml(title)}">${escapeHtml(title)}</span>`;
  }

  function showQuizTitlePopup(badge) {
    if (badge.dataset.title === "Лега") {
      const message = "Администратор ШУЕ";
      if (typeof telegram?.showPopup === "function") {
        telegram.showPopup({ message, buttons: [{ type: "ok" }] });
      } else {
        window.alert(message);
      }
      return;
    }
    const pronoun = badge.dataset.gender === "female" ? "Она" : "Он";
    const percent = badge.dataset.percent;
    const message = percent === ""
      ? `${pronoun} пока не проходил${pronoun === "Она" ? "а" : ""} тест.`
      : `${pronoun} знает нижний интернет на ${percent} процентов`;
    if (typeof telegram?.showPopup === "function") {
      telegram.showPopup({ message, buttons: [{ type: "ok" }] });
    } else {
      window.alert(message);
    }
  }

  function quizTitleClass(title) {
    return ({
      "Магистр ШУЕ": "title-master",
      "Безумец": "title-mad",
      "Знаток": "title-expert",
      "Почётный зритель": "title-viewer",
      "Позёр": "title-poser",
      "Позер": "title-poser",
      "Лега": "title-lega",
    })[title] || "";
  }

  main.addEventListener("click", (event) => {
    const badge = event.target.closest("[data-quiz-title]");
    if (!badge) return;
    event.preventDefault();
    event.stopPropagation();
    showQuizTitlePopup(badge);
  }, true);

  main.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const badge = event.target.closest("[data-quiz-title]");
    if (!badge) return;
    event.preventDefault();
    event.stopPropagation();
    showQuizTitlePopup(badge);
  }, true);

  async function api(path, options = {}) {
    const initData = telegram?.initData;
    if (!initData) {
      throw new Error("Открой приложение через Telegram, чтобы войти.");
    }
    const response = await fetch(path, {
      ...options,
      headers: {
        Authorization: `tma ${initData}`,
        ...(options.body && !(options.body instanceof FormData)
          ? { "Content-Type": "application/json" }
          : {}),
        ...options.headers,
      },
    });
    let result = null;
    if (response.status !== 204) {
      try {
        result = await response.json();
      } catch (error) {
        if (response.ok) throw error;
      }
    }
    if (!response.ok) {
      throw new Error(
        result?.error || `Не удалось выполнить запрос (${response.status}).`,
      );
    }
    return result;
  }

  function showToast(message) {
    toastNode.textContent = message;
    toastNode.classList.add("visible");
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => {
      toastNode.classList.remove("visible");
    }, 2600);
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const isLight = theme === "light";
    const color = isLight ? "#c8f2ff" : "#10172b";
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      color,
    );
    telegram?.setHeaderColor?.(color);
    telegram?.setBackgroundColor?.(color);
  }

  function applyVisualTheme(theme) {
    const visualTheme = theme === "neon" ? "neon" : "aero";
    document.documentElement.dataset.style = visualTheme;
    localStorage.setItem(visualThemeStorageKey, visualTheme);
  }

  function updateSafeAreaInsets() {
    const safeArea = telegram?.safeAreaInset || {};
    const contentArea = telegram?.contentSafeAreaInset || {};
    const insets = {
      top: Math.max(safeArea.top || 0, contentArea.top || 0),
      right: Math.max(safeArea.right || 0, contentArea.right || 0),
      bottom: Math.max(safeArea.bottom || 0, contentArea.bottom || 0),
      left: Math.max(safeArea.left || 0, contentArea.left || 0),
    };
    for (const [side, value] of Object.entries(insets)) {
      document.documentElement.style.setProperty(
        `--telegram-safe-${side}`,
        `${value}px`,
      );
    }
  }

  function setNativeBackAction(action) {
    state.nativeBackAction = action;
    if (action) telegram?.BackButton?.show();
    else telegram?.BackButton?.hide();
  }

  function toggleTheme() {
    const nextTheme = document.documentElement.dataset.theme === "dark"
      ? "light"
      : "dark";
    localStorage.setItem(themeStorageKey, nextTheme);
    applyTheme(nextTheme);
    const button = document.getElementById("theme-toggle");
    if (button) {
      button.innerHTML = `
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true">
          <use href="#aero-${nextTheme === "dark" ? "sun" : "moon"}"></use>
        </svg>`;
      button.setAttribute(
        "aria-label",
        nextTheme === "dark" ? "Включить светлую тему" : "Включить тёмную тему",
      );
      button.title = nextTheme === "dark" ? "Светлая тема" : "Тёмная тема";
    }
  }

  function runAction(action) {
    Promise.resolve().then(action).catch((error) => showToast(error.message));
  }

  function showError(error) {
    main.innerHTML = `
      <section class="empty-state">
        <div class="empty-icon">♡</div>
        <h2>Не получилось загрузить</h2>
        <p>${escapeHtml(error.message)}</p>
        <button class="primary-button" id="retry">Попробовать снова</button>
      </section>`;
    document.getElementById("retry").addEventListener("click", () => loadTab(state.tab));
  }

  async function loadPhoto(profileId, image, photoIndex = 0, source = "") {
    const cacheKey = `${profileId}:${photoIndex}`;
    if (photoCache.has(cacheKey)) {
      image.src = photoCache.get(cacheKey);
      return;
    }
    try {
      const initData = telegram?.initData;
      if (!initData) return;
      const sourceQuery = source ? `?source=${encodeURIComponent(source)}` : "";
      const response = await fetch(
        `/api/profiles/${profileId}/photos/${photoIndex}${sourceQuery}`,
        {
        headers: { Authorization: `tma ${initData}` },
        },
      );
      if (!response.ok) return;
      const objectUrl = URL.createObjectURL(await response.blob());
      photoCache.set(cacheKey, objectUrl);
      image.src = objectUrl;
    } catch (error) {
      console.error("Could not load profile photo", error);
    }
  }

  function renderPhotoGallery(profile, className = "") {
    if (!profile.photos?.length) {
      return `<div class="profile-gallery-placeholder ${className}" aria-label="Фото нет"></div>`;
    }
    return `<div class="profile-gallery ${className}">
      ${profile.photos.map((photo, index) => `
        <img class="gallery-photo" data-photo-id="${profile.id}"
          data-photo-index="${index}"
          data-photo-source="${photo.includes('source=feed') ? 'feed' : ''}"
          alt="Фото профиля ${index + 1}">`).join("")}
    </div>`;
  }

  function loadGalleryPhotos(container = main) {
    container.querySelectorAll("[data-photo-index]").forEach((image) => {
      loadPhoto(
        Number(image.dataset.photoId),
        image,
        Number(image.dataset.photoIndex),
        image.dataset.photoSource || "",
      );
    });
  }

  async function loadChatMedia(partnerId, messageId, element) {
    const cacheKey = `${partnerId}:${messageId}`;
    if (mediaCache.has(cacheKey)) {
      element.src = mediaCache.get(cacheKey);
      return;
    }
    try {
      const initData = telegram?.initData;
      if (!initData) return;
      const response = await fetch(
        `/api/chats/${partnerId}/messages/${messageId}/media`,
        { headers: { Authorization: `tma ${initData}` } },
      );
      if (!response.ok) return;
      const objectUrl = URL.createObjectURL(await response.blob());
      mediaCache.set(cacheKey, objectUrl);
      element.src = objectUrl;
    } catch (error) {
      console.error("Could not load chat attachment", error);
    }
  }

  function setActiveTab(tab) {
    state.tab = tab;
    setNativeBackAction(null);
    document.querySelectorAll(".nav-item").forEach((item) => {
      item.classList.toggle("active", item.dataset.tab === tab);
    });
    document.querySelector(".bottom-nav").classList.remove("hidden");
    window.clearInterval(state.poll);
    state.poll = null;
  }

  function renderEmpty(icon, title, description, actionLabel, action) {
    main.innerHTML = `
      <section class="empty-state">
        <div class="empty-icon">${icon}</div>
        <h2>${escapeHtml(title)}</h2>
        <p>${escapeHtml(description)}</p>
        ${actionLabel ? `<button class="primary-button" id="empty-action">${escapeHtml(actionLabel)}</button>` : ""}
      </section>`;
    if (actionLabel) {
      document.getElementById("empty-action").addEventListener("click", () => runAction(action));
    }
  }

  async function discover(force = false) {
    setActiveTab("discover");
    if (state.profile && !force) {
      renderProfileCard(state.profile);
      return;
    }
    const result = await api("/api/discover");
    state.profile = result.profile;
    if (!state.profile) {
      main.innerHTML = `
        ${renderDiscoveryToolbar()}
        <section class="empty-state">
          <div class="empty-icon">♡</div>
          <h2>Анкеты закончились</h2>
          <p>Пока больше некого показать. Загляни сюда позже или начни поиск заново.</p>
          <button class="primary-button" id="empty-action">Показать сначала</button>
        </section>`;
      bindSearchSettings();
      document.getElementById("empty-action").addEventListener(
        "click",
        () => runAction(async () => {
          await api("/api/discover/reset", { method: "POST" });
          await discover(true);
        }),
      );
      return;
    }
    renderProfileCard(state.profile);
  }

  async function loadFeed() {
    setActiveTab("feed");
    const result = await api("/api/feed");
    main.innerHTML = `
      <p class="eyebrow">Истории нашего сообщества</p>
      <h1 class="page-heading">Лента</h1>
      <section class="feed-composer-card">
        <form id="feed-post-form">
          <label class="field-label" for="feed-post-content">Поделись мыслью</label>
          <textarea class="chat-input" id="feed-post-content" name="content"
            maxlength="2000" rows="3" placeholder="Напиши что-нибудь для сообщества…" required></textarea>
          <button class="primary-button" type="submit">Опубликовать</button>
        </form>
      </section>
      ${result.posts.length
        ? `<section class="feed-list" aria-label="Публикации">
            ${result.posts.map((post) => `
              <article class="feed-post">
                <button class="feed-author" type="button"
                  data-feed-author="${post.author.id}">
                  ${post.author.has_photo
                    ? `<img class="avatar" data-feed-photo="${post.author.id}" alt="">`
                    : `<span class="avatar" aria-hidden="true"></span>`}
                  <span class="person-copy">
                    <span class="person-name">${displayName(post.author)}, ${post.author.age}</span>
                    <span class="person-preview">${escapeHtml(post.author.city)} · ${escapeHtml(post.created_at)}</span>
                  </span>
                </button>
                <p class="feed-post-content">${escapeHtml(post.content)}</p>
                <div class="feed-post-actions">
                  <button class="secondary-button" type="button"
                    data-feed-author="${post.author.id}">Профиль и лайк</button>
                  ${post.is_mine
                    ? `<button class="secondary-button" type="button"
                        data-feed-delete="${post.id}">Удалить</button>`
                    : `<button class="secondary-button" type="button"
                        data-feed-report="${post.id}" ${post.has_reported ? "disabled" : ""}>
                        ${post.has_reported ? "Жалоба отправлена" : "Пожаловаться"}
                      </button>`}
                </div>
              </article>`).join("")}
          </section>`
        : `<section class="empty-state"><h2>Пока нет публикаций</h2><p>Создай первую тему для разговора.</p></section>`}`;
    main.querySelectorAll("[data-feed-photo]").forEach((image) => {
      loadPhoto(Number(image.dataset.feedPhoto), image, 0, "feed");
    });
    main.querySelectorAll("[data-feed-author]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => openPublicProfile(
          Number(button.dataset.feedAuthor),
          "feed",
        ));
      });
    });
    main.querySelectorAll("[data-feed-report]").forEach((button) => {
      button.addEventListener("click", () => runAction(async () => {
        if (!await confirmAction("Пожаловаться на эту публикацию?")) return;
        await api(`/api/feed/posts/${button.dataset.feedReport}/report`, {
          method: "POST",
        });
        showToast("Жалоба на публикацию отправлена.");
        await loadFeed();
      }));
    });
    main.querySelectorAll("[data-feed-delete]").forEach((button) => {
      button.addEventListener("click", () => runAction(async () => {
        if (!await confirmAction("Удалить эту публикацию?")) return;
        await api(`/api/feed/posts/${button.dataset.feedDelete}`, {
          method: "DELETE",
        });
        showToast("Публикация удалена.");
        await loadFeed();
      }));
    });
    document.getElementById("feed-post-form").addEventListener(
      "submit",
      (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const content = form.elements.content.value.trim();
        runAction(async () => {
          const button = form.querySelector('button[type="submit"]');
          button.disabled = true;
          try {
            await api("/api/feed/posts", {
              method: "POST",
              body: JSON.stringify({ content }),
            });
            showToast("Публикация добавлена.");
            await loadFeed();
          } finally {
            button.disabled = false;
          }
        });
      },
    );
  }

  function renderDiscoveryToolbar() {
    const isDark = document.documentElement.dataset.theme !== "light";
    return `
      <div class="discovery-toolbar">
        <h1 class="page-heading">Поиск</h1>
        <div class="discovery-tools">
          <button class="icon-button theme-toggle" id="theme-toggle"
            type="button" aria-label="${isDark ? "Включить светлую тему" : "Включить тёмную тему"}"
            title="${isDark ? "Светлая тема" : "Тёмная тема"}">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true">
              <use href="#aero-${isDark ? "sun" : "moon"}"></use>
            </svg>
          </button>
          <button class="icon-button settings-trigger" id="open-search-settings"
            type="button" aria-label="Настройки поиска" aria-expanded="false">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-settings"></use></svg>
          </button>
        </div>
      </div>
      ${renderSearchSettingsModal()}`;
  }

  function renderSearchSettingsModal() {
    const profile = state.me;
    const genderOptions = [
      ["male", "Парни"],
      ["female", "Девушки"],
      ["all", "Все"],
    ];
    return `
      <div class="settings-backdrop hidden" id="search-settings-layer">
        <section class="search-settings-sheet" role="dialog" aria-modal="true"
          aria-labelledby="search-settings-title">
          <div class="sheet-handle" aria-hidden="true"></div>
          <div class="sheet-heading">
            <h2 id="search-settings-title">Настройки поиска</h2>
            <button class="icon-button close-settings" id="close-search-settings"
              type="button" aria-label="Закрыть настройки">
              <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-close"></use></svg>
            </button>
          </div>
          <form class="search-settings-form" id="search-settings-form">
            <span class="field-label">Ищу</span>
            <div class="gender-options" role="group" aria-label="Кого показывать">
              ${genderOptions.map(([value, label]) => `
                <label class="gender-option ${profile?.search_gender === value ? "selected" : ""}">
                  <input type="radio" name="search_gender" value="${value}"
                    ${profile?.search_gender === value ? "checked" : ""}>
                  <span>${label}</span>
                </label>`).join("")}
            </div>
            <span class="field-label age-heading">Возраст</span>
            <div class="age-range-fields">
              <label class="age-field">
                <span class="field-label">От</span>
                <input class="chat-input" type="number" name="search_age_min"
                  min="18" max="100" required value="${profile?.search_age_min ?? 18}">
              </label>
              <label class="age-field">
                <span class="field-label">До</span>
                <input class="chat-input" type="number" name="search_age_max"
                  min="18" max="100" required value="${profile?.search_age_max ?? 100}">
              </label>
            </div>
            <button class="primary-button search-save-button" type="submit">
              Сохранить настройки
            </button>
          </form>
        </section>
      </div>`;
  }

  function bindSearchSettings() {
    document.getElementById("theme-toggle")?.addEventListener("click", toggleTheme);
    const layer = document.getElementById("search-settings-layer");
    const openButton = document.getElementById("open-search-settings");
    const closeSettings = () => {
      layer?.classList.add("hidden");
      openButton?.setAttribute("aria-expanded", "false");
      openButton?.focus();
    };
    openButton?.addEventListener("click", () => {
      layer?.classList.remove("hidden");
      openButton.setAttribute("aria-expanded", "true");
      document.getElementById("close-search-settings")?.focus();
    });
    document.getElementById("close-search-settings")?.addEventListener(
      "click",
      closeSettings,
    );
    layer?.addEventListener("click", (event) => {
      if (event.target === layer) closeSettings();
    });
    layer?.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeSettings();
    });
    document.getElementById("search-settings-form")?.addEventListener(
      "submit",
      saveSearchSettings,
    );
    document.querySelectorAll('input[name="search_gender"]').forEach((input) => {
      input.addEventListener("change", () => {
        document.querySelectorAll(".gender-option").forEach((option) => {
          option.classList.toggle(
            "selected",
            option.querySelector("input").checked,
          );
        });
      });
    });
  }

  async function saveSearchSettings(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    const values = Object.fromEntries(new FormData(form));
    const payload = {
      search_gender: values.search_gender,
      search_age_min: Number(values.search_age_min),
      search_age_max: Number(values.search_age_max),
    };
    if (
      !Number.isInteger(payload.search_age_min)
      || !Number.isInteger(payload.search_age_max)
      || payload.search_age_min < 18
      || payload.search_age_min > 100
      || payload.search_age_max < 18
      || payload.search_age_max > 100
      || payload.search_age_max < payload.search_age_min
    ) {
      showToast("Проверь диапазон возраста: от 18 до 100 лет.");
      return;
    }
    button.disabled = true;
    try {
      const settings = await api("/api/search-settings", {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      state.me = { ...state.me, ...settings };
      state.profile = null;
      showToast("Настройки поиска сохранены");
      document.getElementById("search-settings-layer")?.classList.add("hidden");
      await discover(true);
    } catch (error) {
      button.disabled = false;
      showToast(error.message);
    }
  }

  function renderProfileCard(profile) {
    main.innerHTML = `
      ${renderDiscoveryToolbar()}
      <section class="discover-wrap">
        <article class="profile-card">
          ${renderPhotoGallery(profile, "discover-gallery")}
          <div class="profile-info">
            <h1 class="profile-title">${displayName(profile)}<span class="profile-age">, ${profile.age}</span></h1>
            <p class="profile-meta">⌖ ${escapeHtml(profile.city)}</p>
            ${profile.description
              ? `<p class="profile-description"><strong>О себе:</strong> ${escapeHtml(profile.description)}</p>`
              : ""}
            ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
              ? `<p class="profile-quiz-rating">♛ Рейтинг теста: ${profile.quiz_percent}%</p>`
              : ""}
          </div>
        </article>
        <div class="discover-actions">
          <button class="round-action" id="skip-profile" aria-label="Пропустить">
            <svg class="round-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-skip"></use></svg>
          </button>
          <button class="round-action message-like" id="message-like-profile" aria-label="Лайкнуть с сообщением">
            <svg class="round-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-chat"></use></svg>
          </button>
          <button class="round-action like" id="like-profile" aria-label="Нравится">
            <svg class="round-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-heart"></use></svg>
          </button>
        </div>
      </section>`;
    bindSearchSettings();
    loadGalleryPhotos();
    main.querySelector(".profile-card").addEventListener("click", (event) => {
      if (event.target.closest("button, a")) return;
      runAction(() => openPublicProfile(profile.id));
    });
    document.getElementById("skip-profile").addEventListener("click", () => runAction(() => decide("skip")));
    document.getElementById("like-profile").addEventListener("click", () => runAction(() => decide("like")));
    document.getElementById("message-like-profile").addEventListener(
      "click",
      () => openLikeMessageComposer(),
    );
  }

  function openLikeMessageComposer() {
    const layer = document.createElement("div");
    layer.className = "settings-backdrop";
    layer.innerHTML = `
      <section class="search-settings-sheet like-message-sheet" role="dialog"
        aria-modal="true" aria-labelledby="like-message-title">
        <div class="sheet-handle" aria-hidden="true"></div>
        <div class="sheet-heading">
          <h2 id="like-message-title">Лайк с сообщением</h2>
          <button class="icon-button close-settings" type="button"
            aria-label="Закрыть">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-close"></use></svg>
          </button>
        </div>
        <p class="settings-description">
          Одно короткое сообщение появится у человека вместе с уведомлением о лайке.
        </p>
        <form class="preferences-form" id="like-message-form">
          <textarea class="chat-input like-message-input" maxlength="500"
            required placeholder="Например: привет, го знакомиться"></textarea>
          <p class="field-hint">До 500 символов.</p>
          <button class="primary-button search-save-button" type="submit">
            Отправить лайк
          </button>
        </form>
      </section>`;
    document.body.appendChild(layer);
    const close = () => layer.remove();
    layer.querySelector(".close-settings").addEventListener("click", close);
    layer.addEventListener("click", (event) => {
      if (event.target === layer) close();
    });
    layer.querySelector("#like-message-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const input = layer.querySelector(".like-message-input");
      const button = event.currentTarget.querySelector("button");
      button.disabled = true;
      try {
        await decide("like", input.value.trim());
        close();
      } catch (error) {
        button.disabled = false;
        showToast(error.message);
      }
    });
    layer.querySelector(".like-message-input").focus();
  }

  async function decide(action, message = "") {
    if (!state.profile) return;
    const viewed = state.profile;
    const controls = main.querySelectorAll(".round-action");
    controls.forEach((button) => { button.disabled = true; });
    let result;
    try {
      result = await api("/api/discover/decision", {
        method: "POST",
        body: JSON.stringify({ profile_id: viewed.id, action, message }),
      });
    } catch (error) {
      controls.forEach((button) => { button.disabled = false; });
      throw error;
    }
    if (result.matched) {
      telegram?.HapticFeedback?.notificationOccurred("success");
      showToast(`У вас мэтч с ${viewed.name}! 💘`);
    }
    else if (action === "like") showToast("Симпатия отправлена ❤️");
    state.profile = null;
    await discover(true);
  }

  async function loadLikes() {
    return loadConnections();
  }

  async function loadConnections() {
    setActiveTab("connections");
    const [likesResult, matchesResult] = await Promise.all([
      api("/api/likes"),
      api("/api/matches"),
    ]);
    state.likes = likesResult.profiles;
    const matches = matchesResult.matches;
    updateBadges(state.likes.length, null);
    const likeCards = state.likes.map((profile) => `
      <article class="connection-card">
        <button class="feed-author" data-open-profile="${profile.id}" type="button">
          ${profile.has_photo ? `<img class="avatar" data-photo-id="${profile.id}" alt="">` : `<span class="avatar"></span>`}
          <span class="person-copy">
            <span class="person-name">${displayName(profile)}, ${profile.age}</span>
            <span class="person-preview">${escapeHtml(profile.city)}</span>
          </span>
        </button>
        ${profile.like_message ? `<p class="like-message-preview">💌 ${escapeHtml(profile.like_message)}</p>` : ""}
        <div class="connection-actions">
          <button class="secondary-button" data-skip-like="${profile.id}" type="button">Пропустить</button>
          <button class="primary-button" data-like-back="${profile.id}" type="button">Ответить ❤️</button>
        </div>
      </article>`).join("");
    const matchCards = matches.map((match) => `
      <article class="connection-card">
        <button class="feed-author" data-open-profile="${match.id}" type="button">
          ${match.has_photo ? `<img class="avatar" data-photo-id="${match.id}" alt="">` : `<span class="avatar"></span>`}
          <span class="person-copy">
            <span class="person-name">${displayName(match)}, ${match.age}</span>
            <span class="person-preview">${escapeHtml(match.last_message || match.city)}</span>
          </span>
          ${match.unread_count ? `<span class="unread">${match.unread_count}</span>` : ""}
        </button>
        <div class="connection-actions">
          <button class="primary-button" data-open-match="${match.id}" type="button">Открыть чат</button>
          <button class="secondary-button" data-delete-match="${match.id}" type="button">Удалить мэтч</button>
        </div>
      </article>`).join("");
    main.innerHTML = `
      <p class="eyebrow">Симпатии и знакомства</p>
      <h1 class="page-heading">Лайки и мэтчи</h1>
      <section class="connection-section">
        <h2>Входящие лайки <span>${state.likes.length}</span></h2>
        ${likeCards || `<p class="section-empty">Пока никто не поставил лайк.</p>`}
      </section>
      <section class="connection-section">
        <h2>Мэтчи <span>${matches.length}</span></h2>
        ${matchCards || `<p class="section-empty">Взаимные симпатии появятся здесь.</p>`}
      </section>`;
    main.querySelectorAll("[data-photo-id]").forEach((image) => {
      loadPhoto(Number(image.dataset.photoId), image);
    });
    main.querySelectorAll("[data-open-profile]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => openPublicProfile(Number(button.dataset.openProfile)));
      });
    });
    main.querySelectorAll("[data-like-back]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => respondToLike(Number(button.dataset.likeBack), "like"),
      ));
    });
    main.querySelectorAll("[data-skip-like]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => respondToLike(Number(button.dataset.skipLike), "skip"),
      ));
    });
    main.querySelectorAll("[data-open-match]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => openChat(Number(button.dataset.openMatch)));
      });
    });
    main.querySelectorAll("[data-delete-match]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => removeMatch(Number(button.dataset.deleteMatch)));
      });
    });
  }

  async function respondToLike(profileId, action) {
    const result = await api("/api/likes/respond", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, action }),
    });
    if (result.matched) {
      telegram?.HapticFeedback?.notificationOccurred("success");
      showToast("Это взаимно! У вас мэтч 💘");
    }
    await loadConnections();
  }

  async function openPublicProfile(profileId, source = "", returnAction = null) {
    const query = source ? `?source=${encodeURIComponent(source)}` : "";
    const result = await api(`/api/profiles/${profileId}${query}`);
    const profile = result.profile;
    if (source === "feed") {
      profile.photos = profile.photos.map((photo) => `${photo}?source=feed`);
    }
    const goBack = returnAction || (() => loadTab(state.tab));
    setNativeBackAction(goBack);
    main.innerHTML = `
      <button class="back-button" id="close-public-profile" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">${escapeHtml(profile.name)}, ${profile.age}</h1>
      <section class="profile-panel public-profile-panel">
        ${renderPhotoGallery(profile, "public-gallery")}
        <p class="profile-meta">⌖ ${escapeHtml(profile.city)}</p>
        ${profile.description
          ? `<p class="public-profile-description">${escapeHtml(profile.description)}</p>`
          : "<p class=\"profile-hint\">Пользователь не добавил описание.</p>"}
        ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
          ? `<p class="profile-quiz-rating">♛ Рейтинг теста: ${profile.quiz_percent}%</p>`
          : ""}
        <div class="public-profile-actions">
          ${state.me?.is_admin ? "" : `
          <button class="primary-button" id="like-public-profile" type="button">
            ❤️ Лайкнуть
          </button>
          <button class="secondary-button" id="block-public-profile" type="button">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg>
            Заблокировать
          </button>
          <button class="secondary-button" id="report-public-profile" type="button">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-alert"></use></svg>
            Пожаловаться
          </button>
          `}
        </div>
      </section>`;
    loadGalleryPhotos();
    document.getElementById("close-public-profile").addEventListener(
      "click",
      goBack,
    );
    if (!state.me?.is_admin) {
      document.getElementById("like-public-profile").addEventListener(
        "click",
        () => runAction(async () => {
          const result = await api(`/api/profiles/${profile.id}/like`, {
            method: "POST",
          });
          showToast(result.matched ? "Это взаимно! У вас мэтч 💘" : "Лайк отправлен ❤️");
        }),
      );
      document.getElementById("block-public-profile").addEventListener(
        "click",
        () => runAction(() => blockPublicProfile(profile.id)),
      );
      document.getElementById("report-public-profile").addEventListener(
        "click",
        () => runAction(() => reportPublicProfile(profile.id)),
      );
    }
  }

  async function blockPublicProfile(profileId) {
    if (!await confirmAction("Заблокировать этого пользователя? Его анкеты и сообщения больше не будут доступны.")) {
      return;
    }
    await api(`/api/profiles/${profileId}/block`, { method: "POST" });
    showToast("Пользователь заблокирован");
    await loadTab(state.tab);
  }

  async function reportPublicProfile(profileId) {
    if (!await confirmAction("Отправить жалобу на эту анкету модератору?")) return;
    await api(`/api/profiles/${profileId}/report`, { method: "POST" });
    showToast("Жалоба отправлена модератору");
  }

  async function loadChats() {
    setActiveTab("chats");
    const result = await api("/api/chats");
    updateBadges(null, result.chats.reduce((total, chat) => total + chat.unread_count, 0));
    if (!result.chats.length) {
      renderEmpty("☏", "Здесь будут ваши чаты", "Когда вы понравитесь друг другу, переписка появится здесь.", "Начать знакомиться", discover);
      return;
    }
    main.innerHTML = `
      <p class="eyebrow">Продолжи знакомство</p>
      <h1 class="page-heading">Твои чаты</h1>
      <section class="content-list">
        ${result.chats.map((chat) => `
          <div class="person-row" data-open-chat="${chat.id}" role="button" tabindex="0">
            ${chat.has_photo ? `<img class="avatar" data-photo-id="${chat.id}" alt="">` : `<span class="avatar"></span>`}
            <span class="person-copy">
              <span class="person-name">${displayName(chat)}, ${chat.age}</span>
              <span class="person-preview">${escapeHtml(chat.last_message || chat.city)}</span>
              ${chat.quiz_percent !== null && chat.quiz_percent !== undefined
                ? `<small class="quiz-card-rating">♛ ${chat.quiz_percent}%</small>`
                : ""}
            </span>
            ${chat.unread_count ? `<span class="unread">${chat.unread_count}</span>` : ""}
          </div>`).join("")}
      </section>`;
    main.querySelectorAll("[data-photo-id]").forEach((image) => {
      loadPhoto(Number(image.dataset.photoId), image);
    });
    main.querySelectorAll("[data-open-chat]").forEach((button) => {
      button.addEventListener("click", () => runAction(() => openChat(Number(button.dataset.openChat))));
      button.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        runAction(() => openChat(Number(button.dataset.openChat)));
      });
    });
  }

  async function loadMatches() {
    setActiveTab("connections");
    const result = await api("/api/matches");
    if (!result.matches.length) {
      renderEmpty(
        "💘",
        "Пока нет мэтчей",
        "Когда симпатия станет взаимной, ваши мэтчи появятся здесь.",
        "Начать знакомиться",
        discover,
      );
      return;
    }
    main.innerHTML = `
      <p class="eyebrow">Взаимная симпатия</p>
      <h1 class="page-heading">Твои мэтчи</h1>
      <section class="content-list">
        ${result.matches.map((match) => `
          <article class="match-card">
            <div class="person-row match-person" data-open-profile="${match.id}" role="button" tabindex="0">
              ${match.has_photo ? `<img class="avatar" data-photo-id="${match.id}" alt="">` : `<span class="avatar"></span>`}
              <span class="person-copy">
                <span class="person-name">${displayName(match)}, ${match.age}</span>
                <span class="person-preview">${escapeHtml(match.city)}</span>
                ${match.quiz_percent !== null && match.quiz_percent !== undefined
                  ? `<small class="quiz-card-rating">♛ ${match.quiz_percent}%</small>`
                  : ""}
              </span>
              <span class="match-heart">♥</span>
            </div>
            ${match.description ? `<p class="match-description">${escapeHtml(match.description)}</p>` : ""}
            <div class="match-actions">
              <button class="primary-button match-chat-button" data-open-match="${match.id}">
                💬 Открыть чат
              </button>
              <button class="secondary-button delete-match-button" data-delete-match="${match.id}">
                Удалить мэтч
              </button>
            </div>
          </article>`).join("")}
      </section>`;
    main.querySelectorAll("[data-photo-id]").forEach((image) => {
      loadPhoto(Number(image.dataset.photoId), image);
    });
    main.querySelectorAll("[data-open-profile]").forEach((row) => {
      row.addEventListener("click", (event) => {
        if (event.target.closest("button, a")) return;
        runAction(() => openPublicProfile(Number(row.dataset.openProfile)));
      });
      row.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        runAction(() => openPublicProfile(Number(row.dataset.openProfile)));
      });
    });
    main.querySelectorAll("[data-open-match]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => openChat(Number(button.dataset.openMatch)));
      });
    });
    main.querySelectorAll("[data-delete-match]").forEach((button) => {
      button.addEventListener("click", () => {
        runAction(() => removeMatch(Number(button.dataset.deleteMatch)));
      });
    });
  }

  async function removeMatch(partnerId) {
    const confirmed = await confirmMatchRemoval();
    if (!confirmed) return;
    await api(`/api/matches/${partnerId}`, { method: "DELETE" });
    showToast("Мэтч и переписка удалены");
    await loadConnections();
    const chats = await api("/api/chats");
    updateBadges(
      null,
      chats.chats.reduce((total, chat) => total + chat.unread_count, 0),
    );
  }

  function confirmMatchRemoval() {
    if (telegram?.showConfirm) {
      return new Promise((resolve) => {
        telegram.showConfirm(
          "Удалить мэтч и всю переписку у вас обоих? Это действие нельзя отменить.",
          resolve,
        );
      });
    }
    return Promise.resolve(window.confirm(
      "Удалить мэтч и всю переписку у вас обоих? Это действие нельзя отменить.",
    ));
  }

  async function openChat(partnerId) {
    window.clearInterval(state.poll);
    state.pendingFile = null;
    state.messages = [];
    state.partner = { id: partnerId };
    document.querySelector(".bottom-nav").classList.add("hidden");
    await refreshChat(true);
    if (state.partner) {
      state.poll = window.setInterval(
        () => refreshChat(false).catch((error) => showToast(error.message)),
        5000,
      );
    }
  }

  async function refreshChat(initial) {
    if (!state.partner) return;
    const oldInput = document.getElementById("chat-input");
    const draft = oldInput?.value || "";
    const wasFocused = document.activeElement === oldInput;
    const oldList = main.querySelector(".chat-messages");
    const wasAtBottom = !oldList || oldList.scrollHeight - oldList.scrollTop - oldList.clientHeight < 48;
    let result;
    try {
      result = await api(`/api/chats/${state.partner.id}/messages`);
    } catch (error) {
      if (error.message.includes("This chat is not available.")) {
        window.clearInterval(state.poll);
        state.poll = null;
        state.partner = null;
        showToast("Мэтч удалён, переписка больше недоступна");
        await loadChats();
        return;
      }
      throw error;
    }
    state.partner = result.partner;
    const previousMessages = state.messages;
    state.messages = result.messages;
    const isAppend = !initial
      && main.querySelector(".chat-messages")
      && previousMessages.length <= result.messages.length
      && previousMessages.every(
        (message, index) => message.id === result.messages[index]?.id,
      );
    if (isAppend) {
      const addedMessages = result.messages.slice(previousMessages.length);
      if (addedMessages.length) appendChatMessages(addedMessages);
    } else {
      renderChat();
    }
    const newInput = document.getElementById("chat-input");
    if (!newInput) return;
    newInput.value = draft;
    if (wasFocused) newInput.focus();
    const newList = main.querySelector(".chat-messages");
    if (initial || wasAtBottom) newList.scrollTop = newList.scrollHeight;
  }

  function renderChat() {
    const partner = state.partner;
    const messages = state.messages.map(renderChatMessage).join("");
    setNativeBackAction(loadChats);
    main.innerHTML = `
      <section class="chat-screen">
        <header class="chat-header">
          <button id="back-chats" class="chat-back" aria-label="Назад">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
          </button>
          ${partner.has_photo ? `<img class="avatar" id="chat-photo" alt="">` : `<span class="avatar"></span>`}
          <div class="person-copy chat-header-profile" data-open-profile="${partner.id}"
            role="button" tabindex="0">
            <span class="person-name">${displayName(partner)}, ${partner.age}</span>
            <span class="person-preview">${escapeHtml(partner.city)}</span>
          </div>
        </header>
        <div class="chat-messages">${messages || `<p class="person-preview">Напиши первое сообщение — начните знакомство ❤️</p>`}</div>
        <form class="chat-form" id="chat-form">
          <label class="attach-button" aria-label="Прикрепить фото или аудио">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-attach"></use></svg>
            <input id="chat-file" class="chat-file-input" type="file"
              accept="image/*,audio/*" aria-label="Выбрать фото или аудиофайл">
          </label>
          <input class="chat-input" id="chat-input" maxlength="3900" autocomplete="off" placeholder="Сообщение…">
          <button class="send-button" aria-label="Отправить">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-send"></use></svg>
          </button>
        </form>
        <div class="chat-attachment-pending ${state.pendingFile ? "" : "hidden"}" id="chat-attachment-pending">
          <span id="chat-attachment-name">${escapeHtml(state.pendingFile?.name || "")}</span>
          <button id="clear-chat-attachment" type="button" aria-label="Убрать файл">×</button>
        </div>
      </section>`;
    document.getElementById("back-chats").addEventListener("click", loadChats);
    const headerProfile = main.querySelector("[data-open-profile]");
    headerProfile.addEventListener("click", () => runAction(() => openPublicProfile(partner.id)));
    headerProfile.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      runAction(() => openPublicProfile(partner.id));
    });
    document.getElementById("chat-form").addEventListener("submit", sendChatMessage);
    document.getElementById("chat-file").addEventListener("change", (event) => {
      state.pendingFile = event.currentTarget.files[0] || null;
      const pending = document.getElementById("chat-attachment-pending");
      pending.classList.toggle("hidden", !state.pendingFile);
      document.getElementById("chat-attachment-name").textContent =
        state.pendingFile?.name || "";
    });
    document.getElementById("clear-chat-attachment").addEventListener("click", () => {
      state.pendingFile = null;
      document.getElementById("chat-file").value = "";
      document.getElementById("chat-attachment-pending").classList.add("hidden");
    });
    main.querySelectorAll("[data-chat-media-id]").forEach((element) => {
      loadChatMedia(partner.id, element.dataset.chatMediaId, element);
    });
    const photo = document.getElementById("chat-photo");
    if (photo) loadPhoto(partner.id, photo);
    const list = main.querySelector(".chat-messages");
    list.scrollTop = list.scrollHeight;
  }

  function renderChatMessage(message) {
    const attachment = message.media_type === "photo"
      ? `<img class="chat-attachment chat-image" data-chat-media-id="${message.id}" alt="Фото">`
      : message.media_type === "audio"
        ? `<audio class="chat-attachment chat-audio" data-chat-media-id="${message.id}" controls preload="metadata"></audio>`
        : "";
    return `
      <div class="bubble ${message.sender_id === state.me?.id ? "mine" : "theirs"}">
        ${attachment}
        ${message.text ? `<div class="chat-caption">${escapeHtml(message.text)}</div>` : ""}
      </div>`;
  }

  function appendChatMessages(messages) {
    const list = main.querySelector(".chat-messages");
    if (!list) return;
    const wasAtBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 48;
    if (!state.messages.length) return;
    list.querySelector(".person-preview")?.remove();
    list.insertAdjacentHTML("beforeend", messages.map(renderChatMessage).join(""));
    messages.forEach((message) => {
      if (message.media_type === "text") return;
      const element = list.querySelector(`[data-chat-media-id="${message.id}"]`);
      if (element) loadChatMedia(state.partner.id, message.id, element);
    });
    if (wasAtBottom) list.scrollTop = list.scrollHeight;
  }

  async function sendChatMessage(event) {
    event.preventDefault();
    const input = document.getElementById("chat-input");
    const text = input.value.trim();
    const file = state.pendingFile;
    if (!text && !file) return;
    if (file && file.size > 20 * 1024 * 1024) {
      showToast("Размер файла не должен превышать 20 МБ");
      return;
    }
    if (file && text.length > 900) {
      showToast("Подпись к файлу может содержать до 900 символов");
      return;
    }
    input.disabled = true;
    try {
      let result;
      if (file) {
        const form = new FormData();
        form.append("file", file);
        form.append("caption", text);
        result = await api(`/api/chats/${state.partner.id}/media`, {
          method: "POST",
          body: form,
        });
      } else {
        result = await api(`/api/chats/${state.partner.id}/messages`, {
          method: "POST",
          body: JSON.stringify({ text }),
        });
      }
      if (result.filtered) {
        showToast("Сообщение скрыто фильтром собеседника");
        return;
      }
      state.pendingFile = null;
      input.value = "";
      if (result.notification_warning) showToast(result.notification_warning);
      else if (result.notification_disabled) {
        showToast("Сообщение сохранено; у собеседника отключены уведомления");
      }
      await refreshChat(false);
    } catch (error) {
      showToast(error.message);
    } finally {
      input.disabled = false;
      input.focus();
    }
  }

  async function loadProfile() {
    setActiveTab("profile");
    const profile = await api("/api/me");
    state.me = profile;
    renderProfile(profile);
  }

  async function loadQuiz() {
    setActiveTab("profile");
    state.quizGender = "all";
    state.quiz = await api("/api/quiz");
    renderQuizDashboard();
    await loadQuizLeaderboard(state.quizGender);
  }

  function formatBanExpiry(expiresAt) {
    if (!expiresAt) return "Навсегда";
    const date = new Date(`${expiresAt.replace(" ", "T")}Z`);
    return `до ${date.toLocaleString("ru-RU")}`;
  }

  function loadThemeSelector(adminPreview = false) {
    setActiveTab("profile");
    const selected = document.documentElement.dataset.style || "aero";
    main.innerHTML = `
      <button class="back-button" id="theme-selector-back" type="button">
        ‹ ${adminPreview ? "В админ-раздел" : "В профиль"}
      </button>
      <p class="eyebrow">${adminPreview ? "Предпросмотр только у тебя" : "Оформление приложения"}</p>
      <h1 class="page-heading">Темы</h1>
      <p class="settings-description">
        ${adminPreview
          ? "Выбирай тему — предпросмотр переключится сразу и повлияет только на твоё устройство."
          : "Выбери оформление, которое тебе нравится. Переключение применяется сразу."}
      </p>
      <div class="theme-choice-list">
        <button class="theme-choice-card theme-preview-aero ${selected === "aero" ? "selected" : ""}"
          type="button" data-theme-choice="aero" aria-pressed="${selected === "aero"}">
          <span class="theme-preview-window">
            <span class="theme-preview-brand">♡ ШУЕ</span>
            <span class="theme-preview-panel"><b>Frutiger Aero</b><i>Искать · Чаты · Профиль</i></span>
            <span class="theme-preview-buttons"><i></i><i></i><i></i></span>
          </span>
          <span class="theme-choice-copy"><strong>Frutiger Aero</strong><small>Небо, вода, стекло и мягкие блики</small></span>
          <span class="theme-choice-check" aria-hidden="true">${selected === "aero" ? "✓" : ""}</span>
        </button>
        <button class="theme-choice-card theme-preview-neon ${selected === "neon" ? "selected" : ""}"
          type="button" data-theme-choice="neon" aria-pressed="${selected === "neon"}">
          <span class="theme-preview-window">
            <span class="theme-preview-brand">♡ ШУЕ</span>
            <span class="theme-preview-panel"><b>NEON</b><i>Искать · Чаты · Профиль</i></span>
            <span class="theme-preview-buttons"><i></i><i></i><i></i></span>
          </span>
          <span class="theme-choice-copy"><strong>Неоновая</strong><small>Тёмный фиолетовый и кислотные акценты</small></span>
          <span class="theme-choice-check" aria-hidden="true">${selected === "neon" ? "✓" : ""}</span>
        </button>
      </div>`;
    document.getElementById("theme-selector-back").addEventListener(
      "click",
      () => runAction(
        adminPreview ? () => loadAdminPanel() : loadProfile,
      ),
    );
    main.querySelectorAll("[data-theme-choice]").forEach((button) => {
      button.addEventListener("click", () => {
        applyVisualTheme(button.dataset.themeChoice);
        showToast(
          button.dataset.themeChoice === "aero"
            ? "Тема Frutiger Aero включена"
            : "Неоновая тема включена",
        );
        loadThemeSelector(adminPreview);
      });
    });
  }

  async function loadAdminPanel(section = "home", targetId = "") {
    if (!state.me?.is_admin) {
      showToast("Раздел доступен только администратору.");
      return;
    }
    setActiveTab("profile");
    if (section === "home") {
      const [reports, bans] = await Promise.all([
        api("/api/admin/reports"),
        api("/api/admin/bans"),
      ]);
      const reportCount = reports.reports.length + reports.feed_reports.length;
      main.innerHTML = `
        <button class="back-button" id="admin-back-profile" type="button">‹ В профиль</button>
        <p class="eyebrow">Панель администратора</p>
        <h1 class="page-heading">Модерация</h1>
        <div class="admin-panel-links">
          <button class="profile-setting-row" id="admin-open-reports" type="button">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg></span>
            <span class="setting-copy">
              <strong>Жалобы пользователей</strong>
              <small>${reportCount} ожидают · анкеты ${reports.reports.length}, лента ${reports.feed_reports.length}</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>
          <button class="profile-setting-row" id="admin-open-bans" type="button">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-pause"></use></svg></span>
            <span class="setting-copy">
              <strong>Баны пользователей</strong>
              <small>${bans.bans.length} активных</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>
          <button class="profile-setting-row" id="admin-open-themes" type="button">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-settings"></use></svg></span>
            <span class="setting-copy">
              <strong>Темы приложения</strong>
              <small>Тестировать оформление на своём устройстве</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>
        </div>`;
      document.getElementById("admin-back-profile").addEventListener(
        "click",
        () => runAction(loadProfile),
      );
      document.getElementById("admin-open-reports").addEventListener(
        "click",
        () => runAction(() => loadAdminPanel("reports")),
      );
      document.getElementById("admin-open-bans").addEventListener(
        "click",
        () => runAction(() => loadAdminPanel("bans")),
      );
      document.getElementById("admin-open-themes").addEventListener(
        "click",
        () => loadThemeSelector(true),
      );
      return;
    }
    if (section === "reports") {
      const { reports } = await api("/api/admin/reports");
      const profileReports = reports.reports.map((report) => `
        <article class="admin-record">
          <h2>Жалоба на анкету</h2>
          <p>На пользователя: ${escapeHtml(report.reported_name || "Анкета недоступна")},
            ID ${escapeHtml(String(report.reported_id))}${report.reported_age ? ` · ${report.reported_age}` : ""}${report.reported_city ? ` · ${escapeHtml(report.reported_city)}` : ""}</p>
          <button class="secondary-button" type="button"
            data-admin-profile="${escapeHtml(String(report.reported_id))}">Открыть анкету</button>
          <p>Жалобщик: ${escapeHtml(report.reporter_name || "Пользователь")}, ID ${escapeHtml(String(report.reporter_id))}</p>
          <button class="secondary-button" type="button"
            data-admin-profile="${escapeHtml(String(report.reporter_id))}">Открыть профиль жалобщика</button>
          <small>${escapeHtml(report.created_at || "")}</small>
          <div class="admin-record-actions">
            <button class="secondary-button" type="button"
              data-admin-ban-id="${escapeHtml(String(report.reported_id))}">Выдать бан</button>
            <button class="secondary-button" type="button"
              data-admin-dismiss="${escapeHtml(String(report.id))}">Закрыть жалобу</button>
          </div>
        </article>`).join("");
      const feedReports = reports.feed_reports.map((report) => `
        <article class="admin-record">
          <h2>Жалоба на публикацию №${escapeHtml(String(report.post_id))}</h2>
          <p class="feed-post-content">${escapeHtml(report.post_content)}</p>
          <p>Автор: ${escapeHtml(report.reported_name || "Пользователь")}, ID ${escapeHtml(String(report.reported_id))}</p>
          <button class="secondary-button" type="button"
            data-admin-profile="${escapeHtml(String(report.reported_id))}">Открыть профиль автора</button>
          <p>Жалобщик: ${escapeHtml(report.reporter_name || "Пользователь")}, ID ${escapeHtml(String(report.reporter_id))}</p>
          <button class="secondary-button" type="button"
            data-admin-profile="${escapeHtml(String(report.reporter_id))}">Открыть профиль жалобщика</button>
          <small>${escapeHtml(report.created_at || "")}</small>
          <div class="admin-record-actions">
            <button class="secondary-button" type="button"
              data-admin-ban-id="${escapeHtml(String(report.reported_id))}">Выдать бан автору</button>
            <button class="secondary-button" type="button"
              data-admin-delete-post="${escapeHtml(String(report.post_id))}">Удалить публикацию</button>
            <button class="secondary-button" type="button"
              data-admin-dismiss-feed="${escapeHtml(String(report.id))}">Закрыть жалобу</button>
          </div>
        </article>`).join("");
      const hasReports = profileReports || feedReports;
      main.innerHTML = `
        <button class="back-button" id="admin-back" type="button">‹ В админ-раздел</button>
        <p class="eyebrow">Модерация</p>
        <h1 class="page-heading">Жалобы</h1>
        <h2 class="admin-list-heading">Жалобы на анкеты</h2>
        <div class="admin-record-list">${profileReports || `<p class="section-empty">Нет жалоб на анкеты.</p>`}</div>
        <h2 class="admin-list-heading">Жалобы на публикации</h2>
        <div class="admin-record-list">${feedReports || `<p class="section-empty">Нет жалоб на публикации.</p>`}</div>
        ${hasReports ? "" : `<section class="empty-state"><p>Новых жалоб нет.</p></section>`}`;
      document.getElementById("admin-back").addEventListener(
        "click",
        () => runAction(() => loadAdminPanel()),
      );
      main.querySelectorAll("[data-admin-ban-id]").forEach((button) => {
        button.addEventListener("click", () => {
          runAction(() => loadAdminPanel("bans", button.dataset.adminBanId));
        });
      });
      main.querySelectorAll("[data-admin-profile]").forEach((button) => {
        button.addEventListener("click", () => {
          runAction(() => openPublicProfile(
            Number(button.dataset.adminProfile),
            "",
            () => loadAdminPanel("reports"),
          ));
        });
      });
      main.querySelectorAll("[data-admin-dismiss]").forEach((button) => {
        button.addEventListener("click", () => runAction(async () => {
          await api(`/api/admin/reports/${button.dataset.adminDismiss}`, {
            method: "DELETE",
          });
          showToast("Жалоба закрыта.");
          await loadAdminPanel("reports");
        }));
      });
      main.querySelectorAll("[data-admin-dismiss-feed]").forEach((button) => {
        button.addEventListener("click", () => runAction(async () => {
          await api(`/api/admin/feed-reports/${button.dataset.adminDismissFeed}`, {
            method: "DELETE",
          });
          showToast("Жалоба закрыта.");
          await loadAdminPanel("reports");
        }));
      });
      main.querySelectorAll("[data-admin-delete-post]").forEach((button) => {
        button.addEventListener("click", () => runAction(async () => {
          if (!await confirmAction("Удалить публикацию и все жалобы на неё?")) return;
          await api(`/api/admin/feed-posts/${button.dataset.adminDeletePost}`, {
            method: "DELETE",
          });
          showToast("Публикация удалена.");
          await loadAdminPanel("reports");
        }));
      });
      return;
    }
    if (section === "bans") {
      const { bans } = await api("/api/admin/bans");
      main.innerHTML = `
        <button class="back-button" id="admin-back" type="button">‹ В админ-раздел</button>
        <p class="eyebrow">Модерация</p>
        <h1 class="page-heading">Баны пользователей</h1>
        <section class="admin-record">
          <h2>Выдать бан</h2>
          <form class="admin-ban-form" id="admin-ban-form">
            <label class="field-label" for="admin-ban-user-id">Telegram ID пользователя</label>
            <input class="chat-input" id="admin-ban-user-id" name="telegram_id"
              type="number" min="1" step="1" required value="${escapeHtml(String(targetId || ""))}">
            <label class="field-label" for="admin-ban-duration">Срок</label>
            <select class="chat-input" id="admin-ban-duration" name="duration" required>
              <option value="1h">1 час</option>
              <option value="7h">7 часов</option>
              <option value="1d" selected>1 день</option>
              <option value="3d">3 дня</option>
              <option value="7d">1 неделя</option>
              <option value="30d">1 месяц</option>
              <option value="forever">Навсегда</option>
            </select>
            <label class="field-label" for="admin-ban-reason">Причина (необязательно)</label>
            <textarea class="chat-input" id="admin-ban-reason" name="reason"
              maxlength="500" rows="3"></textarea>
            <button class="primary-button" type="submit">Выдать бан</button>
          </form>
        </section>
        <h2 class="admin-list-heading">Активные баны (${bans.length})</h2>
        ${bans.length ? `<div class="admin-record-list">
          ${bans.map((ban) => `
            <article class="admin-record">
              <h2>${escapeHtml(ban.name || "Пользователь")}</h2>
              <p>ID ${escapeHtml(String(ban.telegram_id))}${ban.age ? ` · ${ban.age}` : ""}${ban.city ? ` · ${escapeHtml(ban.city)}` : ""}</p>
              <p>Срок: ${escapeHtml(formatBanExpiry(ban.expires_at))}</p>
              ${ban.reason ? `<p>Причина: ${escapeHtml(ban.reason)}</p>` : ""}
              <button class="secondary-button" type="button"
                data-admin-unban="${escapeHtml(String(ban.telegram_id))}">Снять бан</button>
            </article>`).join("")}
        </div>` : `<section class="empty-state"><p>Активных банов сейчас нет.</p></section>`}`;
      document.getElementById("admin-back").addEventListener(
        "click",
        () => runAction(() => loadAdminPanel()),
      );
      document.getElementById("admin-ban-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        runAction(async () => {
          const submit = form.querySelector('button[type="submit"]');
          const telegramId = Number(form.elements.telegram_id.value);
          if (!Number.isSafeInteger(telegramId) || telegramId <= 0) {
            showToast("Введи корректный Telegram ID.");
            return;
          }
          submit.disabled = true;
          try {
            await api("/api/admin/bans", {
              method: "POST",
              body: JSON.stringify({
                telegram_id: telegramId,
                duration: form.elements.duration.value,
                reason: form.elements.reason.value.trim(),
              }),
            });
            showToast("Бан выдан.");
            await loadAdminPanel("bans");
          } finally {
            submit.disabled = false;
          }
        });
      });
      main.querySelectorAll("[data-admin-unban]").forEach((button) => {
        button.addEventListener("click", () => runAction(async () => {
          if (!await confirmAction("Снять бан с этого пользователя?")) return;
          await api(`/api/admin/bans/${button.dataset.adminUnban}`, {
            method: "DELETE",
          });
          showToast("Бан снят.");
          await loadAdminPanel("bans");
        }));
      });
    }
  }

  function renderQuizDashboard() {
    const quiz = state.quiz;
    const hasAttempts = quiz.unlimited_attempts || quiz.attempts_remaining > 0;
    const scoreText = quiz.has_result
      ? `${quiz.best_score}/${quiz.total_questions} · ${quiz.percent}%`
      : "Ещё не проходил";
    main.innerHTML = `
      <button class="back-button" id="quiz-back-profile" type="button">‹ В профиль</button>
      <p class="eyebrow">Проверь свою эрудицию</p>
      <h1 class="page-heading">Тест на знание нижнего интернета</h1>
      <section class="quiz-summary-card">
        <div class="quiz-stat">
          <strong>${scoreText}</strong>
          <span>Лучший результат</span>
        </div>
        <div class="quiz-stat">
          <strong>${quiz.unlimited_attempts ? "∞" : quiz.attempts_remaining}</strong>
          <span>Попыток осталось</span>
        </div>
        <p class="quiz-question-count">Количество вопросов в тесте: ${quiz.question_count}</p>
        <aside class="quiz-attempt-policy" aria-label="Условия начисления попыток">
          <strong>Как начисляются попытки</strong>
          <p>При регистрации даются 2 попытки. Затем 1-го числа месяца добавляется 1 попытка, только если предыдущие закончились. Неиспользованные попытки сохраняются. Попытка списывается при запуске теста.</p>
        </aside>
        ${quiz.title ? `<div class="quiz-title-line ${quizTitleClass(quiz.title)}">${escapeHtml(quiz.title)}</div>` : ""}
        ${quiz.has_result || quiz.unlimited_attempts
          ? `<label class="quiz-title-toggle">
              <span>Показывать звание рядом с именем</span>
              <input id="quiz-title-visibility" type="checkbox" ${quiz.show_title ? "checked" : ""}>
              <span class="toggle-track" aria-hidden="true"></span>
            </label>`
          : ""}
        <button class="primary-button quiz-start-button" id="quiz-start"
              ${hasAttempts ? "" : "disabled"}>
              ${hasAttempts ? "Начать тест" : "Попыток пока нет"}
        </button>
        ${!hasAttempts
          ? `<p class="field-hint">Новая попытка появится первого числа месяца.</p>`
          : ""}
      </section>
      <section class="quiz-rules-card">
        <h2>Звания за лучший результат</h2>
        <ul class="quiz-title-list">
          <li><span class="title-master">Магистр ШУЕ</span><strong>95–100%</strong></li>
          <li><span class="title-mad">Безумец</span><strong>80–94%</strong></li>
          <li><span class="title-expert">Знаток</span><strong>65–79%</strong></li>
          <li><span class="title-viewer">Почётный зритель</span><strong>50–64%</strong></li>
          <li><span class="title-poser">Позер</span><strong>меньше 50%</strong></li>
        </ul>
      </section>
      <section class="quiz-leaderboard">
        <div class="quiz-leaderboard-heading">
          <div>
            <p class="eyebrow">Лучшие результаты</p>
            <h2>Таблица лидеров</h2>
          </div>
        </div>
        <div class="quiz-gender-tabs" role="tablist" aria-label="Категория рейтинга">
          <button type="button" data-quiz-gender="all" class="selected">Все</button>
          <button type="button" data-quiz-gender="male">Парни</button>
          <button type="button" data-quiz-gender="female">Девушки</button>
        </div>
        <div id="quiz-leaderboard-list"><div class="loader"></div></div>
      </section>
      ${quiz.has_result
        ? `<button class="secondary-button quiz-delete-result" id="quiz-delete-result">
            Удалить мой результат из рейтинга
          </button>`
        : ""}`;
    document.getElementById("quiz-back-profile").addEventListener(
      "click",
      () => runAction(loadProfile),
    );
    document.getElementById("quiz-start").addEventListener(
      "click",
      () => runAction(startQuiz),
    );
    main.querySelectorAll("[data-quiz-gender]").forEach((button) => {
      button.addEventListener("click", () => {
        state.quizGender = button.dataset.quizGender;
        main.querySelectorAll("[data-quiz-gender]").forEach((tab) => {
          tab.classList.toggle("selected", tab === button);
        });
        runAction(() => loadQuizLeaderboard(state.quizGender));
      });
    });
    document.getElementById("quiz-title-visibility")?.addEventListener(
      "change",
      (event) => runAction(() => setQuizTitleVisibility(event.currentTarget.checked)),
    );
    document.getElementById("quiz-delete-result")?.addEventListener(
      "click",
      () => runAction(deleteQuizResult),
    );
  }

  async function loadQuizLeaderboard(gender) {
    const list = document.getElementById("quiz-leaderboard-list");
    if (!list) return;
    const result = await api(`/api/quiz/leaderboard?gender=${gender}`);
    if (!result.entries.length) {
      list.innerHTML = `<p class="quiz-empty-ranking">
        В рейтинге пока пусто. Пройди тест, чтобы попасть в таблицу лидеров.
      </p>`;
      return;
    }
    list.innerHTML = `
      <ol class="quiz-ranking-list">
        ${result.entries.map((entry) => `
          <li class="quiz-ranking-row ${entry.rank <= 3 ? `place-${entry.rank}` : ""}">
            <span class="quiz-rank-number">${entry.rank}</span>
            <span class="quiz-ranking-user">
              <span class="quiz-ranking-name">
                ${displayName({
                  name: entry.name,
                  quiz_title: entry.title,
                  quiz_percent: entry.percent,
                  gender: entry.gender,
                })}
              </span>
              <small>${entry.score}/${entry.total_questions} правильных</small>
            </span>
            <strong class="quiz-ranking-score">${entry.percent}%</strong>
          </li>`).join("")}
      </ol>`;
  }

  async function startQuiz() {
    const result = await api("/api/quiz/start", { method: "POST" });
    state.quizSession = result;
    renderQuizQuestions(result);
  }

  function renderQuizQuestions(session) {
    setNativeBackAction(() => runAction(loadQuiz));
    main.innerHTML = `
      <p class="eyebrow">${session.unlimited_attempts
        ? "Безлимитные попытки"
        : `Попыток после старта: ${session.attempts_remaining}`}</p>
      <h1 class="page-heading">Тест</h1>
      <p class="settings-description">Ответь на все вопросы и отправь результат.</p>
      <form class="quiz-form" id="quiz-form">
        ${session.questions.map((question, index) => `
          <fieldset class="quiz-question-card" data-question-id="${escapeHtml(question.id)}">
              <legend class="visually-hidden">${index + 1}. ${escapeHtml(question.question)}</legend>
              <h2 class="quiz-question-title">
                <span>${index + 1}.</span> ${escapeHtml(question.question)}
              </h2>
              <div class="quiz-options">
              ${question.options.map((option) => `
                <label class="quiz-option">
                  <input type="radio" name="${escapeHtml(question.id)}"
                    value="${escapeHtml(option.id)}">
                  <span>${escapeHtml(option.text)}</span>
                </label>`).join("")}
            </div>
          </fieldset>`).join("")}
        <button class="primary-button quiz-start-button" type="submit">Завершить тест</button>
        <button class="secondary-button quiz-cancel-button" id="quiz-cancel"
          type="button">Выйти (попытка уже использована)</button>
      </form>`;
    document.getElementById("quiz-form").addEventListener("submit", submitQuiz);
    document.getElementById("quiz-cancel").addEventListener(
      "click",
      () => runAction(loadQuiz),
    );
  }

  async function submitQuiz(event) {
    event.preventDefault();
    const session = state.quizSession;
    const form = event.currentTarget;
    const answers = {};
    for (const question of session.questions) {
      const fieldset = [...form.querySelectorAll(".quiz-question-card")]
        .find((element) => element.dataset.questionId === question.id);
      const selected = fieldset?.querySelector("input:checked");
      if (!selected) {
        showToast("Ответь на каждый вопрос, чтобы завершить тест.");
        fieldset?.scrollIntoView({
          behavior: "smooth",
          block: "center",
        });
        return;
      }
      answers[question.id] = selected.value;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const result = await api("/api/quiz/submit", {
        method: "POST",
        body: JSON.stringify({ session_id: session.session_id, answers }),
      });
      state.quizSession = null;
      state.quiz = await api("/api/quiz");
      state.quizGender = "all";
      renderQuizResult(result);
    } catch (error) {
      button.disabled = false;
      showToast(error.message);
    }
  }

  function renderQuizResult(result) {
    main.innerHTML = `
      <section class="quiz-result-card ${quizTitleClass(result.title)}">
        <div class="quiz-result-crown">♛</div>
        <p class="eyebrow">Тест завершён</p>
        <h1>${result.percent}%</h1>
        <p>${result.score} из ${result.total_questions} правильных ответов</p>
        <h2>${escapeHtml(result.title)}</h2>
        <p>Лучший результат: ${result.best_score}/${result.total_questions} · ${result.best_percent}% — ${escapeHtml(result.best_title)}</p>
        <button class="primary-button" id="quiz-result-leaderboard">Посмотреть рейтинг</button>
        <button class="secondary-button" id="quiz-result-home">В раздел теста</button>
      </section>`;
    document.getElementById("quiz-result-leaderboard").addEventListener(
      "click",
      () => runAction(loadQuiz),
    );
    document.getElementById("quiz-result-home").addEventListener(
      "click",
      () => runAction(loadQuiz),
    );
  }

  async function setQuizTitleVisibility(visible) {
    await api("/api/quiz/title-visibility", {
      method: "PATCH",
      body: JSON.stringify({ visible }),
    });
    state.me = { ...state.me, quiz_show_title: visible };
    showToast(visible ? "Звание будет видно рядом с именем" : "Звание скрыто рядом с именем");
    await loadQuiz();
  }

  async function deleteQuizResult() {
    const confirmed = await confirmAction(
      "Удалить свой лучший результат из таблицы лидеров? Потраченные попытки не восстановятся.",
    );
    if (!confirmed) return;
    await api("/api/quiz/result", { method: "DELETE" });
    state.me = { ...state.me, quiz_percent: null, quiz_title: null };
    showToast("Результат удалён. Попытки не изменились.");
    await loadQuiz();
  }

  function renderProfile(profile) {
    main.innerHTML = `
      <h1 class="page-heading">Твоя анкета</h1>
      <section class="profile-panel">
        <div class="profile-identity">
          ${renderPhotoGallery(profile, "own-profile-gallery")}
          <div class="profile-identity-copy">
            <h2>${displayName(profile)}<span class="profile-age">, ${profile.age}</span></h2>
            <p>⌖ ${escapeHtml(profile.city)}</p>
          </div>
        </div>
        ${profile.description ? `<p>${escapeHtml(profile.description)}</p>` : ""}
        <button class="primary-button" id="edit-profile">Редактировать анкету</button>
        <p class="profile-hint">Фотографии можно изменить в чате с ботом.</p>
      </section>`;
    main.insertAdjacentHTML("beforeend", `
      <section class="profile-stats-card" aria-label="Статистика профиля">
        <div class="profile-stat">
          <span class="profile-stat-value">${profile.like_count ?? 0}</span>
          <span class="profile-stat-label">Лайки</span>
        </div>
        <div class="profile-stat">
          <span class="profile-stat-value">${profile.match_count ?? 0}</span>
          <span class="profile-stat-label">Мэтчи</span>
        </div>
        ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
          ? `<div class="profile-stat">
              <span class="profile-stat-value">${profile.quiz_percent}%</span>
              <span class="profile-stat-label">Тест</span>
            </div>`
          : ""}
      </section>`);
    main.insertAdjacentHTML("beforeend", `
      <section class="profile-settings-card quiz-profile-link-card">
        <button class="profile-setting-row" id="open-profile-quiz" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-quiz"></use></svg></span>
          <span class="setting-copy">
            <strong>Тест и таблица лидеров</strong>
            <small>${profile.quiz_percent !== null && profile.quiz_percent !== undefined
              ? `Твой лучший результат: ${profile.quiz_percent}%`
              : "Пройди тест, чтобы попасть в рейтинг"}</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
      </section>`);
    document.getElementById("open-profile-quiz").addEventListener(
      "click",
      () => runAction(loadQuiz),
    );
    main.insertAdjacentHTML("beforeend", `
      <section class="profile-settings-card theme-profile-link-card">
        <button class="profile-setting-row" id="open-theme-selector" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-settings"></use></svg></span>
          <span class="setting-copy">
            <strong>Темы приложения</strong>
            <small>Frutiger Aero и Неоновая</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
      </section>`);
    document.getElementById("open-theme-selector").addEventListener(
      "click",
      () => loadThemeSelector(false),
    );
    if (profile.is_admin) {
      main.insertAdjacentHTML("beforeend", `
        <section class="profile-settings-card admin-profile-link-card">
          <button class="profile-setting-row" id="open-admin-panel" type="button">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg></span>
            <span class="setting-copy">
              <strong>Администрирование</strong>
              <small>Жалобы и баны пользователей</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>
        </section>`);
      document.getElementById("open-admin-panel").addEventListener(
        "click",
        () => runAction(loadAdminPanel),
      );
    }
    main.insertAdjacentHTML("beforeend", `
      <section class="profile-settings-card" aria-label="Настройки анкеты">
        <button class="profile-setting-row" data-profile-setting="notifications">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-bell"></use></svg></span>
          <span class="setting-copy">
            <strong>Уведомления</strong>
            <small>Лайки, мэтчи и сообщения</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row" data-profile-setting="banned-words">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg></span>
          <span class="setting-copy">
            <strong>Бан-слова</strong>
            <small>Фильтр нежелательных сообщений</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row" data-profile-setting="pause">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-pause"></use></svg></span>
          <span class="setting-copy">
            <strong>${profile.is_active ? "Приостановить анкету" : "Возобновить анкету"}</strong>
            <small>${profile.is_active ? "Временно скрыть из поиска" : "Снова показывать в поиске"}</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        ${typeof telegram?.addToHomeScreen === "function" ? `
          <button class="profile-setting-row" data-profile-setting="home-screen">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-home"></use></svg></span>
            <span class="setting-copy">
              <strong>Добавить на экран телефона</strong>
              <small>Открывай приложение одним нажатием</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>` : ""}
        <button class="profile-setting-row" data-profile-setting="forget-location">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-pin"></use></svg></span>
          <span class="setting-copy">
            <strong>Удалить сохранённые координаты</strong>
            <small>Управление данными геолокации</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row destructive-setting" data-profile-setting="delete">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-trash"></use></svg></span>
          <span class="setting-copy"><strong>Удалить анкету</strong></span>
          <span class="setting-chevron">›</span>
        </button>
        <a class="profile-legal-link" href="/legal" id="profile-legal-link">
          Правила и конфиденциальность
        </a>
      </section>
      <div class="settings-backdrop hidden" id="profile-settings-layer">
        <section class="search-settings-sheet profile-settings-sheet"
          role="dialog" aria-modal="true" aria-labelledby="profile-settings-title">
          <div class="sheet-handle" aria-hidden="true"></div>
          <div class="sheet-heading">
            <h2 id="profile-settings-title"></h2>
            <button class="icon-button close-settings" id="close-profile-settings"
              type="button" aria-label="Закрыть настройки">
              <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-close"></use></svg>
            </button>
          </div>
          <div id="profile-settings-content"></div>
        </section>
      </div>`);
    loadGalleryPhotos();
    document.getElementById("edit-profile").addEventListener(
      "click",
      renderProfileEditor,
    );
    bindProfileSettings();
  }

  function bindProfileSettings() {
    const layer = document.getElementById("profile-settings-layer");
    const closeButton = document.getElementById("close-profile-settings");
    const close = () => {
      layer.classList.add("hidden");
    };
    closeButton.addEventListener("click", close);
    layer.addEventListener("click", (event) => {
      if (event.target === layer) close();
    });
    layer.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
    document.querySelectorAll("[data-profile-setting]").forEach((button) => {
      button.addEventListener("click", () => {
        const action = button.dataset.profileSetting;
        if (action === "notifications") openProfileSettings("notifications");
        else if (action === "banned-words") openProfileSettings("banned-words");
        else if (action === "pause") runAction(toggleProfileStatus);
        else if (action === "home-screen") runAction(addHomeScreenShortcut);
        else if (action === "forget-location") runAction(deleteSavedLocation);
        else if (action === "delete") runAction(deleteProfile);
      });
    });
    document.getElementById("profile-legal-link").addEventListener(
      "click",
      (event) => {
        if (!telegram?.openLink) return;
        event.preventDefault();
        telegram.openLink(new URL("/legal", window.location.href).href);
      },
    );
  }

  function openProfileSettings(section) {
    const layer = document.getElementById("profile-settings-layer");
    const title = document.getElementById("profile-settings-title");
    const content = document.getElementById("profile-settings-content");
    layer.classList.remove("hidden");
    if (section === "notifications") {
      title.textContent = "Уведомления";
      content.innerHTML = `
        <p class="settings-description">Выбери, о чём бот будет присылать сообщения в Telegram.</p>
        <form class="preferences-form" id="notifications-form">
          ${[
            ["notify_likes", "Лайки"],
            ["notify_matches", "Мэтчи"],
            ["notify_messages", "Сообщения"],
          ].map(([key, label]) => `
            <label class="preference-toggle">
              <span>${label}</span>
              <input type="checkbox" name="${key}" ${state.me[key] ? "checked" : ""}>
              <span class="toggle-track" aria-hidden="true"></span>
            </label>`).join("")}
          <button class="primary-button search-save-button" type="submit">Сохранить</button>
        </form>`;
      document.getElementById("notifications-form").addEventListener(
        "submit",
        saveProfilePreferences,
      );
      return;
    }
    title.textContent = "Бан-слова";
    content.innerHTML = `
      <p class="settings-description">
        Новые входящие сообщения с этими словами или выражениями не будут
        сохранены и доставлены тебе. Каждое слово или выражение — с новой строки.
      </p>
      <form class="preferences-form" id="banned-words-form">
        <label class="field-label" for="banned-words">Твой список</label>
        <textarea class="chat-input banned-words-input" id="banned-words"
          name="banned_words" maxlength="1000"
          placeholder="Одно слово на строке">${escapeHtml(state.me.banned_words || "")}</textarea>
        <p class="field-hint">До 1000 символов всего, не более 100 символов на строку.</p>
        <button class="primary-button search-save-button" type="submit">Сохранить</button>
      </form>`;
    document.getElementById("banned-words-form").addEventListener(
      "submit",
      saveProfilePreferences,
    );
  }

  async function saveProfilePreferences(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    const values = Object.fromEntries(new FormData(form));
    const payload = {
      notify_likes: form.elements.notify_likes
        ? form.elements.notify_likes.checked
        : state.me.notify_likes,
      notify_matches: form.elements.notify_matches
        ? form.elements.notify_matches.checked
        : state.me.notify_matches,
      notify_messages: form.elements.notify_messages
        ? form.elements.notify_messages.checked
        : state.me.notify_messages,
      banned_words: form.elements.banned_words
        ? values.banned_words
        : state.me.banned_words,
    };
    button.disabled = true;
    try {
      const preferences = await api("/api/profile-preferences", {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      state.me = { ...state.me, ...preferences };
      document.getElementById("profile-settings-layer").classList.add("hidden");
      renderProfile(state.me);
      showToast("Настройки сохранены");
    } catch (error) {
      button.disabled = false;
      showToast(error.message);
    }
  }

  async function toggleProfileStatus() {
    const nextActive = !state.me.is_active;
    const confirmed = await confirmAction(
      nextActive
        ? "Возобновить анкету и снова показывать её в поиске?"
        : "Приостановить анкету? Она исчезнет из поиска, но лайки, мэтчи и переписки сохранятся.",
    );
    if (!confirmed) return;
    const result = await api("/api/account/status", {
      method: "PATCH",
      body: JSON.stringify({ is_active: nextActive }),
    });
    state.me = { ...state.me, ...result };
    renderProfile(state.me);
    showToast(nextActive ? "Анкета снова видна в поиске" : "Анкета приостановлена");
  }

  async function deleteProfile() {
    const confirmed = await confirmAction(
      "Удалить анкету без возможности восстановления? Твои мэтчи и переписки в приложении и боте тоже будут удалены.",
    );
    if (!confirmed) return;
    await api("/api/account", { method: "DELETE" });
    window.clearInterval(state.poll);
    state.me = null;
    main.innerHTML = `
      <section class="empty-state">
        <div class="empty-icon">✓</div>
        <h2>Анкета удалена</h2>
        <p>Профиль, мэтчи и переписки удалены из базы приложения. Ранее доставленные сообщения в Telegram могут остаться в истории чатов.</p>
        <button class="primary-button" id="close-deleted-profile">Закрыть приложение</button>
      </section>`;
    document.querySelector(".bottom-nav").classList.add("hidden");
    document.getElementById("close-deleted-profile").addEventListener(
      "click",
      () => telegram?.close(),
    );
  }

  function confirmAction(message) {
    if (telegram?.showConfirm) {
      return new Promise((resolve) => telegram.showConfirm(message, resolve));
    }
    return Promise.resolve(window.confirm(message));
  }

  function addHomeScreenShortcut() {
    if (typeof telegram?.addToHomeScreen !== "function") {
      showToast("Добавление ярлыков не поддерживается этой версией Telegram");
      return;
    }
    telegram.addToHomeScreen();
  }

  async function deleteSavedLocation() {
    if (!await confirmAction(
      "Удалить сохранённые точные координаты? Это не изменит город в анкете.",
    )) return;
    const result = await api("/api/location", { method: "DELETE" });
    showToast(result.deleted
      ? "Сохранённые координаты удалены"
      : "Сохранённых координат нет");
  }

  function renderProfileEditor() {
    const profile = state.me;
    setNativeBackAction(() => renderProfile(state.me));
    main.innerHTML = `
      <p class="eyebrow">Обнови информацию</p>
      <h1 class="page-heading">Редактирование</h1>
      <form class="profile-panel profile-form" id="profile-form">
        <label class="field-label" for="profile-name">Имя</label>
        <input class="chat-input profile-field" id="profile-name" name="name"
          maxlength="100" required value="${escapeHtml(profile.name)}">
        <label class="field-label" for="profile-city">Город</label>
        <input class="chat-input profile-field" id="profile-city" name="city"
          maxlength="100" required value="${escapeHtml(profile.city)}">
        <button class="secondary-button location-suggest-button" type="button"
          id="detect-profile-city">📍 Подсказать город по геолокации</button>
        <p class="profile-hint location-privacy-hint">
          По согласию координаты отправляются OpenStreetMap для определения города
          и хранятся отдельно в закрытом файле сервера. Они не показываются в анкете.
        </p>
        <label class="field-label" for="profile-description">Описание</label>
        <textarea class="chat-input profile-field profile-description-input"
          id="profile-description" name="description" maxlength="1000">${escapeHtml(profile.description)}</textarea>
        <div class="profile-form-actions">
          <button class="secondary-button" type="button" id="cancel-profile-edit">Отмена</button>
          <button class="primary-button" type="submit">Сохранить</button>
        </div>
        <p class="profile-hint">Фотографию можно изменить в чате с ботом.</p>
      </form>`;
    document.getElementById("cancel-profile-edit").addEventListener(
      "click",
      () => renderProfile(profile),
    );
    document.getElementById("profile-form").addEventListener(
      "submit",
      saveProfile,
    );
    document.getElementById("detect-profile-city").addEventListener(
      "click",
      () => runAction(suggestProfileCity),
    );
  }

  async function suggestProfileCity() {
    const confirmed = await confirmAction(
      "Telegram запросит точную геолокацию. Координаты будут переданы OpenStreetMap " +
      "для определения города и сохранены в закрытом файле на сервере; они не " +
      "показываются в приложении или боте. Их можно удалить в настройках профиля.",
    );
    if (!confirmed) return;
    const locationManager = telegram?.LocationManager;
    if (
      typeof locationManager?.init !== "function"
      || typeof locationManager?.getLocation !== "function"
    ) {
      throw new Error("Геолокация не поддерживается этой версией Telegram.");
    }
    const button = document.getElementById("detect-profile-city");
    if (button) {
      button.disabled = true;
      button.textContent = "Определяю город…";
    }
    try {
      const location = await new Promise((resolve, reject) => {
        locationManager.init(() => {
          if (!locationManager.isLocationAvailable) {
            reject(new Error("Геолокация недоступна на этом устройстве."));
            return;
          }
          locationManager.getLocation(resolve);
        });
      });
      if (!location) {
        throw new Error("Геолокация не была предоставлена.");
      }
      const result = await api("/api/location/suggest-city", {
        method: "POST",
        body: JSON.stringify({
          latitude: location.latitude,
          longitude: location.longitude,
        }),
      });
      const cityInput = document.getElementById("profile-city");
      if (cityInput) cityInput.value = result.city;
      showToast(`Предложен город: ${result.city}. Нажми «Сохранить», чтобы применить.`);
    } finally {
      if (button?.isConnected) {
        button.disabled = false;
        button.textContent = "📍 Подсказать город по геолокации";
      }
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitButton = form.querySelector('button[type="submit"]');
    const payload = Object.fromEntries(new FormData(form));
    submitButton.disabled = true;
    try {
      state.me = await api("/api/me", {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      renderProfile(state.me);
      showToast("Анкета обновлена ❤️");
    } catch (error) {
      submitButton.disabled = false;
      showToast(error.message);
    }
  }

  function updateBadges(likes, chats) {
    if (likes !== null) {
      const badge = document.getElementById("likes-badge");
      badge.textContent = likes > 99 ? "99+" : String(likes);
      badge.classList.toggle("hidden", !likes);
    }
    if (chats !== null) {
      const badge = document.getElementById("chats-badge");
      badge.textContent = chats > 99 ? "99+" : String(chats);
      badge.classList.toggle("hidden", !chats);
    }
  }

  async function loadTab(tab) {
    try {
      if (!state.me) state.me = await api("/api/me");
      if (!state.badgesLoaded) {
        const [likes, chats] = await Promise.all([api("/api/likes"), api("/api/chats")]);
        updateBadges(
          likes.profiles.length,
          chats.chats.reduce((total, chat) => total + chat.unread_count, 0),
        );
        state.badgesLoaded = true;
      }
      if (tab === "feed") await loadFeed();
      else if (tab === "discover") await discover();
      else if (tab === "connections") await loadConnections();
      else if (tab === "chats") await loadChats();
      else await loadProfile();
    } catch (error) {
      showError(error);
    }
  }

  document.querySelectorAll(".nav-item").forEach((item) => {
    item.addEventListener("click", () => loadTab(item.dataset.tab));
  });
  document.getElementById("header-action").addEventListener("click", () => loadTab(state.tab));
  loadTab("feed");
})();
