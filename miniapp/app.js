(() => {
  const telegram = window.Telegram?.WebApp;
  const main = document.getElementById("main");
  const toastNode = document.getElementById("toast");
  const photoCache = new Map();
  const mediaCache = new Map();
  const themeStorageKey = "shue-miniapp-theme";
  const styleStorageKey = "shue-miniapp-visual-theme";
  const state = {
    tab: "feed",
    feedBoard: "all",
    feedOpenComments: new Set(),
    connectionsView: "likes",
    profile: null,
    discoveryReturnStack: [],
    likes: [],
    partner: null,
    systemChat: false,
    supportChat: null,
    messages: [],
    poll: null,
    me: null,
    pendingFile: null,
    pendingVoiceDuration: null,
    voiceRecorder: null,
    voiceTimer: null,
    voiceStartedAt: 0,
    voiceRequestId: 0,
    cancelVoiceRecording: null,
    quiz: null,
    quizGender: "all",
    nativeBackAction: null,
    profileTagCategories: null,
    profileTagsSelection: [],
    chatSection: "regular",
    anonymousChatId: null,
    anonymousRoom: null,
  };
  const themeColors = {
    aero: { light: "#c8f2ff", dark: "#10172b" },
    classic: { light: "#f7f0df", dark: "#211a14" },
    neon: { light: "#f5edff", dark: "#100a20" },
    newyear: { light: "#fbf5e9", dark: "#285b40" },
  };

  applyTheme(
    localStorage.getItem(themeStorageKey)
      || (telegram?.colorScheme === "light" ? "light" : "dark"),
  );
  applyStyle("aero");
  const styleIconObserver = new MutationObserver(syncStyleIcons);
  styleIconObserver.observe(document.body, { childList: true, subtree: true });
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

  function renderPercent(value) {
    return `${escapeHtml(value)}<span class="percent-sign">%</span>`;
  }

  function displayName(profile) {
    const latinNameClass = /[A-Za-z]/u.test(profile.name || "") ? " display-name-text--latin" : "";
    return `<span class="display-name">
      <span class="display-name-text${latinNameClass}">${escapeHtml(profile.name)}</span>${renderFurryBadge(profile.furry_badge)}${renderQuizTitle(
        profile.quiz_title,
        profile.quiz_percent,
        profile.gender,
      )}
    </span>`;
  }

  function renderFurryBadge(badge) {
    if (!badge) return "";
    return `<span class="furry-badge-inline" role="button" tabindex="0"
      data-furry-badge data-message="${escapeHtml(badge.phrase)}"
      data-name="${escapeHtml(badge.name)}"
      aria-label="Значок: ${escapeHtml(badge.name)}">
      <img src="${escapeHtml(badge.image)}" alt="">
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

  function renderQuizTitleLabel(title) {
    if (!title) return "";
    return `<span class="user-title-inline ${quizTitleClass(title)}">${escapeHtml(title)}</span>`;
  }

  function renderFeedAuthorName(author) {
    const latinNameClass = /[A-Za-z]/u.test(author.author_name || "") ? " display-name-text--latin" : "";
    return `<span class="display-name">
      <span class="display-name-text${latinNameClass}">${escapeHtml(author.author_name)}</span>${renderFurryBadge(author.furry_badge)}${renderQuizTitleLabel(author.quiz_title)}
    </span>`;
  }

  function showFurryBadgePopup(badge) {
    const name = badge.dataset.name;
    const backdrop = document.createElement("div");
    const dialog = document.createElement("section");
    const title = document.createElement("h2");
    const image = document.createElement("img");
    const message = document.createElement("p");
    const closeButton = document.createElement("button");
    const previousOverflow = document.body.style.overflow;

    backdrop.className = "furry-badge-dialog-backdrop";
    dialog.className = "furry-badge-dialog";
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "furry-badge-dialog-title");
    dialog.setAttribute("aria-describedby", "furry-badge-dialog-message");
    title.className = "furry-badge-dialog-title";
    title.id = "furry-badge-dialog-title";
    title.textContent = name;
    image.className = "furry-badge-dialog-image";
    image.src = badge.querySelector("img").src;
    image.alt = `Значок: ${name}`;
    message.className = "furry-badge-dialog-message";
    message.id = "furry-badge-dialog-message";
    message.textContent = badge.dataset.message;
    closeButton.className = "furry-badge-dialog-close";
    closeButton.type = "button";
    closeButton.setAttribute("aria-label", "Закрыть");
    closeButton.textContent = "×";

    const close = () => {
      backdrop.remove();
      document.body.style.overflow = previousOverflow;
      badge.focus();
    };
    closeButton.addEventListener("click", close);
    backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop) close();
    });
    backdrop.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
    dialog.append(closeButton, title, image, message);
    backdrop.append(dialog);
    document.body.append(backdrop);
    document.body.style.overflow = "hidden";
    closeButton.focus();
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
      "Почетный зрил": "title-viewer",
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

  main.addEventListener("click", (event) => {
    const badge = event.target.closest("[data-furry-badge]");
    if (!badge) return;
    event.preventDefault();
    event.stopPropagation();
    showFurryBadgePopup(badge);
  }, true);

  main.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const badge = event.target.closest("[data-furry-badge]");
    if (!badge) return;
    event.preventDefault();
    event.stopPropagation();
    showFurryBadgePopup(badge);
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
      const error = new Error(
        result?.error || `Не удалось выполнить запрос (${response.status}).`,
      );
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function renderProfileTags(tags = []) {
    if (!tags.length) return "";
    return `<div class="profile-tag-list" aria-label="Интересы">
      ${tags.map((tag) => `<span class="profile-tag-chip" data-profile-tag-category="${escapeHtml(tag.category_id)}">${escapeHtml(tag.label)}</span>`).join("")}
    </div>`;
  }

  async function loadProfileTagCategories() {
    if (!state.profileTagCategories) {
      const result = await api("/api/profile-tags");
      state.profileTagCategories = result.categories;
    }
    return state.profileTagCategories;
  }

  function profileTagInfo(tagId) {
    for (const category of state.profileTagCategories || []) {
      const tag = category.tags.find((item) => item.id === tagId);
      if (tag) return { ...tag, category_id: category.id };
    }
    return state.me?.profile_tags?.find((tag) => tag.id === tagId) || null;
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
    const style = document.documentElement.dataset.style;
    const color = getThemeColor(style, theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      color,
    );
    telegram?.setHeaderColor?.(color);
    telegram?.setBackgroundColor?.(color);
    syncThemeToggle();
  }

  function getThemeColor(style, theme) {
    const colors = themeColors[style] || themeColors.aero;
    return colors[theme === "light" ? "light" : "dark"];
  }

  function syncThemeToggle() {
    const button = document.getElementById("theme-toggle");
    if (!button) return;
    const isDark = document.documentElement.dataset.theme !== "light";
    button.setAttribute("aria-checked", String(isDark));
    button.title = `Тёмная тема ${isDark ? "включена" : "выключена"}`;
  }

  function normalizeVisualStyle(style) {
    return ["neon", "classic", "newyear"].includes(style) ? style : "aero";
  }

  function applyStyle(style) {
    const selectedStyle = normalizeVisualStyle(style);
    document.documentElement.dataset.style = selectedStyle;
    syncStyleIcons();
    const color = getThemeColor(selectedStyle, document.documentElement.dataset.theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      color,
    );
    telegram?.setHeaderColor?.(color);
    telegram?.setBackgroundColor?.(color);
  }

  function syncStyleIcons() {
    const iconPrefix = document.documentElement.dataset.style === "aero"
      ? "aero"
      : "classic";
    document.querySelectorAll('use[href^="#aero-"], use[href^="#classic-"]').forEach((icon) => {
      const currentId = icon.getAttribute("href").slice(1);
      const iconName = currentId.replace(/^(aero|classic)-/, "");
      const nextHref = `#${iconPrefix}-${iconName}`;
      if (icon.getAttribute("href") !== nextHref) icon.setAttribute("href", nextHref);
    });
  }

  function selectStyle(style) {
    const selectedStyle = normalizeVisualStyle(style);
    localStorage.setItem(styleStorageKey, selectedStyle);
    applyStyle(selectedStyle);
    const buttons = main.querySelectorAll("[data-visual-style]");
    buttons.forEach((button) => {
      const selected = button.dataset.visualStyle === selectedStyle;
      button.classList.toggle("selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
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

  async function loadPhoto(profileId, image, photoIndex = 0) {
    const cacheKey = `${profileId}:${photoIndex}`;
    if (photoCache.has(cacheKey)) {
      image.src = photoCache.get(cacheKey);
      return;
    }
    try {
      const initData = telegram?.initData;
      if (!initData) return;
      const response = await fetch(`/api/profiles/${profileId}/photos/${photoIndex}`, {
        headers: { Authorization: `tma ${initData}` },
      });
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
      ${profile.photos.map((_, index) => `
        <img class="gallery-photo" data-photo-id="${profile.id}"
          data-photo-index="${index}" alt="Фото профиля ${index + 1}">`).join("")}
    </div>`;
  }

  function loadGalleryPhotos(container = main) {
    container.querySelectorAll("[data-photo-index]").forEach((image) => {
      loadPhoto(
        Number(image.dataset.photoId),
        image,
        Number(image.dataset.photoIndex),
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

  const feedBoards = [
    { id: "boys", label: "Парни", gender: "male" },
    { id: "girls", label: "Девушки", gender: "female" },
    { id: "all", label: "Все" },
    { id: "shue", label: "ШУЕ" },
  ];

  function feedBoardLabel(board) {
    return feedBoards.find((item) => item.id === board)?.label || "Все";
  }

  function formatFeedDate(value) {
    const date = new Date(`${String(value).replace(" ", "T")}Z`);
    return Number.isNaN(date.getTime())
      ? escapeHtml(value)
      : new Intl.DateTimeFormat("ru-RU", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      }).format(date);
  }

  async function loadFeed(board = state.feedBoard) {
    state.feedBoard = board;
    setActiveTab("feed");
    const result = await api(`/api/feed?board=${encodeURIComponent(board)}`);
    const userGender = state.me?.gender;
    const selectedBoard = feedBoards.find((item) => item.id === board);
    const canPost = !selectedBoard?.gender || selectedBoard.gender === userGender;
    const composer = canPost
      ? `<form class="feed-composer" id="feed-post-form">
          <label class="sr-only" for="feed-post-content">Новая публикация</label>
          <textarea id="feed-post-content" name="content" maxlength="2000"
            placeholder="О чём хочешь поговорить?" required></textarea>
          <label class="feed-anonymous-option">
            <input type="checkbox" name="is_anonymous">
            <span>Опубликовать анонимно</span>
          </label>
          <div class="feed-composer-footer">
            <span>До 2000 символов</span>
            <button class="primary-button" type="submit">Опубликовать</button>
          </div>
        </form>`
      : `<p class="feed-board-notice">Публиковать на этой доске могут только ${selectedBoard.label.toLowerCase()}.</p>`;
    const boardTabs = feedBoards.map((item) => `
      <button class="feed-board-tab ${item.id === board ? "active" : ""}"
        type="button" data-feed-board="${item.id}" aria-pressed="${item.id === board}">
        ${item.label}
      </button>`).join("");
    const posts = result.posts.map((post) => `
      <article class="feed-post" data-feed-post="${post.id}">
        <header class="feed-post-header">
          <div class="feed-author">
            ${post.is_anonymous
              ? `<span class="feed-author-avatar anonymous-avatar" aria-hidden="true">?</span>`
              : `<button class="feed-author-avatar feed-author-profile" type="button"
                  data-open-feed-profile="${post.author_id}"
                  aria-label="Открыть профиль ${escapeHtml(post.author_name)}">
                  ${post.has_photo
                    ? `<img data-photo-id="${post.author_id}" alt="">`
                    : `<span aria-hidden="true">♡</span>`}
                </button>`}
            <span class="feed-author-copy">
              ${post.is_anonymous
                ? `<strong>Аноним</strong>`
                : `<button class="feed-author-name feed-author-profile" type="button"
                    data-open-feed-profile="${post.author_id}">
                    ${renderFeedAuthorName(post)}
                  </button>`}
              <span>${feedBoardLabel(post.board)} · ${formatFeedDate(post.created_at)}</span>
            </span>
          </div>
          ${post.is_own || state.me?.is_admin
            ? `<button class="feed-delete-button" type="button"
                data-delete-feed-post="${post.id}" aria-label="Удалить публикацию">×</button>`
            : ""}
        </header>
        <p class="feed-post-content">${escapeHtml(post.content)}</p>
        <button class="feed-comments-toggle" type="button"
          data-toggle-feed-comments="${post.id}" aria-expanded="${state.feedOpenComments.has(post.id)}">
          Комментарии · ${post.comment_count}
        </button>
        <section class="feed-comments ${state.feedOpenComments.has(post.id) ? "" : "hidden"}"
          id="feed-comments-${post.id}" aria-label="Комментарии к публикации"></section>
      </article>`).join("");

    main.innerHTML = `
      <div class="feed-heading"><h1 class="page-heading">Лента</h1></div>
      <nav class="feed-board-tabs" aria-label="Доски ленты">${boardTabs}</nav>
      ${composer}
      <section class="feed-post-list" aria-label="Публикации">
        ${posts || `<div class="feed-empty"><strong>Пока здесь тихо</strong><span>Начни разговор на этой доске.</span></div>`}
      </section>`;

    main.querySelectorAll("[data-feed-board]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => loadFeed(button.dataset.feedBoard),
      ));
    });
    document.getElementById("feed-post-form")?.addEventListener(
      "submit",
      submitFeedPost,
    );
    main.querySelectorAll("[data-toggle-feed-comments]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => toggleFeedComments(Number(button.dataset.toggleFeedComments)),
      ));
    });
    main.querySelectorAll("[data-delete-feed-post]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => removeFeedPost(Number(button.dataset.deleteFeedPost)),
      ));
    });
    main.querySelectorAll("[data-open-feed-profile]").forEach((button) => {
      button.addEventListener("click", () => runAction(() => {
        const profileId = Number(button.dataset.openFeedProfile);
        return profileId === state.me.id
          ? loadTab("profile")
          : openPublicProfile(profileId);
      }));
    });
    main.querySelectorAll(".feed-author-avatar img[data-photo-id]").forEach((image) => {
      loadPhoto(Number(image.dataset.photoId), image);
    });
    for (const postId of state.feedOpenComments) {
      if (main.querySelector(`#feed-comments-${postId}`)) {
        await loadFeedComments(postId);
      }
    }
  }

  async function submitFeedPost(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector('button[type="submit"]');
    const formData = new FormData(form);
    const content = formData.get("content");
    const isAnonymous = formData.has("is_anonymous");
    button.disabled = true;
    try {
      await api("/api/feed/posts", {
        method: "POST",
        body: JSON.stringify({
          board: state.feedBoard,
          content,
          is_anonymous: isAnonymous,
        }),
      });
      state.feedOpenComments.clear();
      await loadFeed(state.feedBoard);
      showToast("Публикация добавлена");
    } catch (error) {
      button.disabled = false;
      showToast(error.message);
    }
  }

  async function toggleFeedComments(postId) {
    const comments = document.getElementById(`feed-comments-${postId}`);
    if (!comments) return;
    const isOpen = state.feedOpenComments.has(postId);
    if (isOpen) {
      state.feedOpenComments.delete(postId);
      comments.classList.add("hidden");
      main.querySelector(`[data-toggle-feed-comments="${postId}"]`)
        ?.setAttribute("aria-expanded", "false");
      return;
    }
    state.feedOpenComments.add(postId);
    comments.classList.remove("hidden");
    main.querySelector(`[data-toggle-feed-comments="${postId}"]`)
      ?.setAttribute("aria-expanded", "true");
    await loadFeedComments(postId);
  }

  async function loadFeedComments(postId) {
    const container = document.getElementById(`feed-comments-${postId}`);
    if (!container) return;
    const result = await api(`/api/feed/posts/${postId}/comments`);
    const comments = result.comments.map((comment) => `
      <article class="feed-comment">
        <div class="feed-comment-header">
          <div class="feed-comment-author">
            ${comment.is_anonymous
              ? `<strong>Аноним</strong>`
              : `<button class="feed-author-avatar feed-author-profile" type="button"
                  data-open-comment-profile="${comment.author_id}"
                  aria-label="Открыть профиль ${escapeHtml(comment.author_name)}">
                  ${comment.has_photo
                    ? `<img data-photo-id="${comment.author_id}" alt="">`
                    : `<span aria-hidden="true">♡</span>`}
                </button>
                <button class="feed-comment-profile" type="button"
                  data-open-comment-profile="${comment.author_id}">
                  ${renderFeedAuthorName(comment)}
                </button>`}
          </div>
          <span>${formatFeedDate(comment.created_at)}</span>
          ${comment.is_own || state.me?.is_admin
            ? `<button class="feed-delete-button" type="button"
                data-delete-feed-comment="${comment.id}"
                data-admin-delete="${comment.is_own ? "false" : "true"}"
                aria-label="Удалить комментарий">×</button>`
            : ""}
        </div>
        <p>${escapeHtml(comment.content)}</p>
      </article>`).join("");
    container.innerHTML = `
      <div class="feed-comment-list">
        ${comments || `<p class="feed-no-comments">Комментариев пока нет.</p>`}
      </div>
      <form class="feed-comment-form" data-feed-comment-form="${postId}">
        <label class="sr-only" for="feed-comment-${postId}">Написать комментарий</label>
        <textarea id="feed-comment-${postId}" name="content" maxlength="1000"
          placeholder="Написать комментарий…" required></textarea>
        <label class="feed-anonymous-option">
          <input type="checkbox" name="is_anonymous">
          <span>Анонимно</span>
        </label>
        <button class="icon-button" type="submit" aria-label="Отправить комментарий">
          <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-send"></use></svg>
        </button>
      </form>`;
    container.querySelectorAll(".feed-author-avatar img[data-photo-id]").forEach((image) => {
      loadPhoto(Number(image.dataset.photoId), image);
    });
    container.querySelector("form").addEventListener(
      "submit",
      submitFeedComment,
    );
    container.querySelectorAll("[data-delete-feed-comment]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => removeFeedComment(
          Number(button.dataset.deleteFeedComment),
          button.dataset.adminDelete === "true",
        ),
      ));
    });
    container.querySelectorAll("[data-open-comment-profile]").forEach((button) => {
      button.addEventListener("click", () => runAction(() => {
        const profileId = Number(button.dataset.openCommentProfile);
        return profileId === state.me.id
          ? loadTab("profile")
          : openPublicProfile(profileId);
      }));
    });
  }

  async function submitFeedComment(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const postId = Number(form.dataset.feedCommentForm);
    const button = form.querySelector('button[type="submit"]');
    const formData = new FormData(form);
    const content = formData.get("content");
    const isAnonymous = formData.has("is_anonymous");
    button.disabled = true;
    try {
      await api(`/api/feed/posts/${postId}/comments`, {
        method: "POST",
        body: JSON.stringify({ content, is_anonymous: isAnonymous }),
      });
      await loadFeed(state.feedBoard);
      showToast("Комментарий добавлен");
    } catch (error) {
      button.disabled = false;
      showToast(error.message);
    }
  }

  async function removeFeedPost(postId) {
    if (!await confirmAction("Удалить публикацию вместе со всеми комментариями?")) {
      return;
    }
    await api(`/api/feed/posts/${postId}`, { method: "DELETE" });
    showToast("Публикация удалена");
    await loadFeed(state.feedBoard);
  }

  async function removeFeedComment(commentId, isAdminDelete = false) {
    if (
      isAdminDelete
      && !await confirmAction("Удалить комментарий пользователя?")
    ) {
      return;
    }
    await api(`/api/feed/comments/${commentId}`, { method: "DELETE" });
    await loadFeed(state.feedBoard);
    showToast("Комментарий удалён");
  }

  async function discover(force = false) {
    setActiveTab("discover");
    if (force) state.discoveryReturnStack = [];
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
          <button class="secondary-button undo-discovery-empty" id="undo-skip-profile"
            type="button">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true">
              <path d="M12 5 5 12l7 7M5 12h10a6 6 0 0 1 0 12h-2"
                fill="none" stroke="currentColor" stroke-width="2.4"
                stroke-linecap="round" stroke-linejoin="round"></path>
            </svg>
            Вернуть анкету
          </button>
          <button class="primary-button" id="empty-action">Показать сначала</button>
        </section>`;
      bindSearchSettings();
      document.getElementById("undo-skip-profile").addEventListener(
        "click",
        () => runAction(undoSkippedProfile),
      );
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

  function renderDiscoveryToolbar() {
    return `
      <div class="discovery-toolbar">
        <h1 class="page-heading">Поиск</h1>
        <div class="discovery-tools">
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
        <div class="discover-profile-frame">
          <article class="profile-card">
            ${renderPhotoGallery(profile, "discover-gallery")}
            <div class="profile-info">
              <h1 class="profile-title">${displayName(profile)}<span class="profile-age">, ${profile.age}</span></h1>
              <p class="profile-meta">⌖ ${escapeHtml(profile.city)}</p>
              ${profile.description
                ? `<p class="profile-description"><strong>О себе:</strong> ${escapeHtml(profile.description)}</p>`
                : ""}
              ${renderProfileTags(profile.profile_tags)}
              ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
                ? `<p class="profile-quiz-rating">♛ Рейтинг теста: ${renderPercent(profile.quiz_percent)}</p>`
                : ""}
            </div>
          </article>
        </div>
        <div class="discover-actions discover-actions-with-undo">
          <button class="round-action undo-profile" id="undo-skip-profile"
            type="button" aria-label="Вернуть предыдущую анкету"
            title="Вернуть предыдущую анкету">
            <svg class="round-icon" viewBox="0 0 32 32" aria-hidden="true">
              <path d="M12 5 5 12l7 7M5 12h10a6 6 0 0 1 0 12h-2"
                transform="translate(3 1)"
                fill="none" stroke="currentColor" stroke-width="2.4"
                stroke-linecap="round" stroke-linejoin="round"></path>
            </svg>
          </button>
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
    document.getElementById("undo-skip-profile").addEventListener(
      "click",
      () => runAction(undoSkippedProfile),
    );
    document.getElementById("message-like-profile").addEventListener(
      "click",
      () => openLikeMessageComposer(),
    );
  }

  function openLikeMessageComposer(onSubmit = null) {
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
        if (onSubmit) await onSubmit(input.value.trim());
        else await decide("like", input.value.trim());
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
    const nextProfile = state.discoveryReturnStack.pop();
    if (nextProfile) {
      state.profile = nextProfile;
      renderProfileCard(nextProfile);
      return;
    }
    state.profile = null;
    await discover(true);
  }

  async function undoSkippedProfile() {
    const button = document.getElementById("undo-skip-profile");
    if (button) button.disabled = true;
    try {
      const result = await api("/api/discover/undo", { method: "POST" });
      if (!result.profile) {
        showToast(
          result.unavailable
            ? "Последнюю пропущенную анкету уже нельзя вернуть."
            : "Пока нечего возвращать — ты ещё не пропускал анкеты.",
        );
        return;
      }

      if (state.profile) state.discoveryReturnStack.push(state.profile);
      state.profile = result.profile;
      renderProfileCard(result.profile);
      showToast("Анкета возвращена");
    } finally {
      const currentButton = document.getElementById("undo-skip-profile");
      if (currentButton) currentButton.disabled = false;
    }
  }

  async function loadLikes() {
    state.connectionsView = "likes";
    setActiveTab("connections");
    const result = await api("/api/likes");
    state.likes = result.profiles;
    updateBadges(state.likes.length, null);
    renderLikes();
  }

  function renderConnectionsHeader(view) {
    return `
      <h1 class="page-heading">Лайки и мэтчи</h1>
      <div class="connection-tabs" role="tablist" aria-label="Лайки и мэтчи">
        <button type="button" role="tab" data-connections-view="likes"
          aria-selected="${view === "likes"}" class="${view === "likes" ? "active" : ""}">
          Лайки
        </button>
        <button type="button" role="tab" data-connections-view="matches"
          aria-selected="${view === "matches"}" class="${view === "matches" ? "active" : ""}">
          Мэтчи
        </button>
      </div>`;
  }

  function bindConnectionsTabs() {
    main.querySelectorAll("[data-connections-view]").forEach((button) => {
      button.addEventListener("click", () => runAction(
        () => button.dataset.connectionsView === "likes" ? loadLikes() : loadMatches(),
      ));
    });
  }

  function renderLikes() {
    const header = renderConnectionsHeader("likes");
    if (!state.likes.length) {
      main.innerHTML = `${header}
        <section class="empty-state">
          <div class="empty-icon">♡</div>
          <h2>Пока тихо</h2>
          <p>Когда кто-нибудь поставит тебе лайк, анкета появится здесь.</p>
        </section>`;
      bindConnectionsTabs();
      return;
    }
    const cards = state.likes.map((profile) => `
      <article class="person-row like-row" data-id="${profile.id}" data-open-profile="${profile.id}" role="button" tabindex="0">
        ${profile.has_photo ? `<img class="avatar" data-photo-id="${profile.id}" alt="">` : `<div class="avatar"></div>`}
        <span class="person-copy">
          <span class="person-name">${displayName(profile)}, ${profile.age}</span>
          <span class="person-preview">${escapeHtml(profile.city)}${profile.description ? ` · ${escapeHtml(profile.description)}` : ""}</span>
          ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
            ? `<small class="quiz-card-rating">♛ Рейтинг теста: ${renderPercent(profile.quiz_percent)}</small>`
            : ""}
        </span>
        <span class="unread">♥</span>
      </article>
      ${profile.like_message ? `<p class="like-message-preview">💌 ${escapeHtml(profile.like_message)}</p>` : ""}
      <div class="discover-actions compact-actions" data-actions="${profile.id}">
        <button class="secondary-button" data-skip-like="${profile.id}">Пропустить</button>
        <button class="primary-button" data-like-back="${profile.id}">Ответить ❤️</button>
      </div>`).join("");
    main.innerHTML = `${header}<section class="content-list">${cards}</section>`;
    bindConnectionsTabs();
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
    main.querySelectorAll("[data-like-back]").forEach((button) => {
      button.addEventListener("click", () => runAction(() => respondToLike(Number(button.dataset.likeBack), "like")));
    });
    main.querySelectorAll("[data-skip-like]").forEach((button) => {
      button.addEventListener("click", () => runAction(() => respondToLike(Number(button.dataset.skipLike), "skip")));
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
    await loadLikes();
  }

  async function openPublicProfile(
    profileId,
    returnTo = () => loadTab(state.tab),
  ) {
    cancelActiveVoiceRecording();
    const result = await api(`/api/profiles/${profileId}`);
    const profile = result.profile;
    setNativeBackAction(returnTo);
    main.innerHTML = `
      <button class="back-button" id="close-public-profile" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading public-profile-heading">${displayName(profile)}<span class="profile-age">, ${profile.age}</span></h1>
      <section class="profile-panel public-profile-panel">
        ${renderPhotoGallery(profile, "public-gallery")}
        <p class="profile-meta">⌖ ${escapeHtml(profile.city)}</p>
        ${profile.description
          ? `<p class="public-profile-description">${escapeHtml(profile.description)}</p>`
          : "<p class=\"profile-hint\">Пользователь не добавил описание.</p>"}
        ${renderProfileTags(profile.profile_tags)}
        ${profile.quiz_percent !== null && profile.quiz_percent !== undefined
          ? `<p class="profile-quiz-rating">♛ Рейтинг теста: ${renderPercent(profile.quiz_percent)}</p>`
          : ""}
        <div class="public-profile-actions">
          <button class="primary-button" id="like-public-profile" type="button">
            ❤️ Нравится
          </button>
          <button class="secondary-button" id="message-like-public-profile" type="button">
            💌 Лайк с сообщением
          </button>
          <button class="secondary-button" id="block-public-profile" type="button">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg>
            <span>${state.me?.is_admin && !profile.is_admin
              ? "Заблокировать пользователя"
              : "Заблокировать"}</span>
          </button>
          <button class="secondary-button" id="report-public-profile" type="button">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-alert"></use></svg>
            Пожаловаться
          </button>
        </div>
      </section>`;
    loadGalleryPhotos();
    document.getElementById("close-public-profile").addEventListener(
      "click",
      returnTo,
    );
    document.getElementById("like-public-profile").addEventListener(
      "click",
      () => runAction(() => likePublicProfile(profile.id)),
    );
    document.getElementById("message-like-public-profile").addEventListener(
      "click",
      () => openLikeMessageComposer((message) =>
        likePublicProfile(profile.id, message)),
    );
    document.getElementById("block-public-profile").addEventListener(
      "click",
      () => state.me?.is_admin && !profile.is_admin
        ? runAction(() => openAdminBanDialog(profile.id, profile.name, returnTo))
        : runAction(() => blockPublicProfile(profile.id)),
    );
    document.getElementById("report-public-profile").addEventListener(
      "click",
      () => runAction(() => reportPublicProfile(profile.id)),
    );
  }

  async function likePublicProfile(profileId, message = "") {
    const result = await api("/api/discover/decision", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, action: "like", message }),
    });
    if (result.matched) {
      telegram?.HapticFeedback?.notificationOccurred("success");
      showToast("Это взаимно! У вас мэтч 💘");
      return;
    }
    showToast(message ? "Лайк с сообщением отправлен ❤️" : "Симпатия отправлена ❤️");
  }

  function openAdminDashboard() {
    setNativeBackAction(() => loadTab("profile"));
    main.innerHTML = `
      <button class="back-button" id="back-admin-dashboard" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">Администрирование</h1>
      <section class="profile-settings-card profile-entry-list admin-entry-list"
        aria-label="Разделы администрирования">
        <button class="profile-setting-row profile-card-action" id="open-admin-reports" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-alert"></use></svg></span>
          <span class="setting-copy">
            <strong>Жалобы</strong>
            <small>Жалобы пользователей</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row profile-card-action" id="open-admin-support" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-chat"></use></svg></span>
          <span class="setting-copy">
            <strong>Обращения</strong>
            <small>Сообщения пользователей администрации</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row profile-card-action" id="open-admin-bans" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg></span>
          <span class="setting-copy">
            <strong>Блокировки</strong>
            <small>Заблокированные пользователи</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row profile-card-action" id="open-admin-history" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-refresh"></use></svg></span>
          <span class="setting-copy">
            <strong>История действий</strong>
            <small>Действия администраторов</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
        <button class="profile-setting-row profile-card-action" id="open-admin-statistics" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true">
            <path d="M5 26V6m0 20h23M10 22v-7m6 7V9m6 13v-5m6 5V4"
              fill="none" stroke="currentColor" stroke-linecap="round"
              stroke-linejoin="round" stroke-width="2.5"></path>
          </svg></span>
          <span class="setting-copy">
            <strong>Статистика</strong>
            <small>Показатели бота за выбранный период</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
      </section>`;
    document.getElementById("back-admin-dashboard").addEventListener(
      "click",
      () => loadTab("profile"),
    );
    document.getElementById("open-admin-reports").addEventListener(
      "click",
      () => runAction(openAdminReports),
    );
    document.getElementById("open-admin-support").addEventListener(
      "click",
      () => runAction(openAdminSupportRequests),
    );
    document.getElementById("open-admin-bans").addEventListener(
      "click",
      () => runAction(openAdminBans),
    );
    document.getElementById("open-admin-history").addEventListener(
      "click",
      () => runAction(openAdminHistory),
    );
    document.getElementById("open-admin-statistics").addEventListener(
      "click",
      () => runAction(() => openAdminStatistics()),
    );
  }

  function formatAdminDateInput(value) {
    const year = value.getFullYear();
    const month = String(value.getMonth() + 1).padStart(2, "0");
    const day = String(value.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  function renderAdminStatisticsChart(series) {
    const width = 360;
    const height = 240;
    const left = 42;
    const right = 334;
    const top = 18;
    const bottom = 190;
    const maximum = Math.max(
      1,
      ...series.flatMap((point) => [
        point.new_users,
        point.profiles_created,
        point.profiles_deleted,
      ]),
    );
    const x = (index) => series.length < 2
      ? (left + right) / 2
      : left + index / (series.length - 1) * (right - left);
    const y = (value) => bottom - value / maximum * (bottom - top);
    const line = (key) => series
      .map((point, index) => `${x(index)},${y(point[key])}`)
      .join(" ");
    const grid = [0, 0.5, 1].map((fraction) => {
      const position = bottom - fraction * (bottom - top);
      const value = Math.round(maximum * fraction);
      return `<line class="admin-statistics-grid-line" x1="${left}" y1="${position}"
          x2="${right}" y2="${position}"></line>
        <text class="admin-statistics-axis-label" x="${left - 8}" y="${position + 4}"
          text-anchor="end">${value}</text>`;
    }).join("");
    const labels = series.length
      ? [...new Set([0, Math.floor((series.length - 1) / 2), series.length - 1])]
        .map((index) => {
          const label = new Intl.DateTimeFormat("ru-RU", {
            day: "2-digit",
            month: "2-digit",
            timeZone: "UTC",
          }).format(new Date(`${series[index].date}T00:00:00Z`));
          return `<text class="admin-statistics-axis-label" x="${x(index)}"
            y="${bottom + 24}" text-anchor="middle">${label}</text>`;
        }).join("")
      : "";
    return `<svg class="admin-statistics-chart" viewBox="0 0 ${width} ${height}"
        role="img" aria-label="График новых пользователей и изменений анкет">
      ${grid}
      <polyline class="admin-statistics-line admin-statistics-line--users"
        points="${line("new_users")}"></polyline>
      <polyline class="admin-statistics-line admin-statistics-line--created"
        points="${line("profiles_created")}"></polyline>
      <polyline class="admin-statistics-line admin-statistics-line--deleted"
        points="${line("profiles_deleted")}"></polyline>
      ${labels}
    </svg>`;
  }

  async function openAdminStatistics(startDate = null, endDate = null) {
    const today = new Date();
    const initialEnd = formatAdminDateInput(today);
    const initialStartDate = new Date(today);
    initialStartDate.setDate(initialStartDate.getDate() - 29);
    const start = startDate || formatAdminDateInput(initialStartDate);
    const end = endDate || initialEnd;
    const query = new URLSearchParams({ start_date: start, end_date: end });
    const statistics = await api(`/api/admin/statistics?${query}`);
    const { totals } = statistics;
    setNativeBackAction(openAdminDashboard);
    main.innerHTML = `
      <button class="back-button" id="back-admin-statistics" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">Статистика</h1>
      <form class="admin-statistics-range" id="admin-statistics-range">
        <label>С <input class="chat-input" type="date" name="start_date"
          required value="${escapeHtml(start)}"></label>
        <label>По <input class="chat-input" type="date" name="end_date"
          required value="${escapeHtml(end)}"></label>
        <button class="primary-button" type="submit">Показать</button>
      </form>
      <p class="admin-statistics-note">
        События собираются с момента включения статистики. Старые анкеты показаны
        отдельно в текущем количестве. График группирует данные ${({
          day: "по дням",
          week: "по неделям",
          month: "по месяцам",
        })[statistics.bucket]}.
      </p>
      <section class="admin-statistics-cards" aria-label="Показатели за период">
        <article class="admin-statistics-card">
          <strong>${Number(totals.new_users).toLocaleString("ru-RU")}</strong>
          <span>Новые пользователи</span>
        </article>
        <article class="admin-statistics-card">
          <strong>${Number(totals.profiles_created).toLocaleString("ru-RU")}</strong>
          <span>Анкет создано</span>
        </article>
        <article class="admin-statistics-card">
          <strong>${Number(totals.profiles_deleted).toLocaleString("ru-RU")}</strong>
          <span>Анкет удалено</span>
        </article>
        <article class="admin-statistics-card">
          <strong>${Number(totals.matches_created).toLocaleString("ru-RU")}</strong>
          <span>Новых мэтчей</span>
        </article>
        <article class="admin-statistics-card">
          <strong>${Number(totals.reports_received).toLocaleString("ru-RU")}</strong>
          <span>Получено жалоб</span>
        </article>
        <article class="admin-statistics-card">
          <strong>${Number(statistics.current_profiles).toLocaleString("ru-RU")}</strong>
          <span>Анкет сейчас</span>
        </article>
      </section>
      <section class="admin-statistics-panel" aria-label="График статистики">
        <h2>Динамика за период</h2>
        ${renderAdminStatisticsChart(statistics.series)}
        <div class="admin-statistics-legend">
          <span class="admin-statistics-legend--users">Новые пользователи</span>
          <span class="admin-statistics-legend--created">Созданные анкеты</span>
          <span class="admin-statistics-legend--deleted">Удалённые анкеты</span>
        </div>
      </section>`;
    document.getElementById("back-admin-statistics").addEventListener(
      "click",
      openAdminDashboard,
    );
    document.getElementById("admin-statistics-range").addEventListener(
      "submit",
      (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const startInput = form.elements.namedItem("start_date");
        const endInput = form.elements.namedItem("end_date");
        runAction(() => openAdminStatistics(
          startInput.value,
          endInput.value,
        ));
      },
    );
  }

  async function openAdminReports() {
    const result = await api("/api/admin/reports");
    setNativeBackAction(openAdminDashboard);
    main.innerHTML = `
      <button class="back-button" id="back-admin-reports" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">Жалобы</h1>
      <section class="admin-report-list" aria-label="Список жалоб">
        ${result.reports.length ? result.reports.map((report) => `
          <article class="admin-report-card">
            <time>${formatFeedDate(report.created_at)}</time>
            <p class="admin-report-reason"><strong>Причина:</strong>
              ${escapeHtml(report.reason || "Не указана")}</p>
            <button class="admin-report-profile" type="button"
              data-admin-profile="${report.reporter_id}">
              <strong>Истец:</strong> ${escapeHtml(report.reporter_name || "Удалённый пользователь")}
            </button>
            <button class="admin-report-profile" type="button"
              data-admin-profile="${report.reported_id}">
              <strong>Ответчик:</strong> ${escapeHtml(report.reported_name || "Удалённый пользователь")}
            </button>
            ${report.is_admin
              ? `<p class="admin-report-status">Это администратор.</p>`
              : report.is_banned
                ? `<p class="admin-report-status">Пользователь заблокирован.</p>`
                : `<button class="secondary-button admin-ban-button" type="button"
                    data-admin-ban="${report.reported_id}"
                    data-admin-report-id="${report.id}"
                    data-admin-ban-name="${escapeHtml(report.reported_name || "")}">
                    Заблокировать ответчика
                  </button>`}
            <button class="secondary-button admin-dismiss-report-button" type="button"
              data-admin-dismiss-report="${report.id}">
              Закрыть без блокировки
            </button>
          </article>`).join("") : `
          <div class="empty-state">
            <h2>Жалоб пока нет</h2>
            <p>Новые обращения появятся здесь.</p>
          </div>`}
      </section>`;
    document.getElementById("back-admin-reports").addEventListener(
      "click",
      openAdminDashboard,
    );
    main.querySelectorAll("[data-admin-profile]").forEach((button) => {
      button.addEventListener("click", () => runAction(() =>
        openPublicProfile(Number(button.dataset.adminProfile), openAdminReports),
      ));
    });
    main.querySelectorAll("[data-admin-ban]").forEach((button) => {
      button.addEventListener("click", () => runAction(() =>
        openAdminBanDialog(
          Number(button.dataset.adminBan),
          button.dataset.adminBanName,
          openAdminReports,
          Number(button.dataset.adminReportId),
        ),
      ));
    });
    main.querySelectorAll("[data-admin-dismiss-report]").forEach((button) => {
      button.addEventListener("click", () => runAction(() =>
        dismissAdminReport(Number(button.dataset.adminDismissReport)),
      ));
    });
  }

  async function dismissAdminReport(reportId) {
    const confirmed = await confirmAction(
      "Закрыть жалобу без блокировки? Истец не получит уведомление.",
    );
    if (!confirmed) return;
    await api(`/api/admin/reports/${reportId}/dismiss`, { method: "POST" });
    showToast("Жалоба закрыта");
    await openAdminReports();
  }

  async function openAdminSupportRequests() {
    const result = await api("/api/admin/support");
    setNativeBackAction(openAdminDashboard);
    main.innerHTML = `
      <button class="back-button" id="back-admin-support" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">Обращения</h1>
      <section class="admin-report-list" aria-label="Обращения пользователей">
        ${result.requests.length ? result.requests.map((supportRequest) => `
          <button class="admin-report-card admin-support-request-card"
            type="button" data-admin-support-request="${supportRequest.id}">
            <time>${formatFeedDate(
              supportRequest.last_message_at || supportRequest.created_at,
            )}</time>
            <strong>Обращение ${supportRequest.id} ·
              ${escapeHtml(supportRequest.user_name)}</strong>
            <span class="person-preview">${escapeHtml(
              supportRequest.last_message || "Пользователь пока не написал сообщение",
            )}</span>
            <span class="admin-support-status ${supportRequest.status === "open"
              ? "is-open"
              : "is-closed"}">
              ${supportRequest.status === "open" ? "Открыто" : "Закрыто"}
            </span>
            ${supportRequest.unread_count
              ? `<span class="unread">${supportRequest.unread_count}</span>`
              : ""}
          </button>`).join("") : `
          <div class="empty-state">
            <h2>Обращений пока нет</h2>
            <p>Сообщения пользователей появятся здесь.</p>
          </div>`}
      </section>`;
    document.getElementById("back-admin-support").addEventListener(
      "click",
      openAdminDashboard,
    );
    main.querySelectorAll("[data-admin-support-request]").forEach((button) => {
      button.addEventListener("click", () => runAction(() =>
        openSupportChat(Number(button.dataset.adminSupportRequest), true),
      ));
    });
  }

  async function openAdminBans() {
    const result = await api("/api/admin/bans");
    setNativeBackAction(openAdminDashboard);
    main.innerHTML = `
      <button class="back-button" id="back-admin-bans" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
      <h1 class="page-heading">Заблокированные пользователи</h1>
      <section class="admin-report-list" aria-label="Список блокировок">
        ${result.bans.length ? result.bans.map((ban) => `
          <article class="admin-report-card admin-ban-card">
            <h2>${escapeHtml(ban.user_name || "Пользователь")}</h2>
            <p class="admin-report-reason"><strong>ID:</strong> ${ban.telegram_id}</p>
            <p class="admin-report-reason"><strong>Срок:</strong>
              ${ban.expires_at ? formatFeedDate(ban.expires_at) : "Навсегда"}</p>
            <p class="admin-report-reason"><strong>Причина:</strong>
              ${escapeHtml(ban.reason || "Не указана")}</p>
            <button class="secondary-button admin-unban-button" type="button"
              data-admin-unban="${ban.telegram_id}">
              Снять блокировку
            </button>
          </article>`).join("") : `
          <div class="empty-state">
            <h2>Активных блокировок нет</h2>
            <p>Заблокированные пользователи появятся здесь.</p>
          </div>`}
      </section>`;
    document.getElementById("back-admin-bans").addEventListener(
      "click",
      openAdminDashboard,
    );
    main.querySelectorAll("[data-admin-unban]").forEach((button) => {
      button.addEventListener("click", () => runAction(() =>
        removeAdminBan(Number(button.dataset.adminUnban)),
      ));
    });
  }

  function formatAdminBanDuration(seconds) {
    if (seconds === null || seconds === undefined) return "навсегда";
    return ({
      3600: "1 час",
      86400: "1 день",
      259200: "3 дня",
      604800: "неделю",
      2592000: "месяц",
    })[seconds] || `${Math.ceil(seconds / 86400)} дн.`;
  }

  function renderAdminHistoryProfile(userId, userName) {
    return `<button class="admin-history-profile" type="button"
      data-admin-history-profile="${userId}">${escapeHtml(userName || "Удалённый пользователь")}</button>`;
  }

  function renderAdminHistoryEntry(entry) {
    const actor = renderAdminHistoryProfile(entry.actor_id, entry.actor_name);
    const target = renderAdminHistoryProfile(entry.target_id, entry.target_name);
    let action;
    switch (entry.action_type) {
      case "ban":
        action = `${actor} заблокировал ${target} на ${formatAdminBanDuration(entry.duration_seconds)}.`;
        break;
      case "unban":
        action = `${actor} снял блокировку с ${target}.`;
        break;
      case "dismiss_report":
        action = `${actor} закрыл жалобу без блокировки.`;
        break;
      case "delete_post":
        action = `${actor} удалил публикацию пользователя ${target} (№${entry.item_id}).`;
        break;
      case "delete_comment":
        action = `${actor} удалил комментарий пользователя ${target} (№${entry.item_id}).`;
        break;
      case "close_support_request":
        action = `${actor} закрыл Обращение ${entry.item_id} пользователя ${target}.`;
        break;
      default:
        throw new Error(`Unknown admin action type: ${entry.action_type}`);
    }

    const reason = entry.reason
      ? `<p class="admin-history-detail"><strong>${entry.action_type === "unban"
          ? "Причина блокировки"
          : "Причина"}:</strong> ${escapeHtml(entry.reason)}</p>`
      : entry.action_type === "ban"
        ? `<p class="admin-history-detail"><strong>Причина:</strong> не указана</p>`
        : "";
    const report = entry.reporter_id !== null && entry.reporter_id !== undefined
      ? `<p class="admin-history-detail"><strong>Была жалоба:</strong>
          истец ${renderAdminHistoryProfile(entry.reporter_id, entry.reporter_name)},
          ответчик ${target}.${entry.report_reason
            ? ` Причина жалобы: ${escapeHtml(entry.report_reason)}.`
            : ""}</p>`
      : "";
    return `<article class="admin-report-card admin-history-entry">
      <time>${formatFeedDate(entry.created_at)}</time>
      <p class="admin-history-detail">${action}</p>
      ${reason}
      ${report}
    </article>`;
  }

  function bindAdminHistoryProfiles(container) {
    container.querySelectorAll("[data-admin-history-profile]").forEach((button) => {
      button.addEventListener("click", () => {
        const profileId = Number(button.dataset.adminHistoryProfile);
        runAction(() => profileId === state.me?.id
          ? loadTab("profile")
          : openPublicProfile(profileId, openAdminHistory));
      });
    });
  }

  async function openAdminHistory(beforeId = null) {
    const query = beforeId ? `?before_id=${encodeURIComponent(beforeId)}` : "";
    const result = await api(`/api/admin/history${query}`);
    setNativeBackAction(openAdminDashboard);

    if (beforeId) {
      const list = main.querySelector(".admin-history-list");
      if (!list) return openAdminHistory();
      const previousEntryCount = list.children.length;
      list.insertAdjacentHTML(
        "beforeend",
        result.history.map(renderAdminHistoryEntry).join(""),
      );
      Array.from(list.children).slice(previousEntryCount).forEach(
        bindAdminHistoryProfiles,
      );
    } else {
      main.innerHTML = `
        <button class="back-button" id="back-admin-history" type="button">
          <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
          Назад
        </button>
        <h1 class="page-heading">История действий</h1>
        <section class="admin-report-list admin-history-list" aria-label="История действий администраторов">
          ${result.history.length
            ? result.history.map(renderAdminHistoryEntry).join("")
            : `<div class="empty-state">
                <h2>Действий пока нет</h2>
                <p>Новые действия администраторов появятся здесь.</p>
              </div>`}
        </section>
        <div class="admin-history-pagination"></div>`;
      document.getElementById("back-admin-history").addEventListener(
        "click",
        openAdminDashboard,
      );
      bindAdminHistoryProfiles(main);
    }

    const pagination = main.querySelector(".admin-history-pagination");
    pagination.innerHTML = result.has_more
      ? `<button class="secondary-button admin-history-more" type="button"
          data-before-id="${result.next_before_id}">Показать ещё</button>`
      : "";
    const moreButton = pagination.querySelector(".admin-history-more");
    moreButton?.addEventListener("click", () => {
      const cursor = Number(moreButton.dataset.beforeId);
      moreButton.disabled = true;
      runAction(async () => {
        try {
          await openAdminHistory(cursor);
        } catch (error) {
          moreButton.disabled = false;
          throw error;
        }
      });
    });

  }

  async function openAdminBanDialog(userId, userName, returnTo, reportId = null) {
    const banSettings = await openAdminBanComposer(userName);
    if (!banSettings) return;
    await api(`/api/admin/bans/${userId}`, {
      method: "POST",
      body: JSON.stringify(reportId
        ? { ...banSettings, report_id: reportId }
        : banSettings),
    });
    showToast(reportId
      ? "Жалоба рассмотрена, пользователь заблокирован"
      : "Пользователь заблокирован");
    await returnTo();
  }

  function openAdminBanComposer(userName) {
    const layer = document.createElement("div");
    layer.className = "settings-backdrop";
    layer.innerHTML = `
      <section class="search-settings-sheet report-sheet admin-ban-sheet"
        role="dialog" aria-modal="true" aria-labelledby="admin-ban-title">
        <div class="sheet-handle" aria-hidden="true"></div>
        <div class="sheet-heading">
          <h2 id="admin-ban-title">Блокировка пользователя</h2>
          <button class="icon-button close-settings" type="button"
            aria-label="Закрыть">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-close"></use></svg>
          </button>
        </div>
        <p class="admin-ban-target">${escapeHtml(userName || "Пользователь")}</p>
        <form class="preferences-form" id="admin-ban-form">
          <label class="field-label" for="admin-ban-duration">Срок блокировки</label>
          <select class="chat-input" id="admin-ban-duration" required>
            <option value="hour">1 час</option>
            <option value="day">1 день</option>
            <option value="three-days">3 дня</option>
            <option value="week">Неделя</option>
            <option value="month">Месяц</option>
            <option value="forever">Навсегда</option>
          </select>
          <label class="field-label" for="admin-ban-reason">Причина (необязательно)</label>
          <textarea class="chat-input" id="admin-ban-reason" maxlength="500"
            placeholder="Причину увидит пользователь"></textarea>
          <div class="report-form-actions">
            <button class="secondary-button" type="button" data-admin-ban-cancel>
              Отмена
            </button>
            <button class="primary-button" type="submit">Заблокировать</button>
          </div>
        </form>
      </section>`;
    document.body.append(layer);
    return new Promise((resolve) => {
      let settled = false;
      const close = (settings = null) => {
        if (settled) return;
        settled = true;
        layer.remove();
        resolve(settings);
      };
      layer.querySelector(".close-settings").addEventListener("click", () => close());
      layer.querySelector("[data-admin-ban-cancel]").addEventListener("click", () => close());
      layer.addEventListener("click", (event) => {
        if (event.target === layer) close();
      });
      layer.querySelector("#admin-ban-form").addEventListener("submit", (event) => {
        event.preventDefault();
        close({
          duration: layer.querySelector("#admin-ban-duration").value,
          reason: layer.querySelector("#admin-ban-reason").value.trim(),
        });
      });
      layer.querySelector("#admin-ban-duration").focus();
    });
  }

  async function removeAdminBan(userId) {
    if (!await confirmAction("Снять блокировку с пользователя?")) return;
    await api(`/api/admin/bans/${userId}`, { method: "DELETE" });
    showToast("Блокировка снята");
    await openAdminBans();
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
    const report = await openReportComposer();
    if (!report) return;
    const result = await api(`/api/profiles/${profileId}/report`, {
      method: "POST",
      body: JSON.stringify(report),
    });
    if (result.already_reported) {
      showToast("Ты уже отправляла жалобу на эту анкету");
      return;
    }
    showToast(result.notification_warning
      ? "Жалоба сохранена, но администрацию не удалось уведомить"
      : "Жалоба отправлена модератору");
  }

  function openReportComposer() {
    const layer = document.createElement("div");
    layer.className = "settings-backdrop";
    layer.innerHTML = `
      <section class="search-settings-sheet report-sheet" role="dialog"
        aria-modal="true" aria-labelledby="report-title">
        <div class="sheet-handle" aria-hidden="true"></div>
        <div class="sheet-heading">
          <h2 id="report-title">Причина жалобы</h2>
          <button class="icon-button close-settings" type="button"
            aria-label="Закрыть">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-close"></use></svg>
          </button>
        </div>
        <form class="preferences-form" id="report-form">
          <label class="field-label" for="report-reason">Выбери причину</label>
          <select class="chat-input" id="report-reason" name="reason_type" required>
            <option value="spam">Спам или реклама</option>
            <option value="harassment">Оскорбления или травля</option>
            <option value="inappropriate_content">Неприемлемый контент</option>
            <option value="fake_profile">Фейковый профиль</option>
            <option value="scam">Мошенничество или обман</option>
            <option value="other">Другое</option>
          </select>
          <label class="report-details-field hidden" for="report-details">
            <span class="field-label">Опиши причину</span>
            <textarea class="chat-input" id="report-details"
              name="reason_details" maxlength="500"
              placeholder="До 500 символов"></textarea>
          </label>
          <div class="report-form-actions">
            <button class="secondary-button" type="button" data-report-cancel>
              Отмена
            </button>
            <button class="primary-button" type="submit">Отправить жалобу</button>
          </div>
        </form>
      </section>`;
    document.body.appendChild(layer);

    return new Promise((resolve) => {
      let settled = false;
      const close = (report = null) => {
        if (settled) return;
        settled = true;
        layer.remove();
        resolve(report);
      };
      const reasonSelect = layer.querySelector("#report-reason");
      const detailsField = layer.querySelector(".report-details-field");
      const detailsInput = layer.querySelector("#report-details");
      reasonSelect.addEventListener("change", () => {
        const isOther = reasonSelect.value === "other";
        detailsField.classList.toggle("hidden", !isOther);
        detailsInput.required = isOther;
        if (isOther) detailsInput.focus();
      });
      layer.querySelector(".close-settings").addEventListener("click", () => close());
      layer.querySelector("[data-report-cancel]").addEventListener("click", () => close());
      layer.addEventListener("click", (event) => {
        if (event.target === layer) close();
      });
      layer.querySelector("#report-form").addEventListener("submit", (event) => {
        event.preventDefault();
        close({
          reason_type: reasonSelect.value,
          reason_details: detailsInput.value.trim(),
        });
      });
      reasonSelect.focus();
    });
  }

  async function loadChats() {
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.poll = null;
    state.partner = null;
    state.systemChat = false;
    state.supportChat = null;
    state.anonymousChatId = null;
    state.anonymousRoom = null;
    state.chatSection = "regular";
    document.querySelector(".bottom-nav").classList.remove("hidden");
    setActiveTab("chats");
    const result = await api("/api/chats");
    updateBadges(null, totalUnreadChats(result));
    main.innerHTML = `
      <h1 class="page-heading">Твои чаты</h1>
      <section class="content-list">
        <div class="person-row anonymous-section-entry" data-open-anonymous-section
          role="button" tabindex="0" aria-label="Открыть анонимный раздел">
          <span class="avatar anonymous-avatar" aria-hidden="true">?</span>
          <span class="person-copy">
            <span class="person-name">Анонимно</span>
            <span class="person-preview">Поиск собеседника и анонимные чаты</span>
          </span>
          ${result.anonymous_unread_count
            ? `<span class="unread">${result.anonymous_unread_count}</span>`
            : ""}
        </div>
        <div class="person-row system-chat-row" data-open-system-chat
          role="button" tabindex="0" aria-label="Открыть системный чат">
          <span class="avatar system-chat-avatar" aria-hidden="true">
            <svg class="ui-icon" viewBox="0 0 32 32"><use href="#aero-heart"></use></svg>
          </span>
          <span class="person-copy">
            <span class="person-name">${escapeHtml(result.system_chat.name)}</span>
            <span class="person-preview">${escapeHtml(result.system_chat.last_message)}</span>
          </span>
          ${result.system_chat.unread_count
            ? `<span class="unread">${result.system_chat.unread_count}</span>`
            : ""}
        </div>
        ${result.support_request ? `
          <div class="person-row support-request-row"
            data-open-support="${result.support_request.id}"
            role="button" tabindex="0" aria-label="Открыть обращение к администрации">
            <span class="avatar support-avatar" aria-hidden="true">✉</span>
            <span class="person-copy">
              <span class="person-name">Обращение №${result.support_request.id} к администрации</span>
              <span class="person-preview">${escapeHtml(result.support_request.last_message)}</span>
            </span>
            ${result.support_request.unread_count
              ? `<span class="unread">${result.support_request.unread_count}</span>`
              : ""}
          </div>` : ""}
        ${result.chats.map((chat) => `
          <div class="person-row" data-open-chat="${chat.id}" role="button" tabindex="0">
            ${chat.has_photo ? `<img class="avatar" data-photo-id="${chat.id}" alt="">` : `<span class="avatar"></span>`}
            <span class="person-copy">
              <span class="person-name">${displayName(chat)}, ${chat.age}</span>
              <span class="person-preview">${escapeHtml(chat.last_message || chat.city)}</span>
              ${chat.quiz_percent !== null && chat.quiz_percent !== undefined
                ? `<small class="quiz-card-rating">♛ ${renderPercent(chat.quiz_percent)}</small>`
                : ""}
            </span>
            ${chat.unread_count ? `<span class="unread">${chat.unread_count}</span>` : ""}
          </div>`).join("")}
      </section>`;
    const anonymousSection = main.querySelector("[data-open-anonymous-section]");
    const openAnonymousSection = () => runAction(loadAnonymousChats);
    anonymousSection.addEventListener("click", openAnonymousSection);
    anonymousSection.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      openAnonymousSection();
    });
    const systemChatRow = main.querySelector("[data-open-system-chat]");
    systemChatRow.addEventListener("click", () => runAction(openSystemChat));
    systemChatRow.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      runAction(openSystemChat);
    });
    const supportRow = main.querySelector("[data-open-support]");
    if (supportRow) {
      const openSupport = () => runAction(() =>
        openSupportChat(Number(supportRow.dataset.openSupport), false),
      );
      supportRow.addEventListener("click", openSupport);
      supportRow.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        openSupport();
      });
    }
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

  async function loadAnonymousChats() {
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.poll = null;
    state.partner = null;
    state.systemChat = false;
    state.supportChat = null;
    state.anonymousChatId = null;
    state.anonymousRoom = null;
    state.chatSection = "anonymous";
    document.querySelector(".bottom-nav").classList.remove("hidden");
    setActiveTab("chats");
    setNativeBackAction(() => runAction(loadChats));
    const [status, chats] = await Promise.all([
      api("/api/anonymous/status"),
      api("/api/chats"),
    ]);
    updateBadges(null, totalUnreadChats(chats));
    renderAnonymousChats(status);
  }

  function formatAnonymousPreferences(preferences) {
    const genders = {
      male: "Мужчина",
      female: "Женщина",
      all: "Любой пол",
    };
    return [
      genders[preferences.gender] || "Любой пол",
      preferences.age ? `${preferences.age} лет` : "Любой возраст",
      preferences.city ? escapeHtml(preferences.city) : "Любой город",
    ].join(" · ");
  }

  function renderAnonymousSearchForm() {
    return `<section class="profile-panel anonymous-search-panel">
      <h2>Найти собеседника</h2>
      <p class="profile-hint">Укажи, с кем хочешь пообщаться. Совпадение должно подойти вам обоим.</p>
      <form class="anonymous-search-form" id="anonymous-search-form">
        <label class="field-label" for="anonymous-gender">Пол собеседника</label>
        <select class="chat-input profile-field" id="anonymous-gender" name="gender">
          <option value="all">Не важно</option>
          <option value="male">Мужской</option>
          <option value="female">Женский</option>
        </select>
        <div class="anonymous-age-control">
          <div class="anonymous-age-heading">
            <label class="field-label" id="anonymous-age-label" for="anonymous-age">Возраст собеседника</label>
            <output id="anonymous-age-value" for="anonymous-age">Не важно</output>
          </div>
          <input class="anonymous-age-slider" id="anonymous-age" name="age"
            type="range" min="18" max="100" step="1" value="100"
            aria-labelledby="anonymous-age-label" aria-valuetext="Не важно">
          <div class="anonymous-age-limits" aria-hidden="true">
            <span>18 лет</span><span>Не важно</span>
          </div>
        </div>
        <label class="field-label" for="anonymous-city">Город собеседника</label>
        <input class="chat-input profile-field" id="anonymous-city" name="city"
          maxlength="100" placeholder="Не важно">
        <button class="primary-button" type="submit">Начать поиск</button>
      </form>
      <p class="profile-hint">Пока вы не откроете профиль, имена и анкеты скрыты.</p>
    </section>`;
  }

  function renderAnonymousChats(status) {
    const searchPanel = status.status === "searching"
      ? `<section class="profile-panel anonymous-searching" aria-live="polite">
          <span class="anonymous-search-spinner" aria-hidden="true"></span>
          <h2>Ищем собеседника…</h2>
          <p>Параметры: ${formatAnonymousPreferences(status.preferences)}.</p>
          <p class="profile-hint">Поиск продолжится, даже если ты закроешь приложение. Мы сообщим, когда найдём совпадение.</p>
          <button class="secondary-button" id="cancel-anonymous-search" type="button">Отменить поиск</button>
        </section>`
      : status.status === "matched"
        ? `<section class="content-list">
            <div class="person-row anonymous-chat-row" data-open-anonymous-chat="${status.chat_id}"
              role="button" tabindex="0">
              <span class="avatar anonymous-avatar" aria-hidden="true">?</span>
              <span class="person-copy">
                <span class="person-name">Анонимный собеседник</span>
                <span class="person-preview">${escapeHtml(status.last_message || "Профили скрыты — начни разговор")}</span>
              </span>
              ${status.unread_count
                ? `<span class="unread">${status.unread_count}</span>`
                : ""}
            </div>
          </section>`
        : renderAnonymousSearchForm();
    main.innerHTML = `
      <button class="back-button" id="back-to-chat-list" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Чаты
      </button>
      <h1 class="page-heading">Анонимно</h1>
      ${searchPanel}`;
    document.getElementById("back-to-chat-list").addEventListener(
      "click",
      () => runAction(loadChats),
    );

    if (status.status === "searching") {
      document.getElementById("cancel-anonymous-search").addEventListener(
        "click",
        () => runAction(cancelAnonymousSearchFromUi),
      );
      state.poll = window.setInterval(
        () => pollAnonymousSearch().catch((error) => showToast(error.message)),
        5000,
      );
    } else if (status.status === "matched") {
      const chatRow = main.querySelector("[data-open-anonymous-chat]");
      const open = () => runAction(
        () => openAnonymousChat(Number(chatRow.dataset.openAnonymousChat)),
      );
      chatRow.addEventListener("click", open);
      chatRow.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        open();
      });
    } else {
      const form = document.getElementById("anonymous-search-form");
      const ageSlider = document.getElementById("anonymous-age");
      const ageValue = document.getElementById("anonymous-age-value");
      const updateAgePreference = () => {
        ageValue.value = Number(ageSlider.value) === Number(ageSlider.max)
          ? "Не важно"
          : `${ageSlider.value} лет`;
        ageValue.textContent = ageValue.value;
        ageSlider.setAttribute("aria-valuetext", ageValue.value);
      };
      ageSlider.addEventListener("input", updateAgePreference);
      updateAgePreference();
      form.addEventListener(
        "submit",
        (event) => runAction(() => startAnonymousSearchFromForm(event)),
      );
    }
  }

  async function startAnonymousSearchFromForm(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = form.querySelector('button[type="submit"]');
    const values = Object.fromEntries(new FormData(form));
    const selectedAge = Number(values.age);
    const preferences = {
      gender: values.gender,
      age: selectedAge < 100 ? selectedAge : null,
      city: values.city.trim() || null,
    };
    submit.disabled = true;
    try {
      await api("/api/anonymous/search", {
        method: "POST",
        body: JSON.stringify(preferences),
      });
      await loadAnonymousChats();
    } catch (error) {
      submit.disabled = false;
      showToast(error.message);
    }
  }

  async function cancelAnonymousSearchFromUi() {
    await api("/api/anonymous/search", { method: "DELETE" });
    window.clearInterval(state.poll);
    state.poll = null;
    await loadAnonymousChats();
  }

  async function pollAnonymousSearch() {
    if (state.tab !== "chats" || state.chatSection !== "anonymous") return;
    const status = await api("/api/anonymous/status");
    if (status.status === "searching") return;
    window.clearInterval(state.poll);
    state.poll = null;
    if (status.status === "matched") showToast("Нашёлся анонимный собеседник!");
    renderAnonymousChats(status);
  }

  async function loadMatches() {
    state.connectionsView = "matches";
    setActiveTab("connections");
    const result = await api("/api/matches");
    const header = renderConnectionsHeader("matches");
    if (!result.matches.length) {
      main.innerHTML = `${header}
        <section class="empty-state">
          <div class="empty-icon">💘</div>
          <h2>Пока нет мэтчей</h2>
          <p>Когда симпатия станет взаимной, ваши мэтчи появятся здесь.</p>
          <button class="primary-button" id="empty-action">Начать знакомиться</button>
        </section>`;
      bindConnectionsTabs();
      document.getElementById("empty-action").addEventListener(
        "click",
        () => runAction(discover),
      );
      return;
    }
    main.innerHTML = `
      ${header}
      <section class="content-list">
        ${result.matches.map((match) => `
          <article class="match-card">
            <div class="person-row match-person" data-open-profile="${match.id}" role="button" tabindex="0">
              ${match.has_photo ? `<img class="avatar" data-photo-id="${match.id}" alt="">` : `<span class="avatar"></span>`}
              <span class="person-copy">
                <span class="person-name">${displayName(match)}, ${match.age}</span>
                <span class="person-preview">${escapeHtml(match.city)}</span>
                ${match.quiz_percent !== null && match.quiz_percent !== undefined
                  ? `<small class="quiz-card-rating">♛ ${renderPercent(match.quiz_percent)}</small>`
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
    bindConnectionsTabs();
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
    await loadMatches();
    const chats = await api("/api/chats");
    updateBadges(null, totalUnreadChats(chats));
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
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.pendingFile = null;
    state.pendingVoiceDuration = null;
    state.messages = [];
    state.systemChat = false;
    state.supportChat = null;
    state.anonymousChatId = null;
    state.anonymousRoom = null;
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

  async function openAnonymousChat(chatId) {
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.pendingFile = null;
    state.pendingVoiceDuration = null;
    state.messages = [];
    state.partner = null;
    state.systemChat = false;
    state.supportChat = null;
    state.anonymousChatId = chatId;
    state.anonymousRoom = null;
    document.querySelector(".bottom-nav").classList.add("hidden");
    await refreshAnonymousChat(true);
    if (state.anonymousChatId !== null) {
      state.poll = window.setInterval(
        () => refreshAnonymousChat(false).catch((error) => showToast(error.message)),
        5000,
      );
    }
  }

  async function refreshAnonymousChat(initial) {
    if (state.anonymousChatId === null) return;
    const oldInput = document.getElementById("anonymous-chat-input");
    const draft = oldInput?.value || "";
    const wasFocused = document.activeElement === oldInput;
    const oldList = main.querySelector(".chat-messages");
    const wasAtBottom = !oldList
      || oldList.scrollHeight - oldList.scrollTop - oldList.clientHeight < 48;
    let result;
    try {
      result = await api(`/api/anonymous/chats/${state.anonymousChatId}`);
    } catch (error) {
      if (error.status === 404) {
        window.clearInterval(state.poll);
        state.poll = null;
        state.anonymousChatId = null;
        state.anonymousRoom = null;
        showToast("Анонимный чат завершён");
        document.querySelector(".bottom-nav").classList.remove("hidden");
        await loadAnonymousChats();
        return;
      }
      throw error;
    }

    const previousMessages = state.messages;
    const previousPartnerProfileId = state.anonymousRoom?.partner_profile?.id || null;
    const previousOwnReveal = state.anonymousRoom?.my_profile_revealed || false;
    state.anonymousRoom = result;
    state.messages = result.messages;
    const profileChanged = previousPartnerProfileId
      !== (result.partner_profile?.id || null)
      || previousOwnReveal !== result.my_profile_revealed;
    const isAppend = !initial
      && !profileChanged
      && previousMessages.length <= result.messages.length
      && previousMessages.every(
        (message, index) => message.id === result.messages[index]?.id,
      );

    if (initial || profileChanged || !isAppend) {
      renderAnonymousChat();
      const input = document.getElementById("anonymous-chat-input");
      input.value = draft;
      if (wasFocused) input.focus();
    } else {
      const addedMessages = result.messages.slice(previousMessages.length);
      if (addedMessages.length) appendAnonymousMessages(addedMessages, wasAtBottom);
    }
  }

  function renderAnonymousRevealedProfile(profile) {
    return `<section class="anonymous-revealed-profile">
      ${profile.has_photo
        ? `<img class="avatar" data-anonymous-photo-id="${profile.id}" alt="">`
        : `<span class="avatar"></span>`}
      <div class="person-copy">
        <span class="person-name">${displayName(profile)}, ${profile.age}</span>
        <span class="person-preview">${escapeHtml(profile.city)}</span>
        ${profile.description
          ? `<p class="profile-description">${escapeHtml(profile.description)}</p>`
          : ""}
        ${renderProfileTags(profile.profile_tags)}
      </div>
    </section>`;
  }

  function renderAnonymousChat() {
    const room = state.anonymousRoom;
    const messages = state.messages.map(renderAnonymousMessage).join("");
    setNativeBackAction(loadAnonymousChats);
    main.innerHTML = `
      <section class="chat-screen anonymous-chat-screen">
        <header class="chat-header">
          <button id="back-anonymous-chats" class="chat-back" aria-label="Назад">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
          </button>
          <span class="avatar anonymous-avatar" aria-hidden="true">?</span>
          <div class="person-copy">
            <span class="person-name">Анонимный собеседник</span>
            <span class="person-preview">${room.partner_profile
              ? "Профиль собеседника открыт"
              : "Профили скрыты"}</span>
          </div>
        </header>
        ${room.partner_profile
          ? renderAnonymousRevealedProfile(room.partner_profile)
          : `<p class="anonymous-hidden-hint">Вы анонимны друг для друга, пока каждый сам не решит открыть свой профиль.</p>`}
        <div class="anonymous-chat-controls">
          ${room.my_profile_revealed
            ? `<span class="profile-hint">Ты уже открыл свой профиль собеседнику.</span>`
            : `<button class="secondary-button" id="reveal-anonymous-profile" type="button">Открыть мой профиль</button>`}
          <button class="secondary-button anonymous-end-button"
            id="end-anonymous-chat" type="button">Завершить чат</button>
        </div>
        <div class="chat-messages">${messages || `<p class="person-preview">Напиши первое сообщение анонимно.</p>`}</div>
        <form class="chat-form" id="anonymous-chat-form">
          <input class="chat-input" id="anonymous-chat-input" maxlength="3900"
            autocomplete="off" placeholder="Сообщение анонимно…">
          <button class="send-button" aria-label="Отправить">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-send"></use></svg>
          </button>
        </form>
      </section>`;
    document.getElementById("back-anonymous-chats").addEventListener(
      "click",
      loadAnonymousChats,
    );
    document.getElementById("anonymous-chat-form").addEventListener(
      "submit",
      sendAnonymousChatMessage,
    );
    document.getElementById("end-anonymous-chat").addEventListener(
      "click",
      () => runAction(endAnonymousChat),
    );
    document.getElementById("reveal-anonymous-profile")?.addEventListener(
      "click",
      () => runAction(revealMyAnonymousProfile),
    );
    const photo = main.querySelector("[data-anonymous-photo-id]");
    if (photo) loadPhoto(Number(photo.dataset.anonymousPhotoId), photo);
    const list = main.querySelector(".chat-messages");
    list.scrollTop = list.scrollHeight;
  }

  function renderAnonymousMessage(message) {
    return `<div class="bubble ${message.is_own ? "mine" : "theirs"}">
      <div class="chat-caption">${escapeHtml(message.text)}</div>
    </div>`;
  }

  function appendAnonymousMessages(messages, wasAtBottom) {
    const list = main.querySelector(".chat-messages");
    if (!list) return;
    if (!state.messages.length) return;
    list.querySelector(".person-preview")?.remove();
    list.insertAdjacentHTML(
      "beforeend",
      messages.map(renderAnonymousMessage).join(""),
    );
    if (wasAtBottom) list.scrollTop = list.scrollHeight;
  }

  async function sendAnonymousChatMessage(event) {
    event.preventDefault();
    const input = document.getElementById("anonymous-chat-input");
    const text = input.value.trim();
    if (!text) return;
    input.disabled = true;
    try {
      const result = await api(
        `/api/anonymous/chats/${state.anonymousChatId}/messages`,
        {
          method: "POST",
          body: JSON.stringify({ text }),
        },
      );
      if (result.filtered) {
        showToast("Сообщение скрыто фильтром собеседника");
        return;
      }
      input.value = "";
      await refreshAnonymousChat(false);
    } catch (error) {
      showToast(error.message);
    } finally {
      const currentInput = document.getElementById("anonymous-chat-input");
      if (currentInput) {
        currentInput.disabled = false;
        currentInput.focus();
      }
    }
  }

  async function revealMyAnonymousProfile() {
    const confirmed = await confirmAction(
      "Собеседник увидит твоё имя и данные анкеты. После отправки их нельзя будет скрыть у него. Продолжить?",
    );
    if (!confirmed) return;
    await api(`/api/anonymous/chats/${state.anonymousChatId}/reveal`, {
      method: "POST",
    });
    await refreshAnonymousChat(false);
  }

  async function endAnonymousChat() {
    const confirmed = await confirmAction(
      "Завершить разговор? Переписка будет удалена для обоих.",
    );
    if (!confirmed) return;
    await api(`/api/anonymous/chats/${state.anonymousChatId}/close`, {
      method: "POST",
    });
    window.clearInterval(state.poll);
    state.poll = null;
    state.anonymousChatId = null;
    state.anonymousRoom = null;
    state.messages = [];
    document.querySelector(".bottom-nav").classList.remove("hidden");
    showToast("Анонимный чат завершён");
    await loadAnonymousChats();
  }

  async function openSystemChat() {
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.poll = null;
    state.pendingFile = null;
    state.pendingVoiceDuration = null;
    state.messages = [];
    state.partner = null;
    state.supportChat = null;
    state.systemChat = true;
    document.querySelector(".bottom-nav").classList.add("hidden");
    await refreshSystemChat(true);
    if (state.systemChat) {
      state.poll = window.setInterval(
        () => refreshSystemChat(false).catch((error) => showToast(error.message)),
        5000,
      );
    }
  }

  async function startSupportRequest() {
    const result = await api("/api/support/requests", {
      method: "POST",
      body: JSON.stringify({}),
    });
    await openSupportChat(result.request_id, false);
  }

  async function openSupportChat(requestId, isAdmin) {
    cancelActiveVoiceRecording();
    window.clearInterval(state.poll);
    state.poll = null;
    state.pendingFile = null;
    state.pendingVoiceDuration = null;
    state.messages = [];
    state.partner = null;
    state.systemChat = false;
    state.anonymousChatId = null;
    state.anonymousRoom = null;
    state.supportChat = { id: requestId, isAdmin, request: null };
    document.querySelector(".bottom-nav").classList.add("hidden");
    await refreshSupportChat(true);
    if (state.supportChat?.request.status === "open") {
      state.poll = window.setInterval(
        () => refreshSupportChat(false).catch((error) => showToast(error.message)),
        5000,
      );
    }
  }

  async function refreshSupportChat(initial) {
    if (!state.supportChat) return;
    const supportChat = state.supportChat;
    const oldInput = document.getElementById("support-chat-input");
    const draft = oldInput?.value || "";
    const wasFocused = document.activeElement === oldInput;
    const oldList = main.querySelector(".chat-messages");
    const wasAtBottom = !oldList
      || oldList.scrollHeight - oldList.scrollTop - oldList.clientHeight < 48;
    let result;
    try {
      result = await api(
        `/api/support/requests/${supportChat.id}/messages`,
      );
    } catch (error) {
      if (!supportChat.isAdmin && error.status === 404) {
        window.clearInterval(state.poll);
        state.poll = null;
        state.supportChat = null;
        state.messages = [];
        document.querySelector(".bottom-nav").classList.remove("hidden");
        showToast("Обращение закрыто администрацией");
        await loadChats();
        return;
      }
      throw error;
    }
    if (state.supportChat !== supportChat) return;
    const previousMessages = state.messages;
    const statusChanged = supportChat.request?.status !== result.request.status;
    supportChat.request = result.request;
    state.messages = result.messages;
    const isAppend = !initial
      && !statusChanged
      && previousMessages.length <= result.messages.length
      && previousMessages.every(
        (message, index) => message.id === result.messages[index]?.id,
      );
    if (isAppend) {
      const addedMessages = result.messages.slice(previousMessages.length);
      if (addedMessages.length) appendSupportMessages(addedMessages);
    } else {
      renderSupportChat();
    }
    const newInput = document.getElementById("support-chat-input");
    if (newInput) {
      newInput.value = draft;
      if (wasFocused) newInput.focus();
    }
    const newList = main.querySelector(".chat-messages");
    if (newList && (initial || wasAtBottom)) {
      newList.scrollTop = newList.scrollHeight;
    }
    if (result.request.status !== "open") {
      window.clearInterval(state.poll);
      state.poll = null;
    }
  }

  function renderSupportChat() {
    const supportChat = state.supportChat;
    const supportRequest = supportChat.request;
    const messages = state.messages.map(renderChatMessage).join("");
    const isOpen = supportRequest.status === "open";
    const title = supportChat.isAdmin
      ? `Обращение ${supportRequest.id} · ${escapeHtml(supportRequest.user_name)}`
      : `Обращение №${supportRequest.id} · Администрация`;
    const backAction = leaveSupportChat;
    setNativeBackAction(backAction);
    main.innerHTML = `
      <section class="chat-screen support-chat-screen">
        <header class="chat-header">
          <button id="back-support-chat" class="chat-back" aria-label="Назад">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
          </button>
          <span class="avatar support-avatar" aria-hidden="true">✉</span>
          <div class="person-copy">
            <span class="person-name">${title}</span>
            <span class="person-preview">${isOpen ? "Обращение открыто" : "Обращение закрыто"}</span>
          </div>
        </header>
        ${supportChat.isAdmin && isOpen
          ? `<div class="support-chat-controls">
               <button class="secondary-button" id="close-support-request"
                 type="button">Закрыть обращение</button>
             </div>`
          : ""}
        <div class="chat-messages">${messages || `<p class="person-preview">${
          supportChat.isAdmin
            ? "Пользователь пока не написал сообщение."
            : "Напиши сообщение администрации."
        }</p>`}</div>
        ${isOpen
          ? `<form class="chat-form support-chat-form" id="support-chat-form">
               <input class="chat-input" id="support-chat-input" maxlength="3900"
                 autocomplete="off" placeholder="${supportChat.isAdmin
                   ? "Ответить пользователю…"
                   : "Сообщение…"}">
               <button class="send-button" aria-label="Отправить">
                 <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-send"></use></svg>
               </button>
             </form>`
          : `<p class="system-chat-note">Это обращение закрыто. Диалог больше недоступен.</p>`}
      </section>`;
    document.getElementById("back-support-chat").addEventListener(
      "click",
      backAction,
    );
    document.getElementById("support-chat-form")?.addEventListener(
      "submit",
      sendSupportMessage,
    );
    document.getElementById("close-support-request")?.addEventListener(
      "click",
      () => runAction(closeSupportChat),
    );
    const list = main.querySelector(".chat-messages");
    list.scrollTop = list.scrollHeight;
  }

  function appendSupportMessages(messages) {
    const list = main.querySelector(".chat-messages");
    if (!list || !state.messages.length) return;
    const wasAtBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 48;
    list.querySelector(".person-preview")?.remove();
    list.insertAdjacentHTML(
      "beforeend",
      messages.map(renderChatMessage).join(""),
    );
    if (wasAtBottom) list.scrollTop = list.scrollHeight;
  }

  async function sendSupportMessage(event) {
    event.preventDefault();
    const input = document.getElementById("support-chat-input");
    const text = input.value.trim();
    if (!text || !state.supportChat) return;
    const result = await api(`/api/support/requests/${state.supportChat.id}/messages`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    input.value = "";
    if (result.notification_warning) {
      showToast("Сообщение сохранено, но администрацию не удалось уведомить");
    }
    await refreshSupportChat(false);
  }

  async function closeSupportChat() {
    const supportChat = state.supportChat;
    if (!supportChat?.isAdmin || !supportChat.request
      || supportChat.request.status !== "open") return;
    if (!window.confirm("Закрыть обращение? Пользователь больше не сможет писать в этот диалог.")) {
      return;
    }
    await api(`/api/admin/support/${supportChat.id}/close`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    window.clearInterval(state.poll);
    state.poll = null;
    state.supportChat = null;
    state.messages = [];
    document.querySelector(".bottom-nav").classList.remove("hidden");
    showToast("Обращение закрыто");
    await openAdminSupportRequests();
  }

  function leaveSupportChat() {
    const isAdmin = state.supportChat?.isAdmin;
    window.clearInterval(state.poll);
    state.poll = null;
    state.supportChat = null;
    state.messages = [];
    document.querySelector(".bottom-nav").classList.remove("hidden");
    if (isAdmin) openAdminSupportRequests();
    else loadChats();
  }

  async function refreshChat(initial) {
    if (state.supportChat) return refreshSupportChat(initial);
    if (state.systemChat) return refreshSystemChat(initial);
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

  async function refreshSystemChat(initial) {
    if (!state.systemChat) return;
    const oldList = main.querySelector(".chat-messages");
    const oldScrollTop = oldList?.scrollTop || 0;
    const wasAtBottom = !oldList
      || oldList.scrollHeight - oldList.scrollTop - oldList.clientHeight < 48;
    const previousMessages = state.messages;
    const result = await api("/api/system-chat/messages");
    if (!state.systemChat) return;
    state.messages = result.messages;
    updateBadges(null, result.unread_count);
    const unchanged = previousMessages.length === result.messages.length
      && previousMessages.every(
        (message, index) => message.id === result.messages[index]?.id,
      );
    const isAppend = !initial
      && oldList
      && previousMessages.length <= result.messages.length
      && previousMessages.every(
        (message, index) => message.id === result.messages[index]?.id,
      );
    if (isAppend && result.messages.length > previousMessages.length) {
      appendChatMessages(result.messages.slice(previousMessages.length));
    } else if (!unchanged) {
      renderSystemChat();
    }
    const newList = main.querySelector(".chat-messages");
    if (!newList) return;
    if (initial || wasAtBottom) newList.scrollTop = newList.scrollHeight;
    else newList.scrollTop = oldScrollTop;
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
          <button class="attach-button voice-record-button" id="voice-record-button"
            type="button" aria-label="Записать голосовое" title="Записать голосовое">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true">
              <rect x="12" y="4" width="8" height="16" rx="4" fill="none"
                stroke="currentColor" stroke-width="2"></rect>
              <path d="M8 16a8 8 0 0 0 16 0M16 24v5m-5 0h10" fill="none"
                stroke="currentColor" stroke-width="2" stroke-linecap="round"></path>
            </svg>
          </button>
          <input class="chat-input" id="chat-input" maxlength="3900" autocomplete="off" placeholder="Сообщение…">
          <button class="send-button" aria-label="Отправить">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-send"></use></svg>
          </button>
        </form>
        <div class="voice-recording-status hidden" id="voice-recording-status"
          aria-live="off">
          <span class="voice-recording-dot" aria-hidden="true"></span>
          <span>Запись голосового · <time id="voice-recording-time">0:00</time></span>
          <button class="voice-record-cancel" id="voice-record-cancel"
            type="button">Отмена</button>
        </div>
        <div class="chat-attachment-pending ${state.pendingFile ? "" : "hidden"}" id="chat-attachment-pending">
          <span id="chat-attachment-name"></span>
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
    document.getElementById("voice-record-button").addEventListener(
      "click",
      () => runAction(toggleVoiceRecording),
    );
    document.getElementById("voice-record-cancel").addEventListener(
      "click",
      cancelActiveVoiceRecording,
    );
    document.getElementById("chat-file").addEventListener("change", (event) => {
      state.pendingFile = event.currentTarget.files[0] || null;
      state.pendingVoiceDuration = null;
      const pending = document.getElementById("chat-attachment-pending");
      pending.classList.toggle("hidden", !state.pendingFile);
      renderPendingChatAttachment();
      updateVoiceRecordingUi();
    });
    document.getElementById("clear-chat-attachment").addEventListener("click", () => {
      state.pendingFile = null;
      state.pendingVoiceDuration = null;
      document.getElementById("chat-file").value = "";
      renderPendingChatAttachment();
      updateVoiceRecordingUi();
    });
    main.querySelectorAll("[data-chat-media-id]").forEach((element) => {
      loadChatMedia(partner.id, element.dataset.chatMediaId, element);
    });
    const photo = document.getElementById("chat-photo");
    if (photo) loadPhoto(partner.id, photo);
    renderPendingChatAttachment();
    updateVoiceRecordingUi();
    const list = main.querySelector(".chat-messages");
    list.scrollTop = list.scrollHeight;
  }

  function renderSystemChat() {
    const messages = state.messages.map(renderChatMessage).join("");
    setNativeBackAction(loadChats);
    main.innerHTML = `
      <section class="chat-screen system-chat-screen">
        <header class="chat-header">
          <button id="back-chats" class="chat-back" aria-label="Назад">
            <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
          </button>
          <span class="avatar system-chat-avatar" aria-hidden="true">
            <svg class="ui-icon" viewBox="0 0 32 32"><use href="#aero-heart"></use></svg>
          </span>
          <div class="person-copy">
            <span class="person-name">ШУЕ Знакомства</span>
            <span class="person-preview">Системные уведомления</span>
          </div>
        </header>
        <div class="chat-messages">${messages}</div>
        <p class="system-chat-note">Это служебный чат. Ответить на сообщения здесь нельзя.</p>
        <div class="system-chat-actions">
          <button class="primary-button" id="start-support-request"
            type="button">Обратиться к администрации</button>
        </div>
      </section>`;
    document.getElementById("back-chats").addEventListener("click", loadChats);
    document.getElementById("start-support-request").addEventListener(
      "click",
      () => runAction(startSupportRequest),
    );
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

  function formatVoiceDuration(seconds) {
    const elapsed = Math.max(0, Math.floor(seconds));
    return `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, "0")}`;
  }

  function renderPendingChatAttachment() {
    const pending = document.getElementById("chat-attachment-pending");
    const name = document.getElementById("chat-attachment-name");
    if (!pending || !name) return;
    pending.classList.toggle("hidden", !state.pendingFile);
    name.textContent = state.pendingVoiceDuration === null
      ? state.pendingFile?.name || ""
      : `Голосовое сообщение · ${formatVoiceDuration(state.pendingVoiceDuration)}`;
  }

  function updateVoiceRecordingUi() {
    const isRecording = state.voiceRecorder?.state === "recording";
    const button = document.getElementById("voice-record-button");
    if (button) {
      button.classList.toggle("recording", isRecording);
      button.setAttribute(
        "aria-label",
        isRecording ? "Остановить запись голосового" : "Записать голосовое",
      );
      button.disabled = Boolean(state.pendingFile) && !isRecording;
      button.title = isRecording
        ? "Остановить запись голосового"
        : "Записать голосовое";
      button.innerHTML = isRecording
        ? '<span class="voice-stop-icon" aria-hidden="true"></span>'
        : `<svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true">
            <rect x="12" y="4" width="8" height="16" rx="4" fill="none"
              stroke="currentColor" stroke-width="2"></rect>
            <path d="M8 16a8 8 0 0 0 16 0M16 24v5m-5 0h10" fill="none"
              stroke="currentColor" stroke-width="2" stroke-linecap="round"></path>
          </svg>`;
    }

    const status = document.getElementById("voice-recording-status");
    status?.classList.toggle("hidden", !isRecording);
    const time = document.getElementById("voice-recording-time");
    if (time && isRecording) {
      time.textContent = formatVoiceDuration(
        (Date.now() - state.voiceStartedAt) / 1000,
      );
    }
  }

  function cancelActiveVoiceRecording() {
    state.voiceRequestId += 1;
    state.cancelVoiceRecording?.();
  }

  function toggleVoiceRecording() {
    if (state.voiceRecorder) {
      if (state.voiceRecorder.state === "recording") {
        state.voiceRecorder.stop();
        updateVoiceRecordingUi();
      }
      return;
    }
    return startVoiceRecording();
  }

  async function startVoiceRecording() {
    if (!state.partner) {
      throw new Error("Голосовые можно записывать только в личном чате.");
    }
    if (state.pendingFile) {
      throw new Error("Сначала отправь или убери выбранное вложение.");
    }
    if (
      !navigator.mediaDevices?.getUserMedia
      || typeof MediaRecorder === "undefined"
    ) {
      throw new Error("Запись голосовых не поддерживается этим браузером.");
    }

    const partnerId = state.partner.id;
    const requestId = ++state.voiceRequestId;
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      if (requestId !== state.voiceRequestId) return;
      if (["NotAllowedError", "SecurityError"].includes(error.name)) {
        throw new Error("Разреши доступ к микрофону, чтобы записать голосовое.");
      }
      if (error.name === "NotFoundError") {
        throw new Error("На устройстве не найден микрофон.");
      }
      throw new Error("Не удалось получить доступ к микрофону.");
    }

    if (
      requestId !== state.voiceRequestId
      || state.partner?.id !== partnerId
      || state.systemChat
      || !document.getElementById("voice-record-button")
    ) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    const supportedTypes = [
      "audio/webm;codecs=opus",
      "audio/ogg;codecs=opus",
      "audio/mp4",
      "audio/webm",
      "audio/ogg",
    ];
    const mimeType = supportedTypes.find(
      (type) => MediaRecorder.isTypeSupported?.(type),
    );
    let recorder;
    try {
      recorder = new MediaRecorder(
        stream,
        mimeType ? { mimeType } : undefined,
      );
    } catch (error) {
      stream.getTracks().forEach((track) => track.stop());
      throw new Error("Не удалось запустить запись на этом устройстве.");
    }

    const chunks = [];
    const startedAt = Date.now();
    const maxSize = 20 * 1024 * 1024;
    let recordedSize = 0;
    let discarded = false;
    let tooLarge = false;
    const stopTracks = () => stream.getTracks().forEach((track) => track.stop());
    const releaseRecorder = () => {
      if (state.voiceRecorder !== recorder) return;
      window.clearInterval(state.voiceTimer);
      state.voiceRecorder = null;
      state.voiceTimer = null;
      state.voiceStartedAt = 0;
      state.cancelVoiceRecording = null;
    };

    recorder.addEventListener("dataavailable", (event) => {
      if (!event.data.size || tooLarge) return;
      chunks.push(event.data);
      recordedSize += event.data.size;
      if (recordedSize > maxSize) {
        tooLarge = true;
        recorder.stop();
      }
    });
    recorder.addEventListener("error", () => {
      discarded = true;
      stopTracks();
      showToast("Запись голосового прервалась. Попробуй ещё раз.");
    });
    recorder.addEventListener("stop", () => {
      stopTracks();
      releaseRecorder();
      updateVoiceRecordingUi();
      if (discarded) return;
      if (tooLarge) {
        showToast("Голосовое больше 20 МБ. Запиши его короче.");
        return;
      }

      const blob = new Blob(chunks, {
        type: recorder.mimeType || "audio/webm",
      });
      if (!blob.size) {
        showToast("Не удалось записать голосовое. Попробуй ещё раз.");
        return;
      }

      const fileType = (blob.type || "audio/webm").split(";")[0].toLowerCase();
      const extension = {
        "audio/mp4": "m4a",
        "audio/ogg": "ogg",
        "audio/webm": "webm",
      }[fileType] || "audio";
      try {
        state.pendingFile = new File(
          [blob],
          `voice-message.${extension}`,
          { type: fileType },
        );
      } catch (error) {
        showToast("Не удалось подготовить голосовое к отправке.");
        return;
      }
      state.pendingVoiceDuration = Math.max(
        1,
        Math.floor((Date.now() - startedAt) / 1000),
      );
      renderPendingChatAttachment();
      updateVoiceRecordingUi();
      showToast("Голосовое записано. Нажми «Отправить».");
    });

    state.voiceRecorder = recorder;
    state.voiceStartedAt = startedAt;
    state.cancelVoiceRecording = () => {
      discarded = true;
      if (recorder.state === "recording") recorder.stop();
      stopTracks();
      updateVoiceRecordingUi();
    };
    try {
      recorder.start(1000);
    } catch (error) {
      stopTracks();
      releaseRecorder();
      throw new Error("Не удалось начать запись голосового.");
    }
    state.voiceTimer = window.setInterval(updateVoiceRecordingUi, 1000);
    updateVoiceRecordingUi();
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
      state.pendingVoiceDuration = null;
      document.getElementById("chat-file").value = "";
      renderPendingChatAttachment();
      updateVoiceRecordingUi();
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
    setNativeBackAction(() => renderProfile(state.me));
    state.quizGender = "all";
    state.quiz = await api("/api/quiz");
    renderQuizDashboard();
    await loadQuizLeaderboard(state.quizGender);
  }

  function renderQuizDashboard() {
    const quiz = state.quiz;
    const hasAttempts = quiz.unlimited_attempts || quiz.attempts_remaining > 0;
    const scoreText = quiz.has_result
      ? `${quiz.best_score}/${quiz.total_questions} · ${renderPercent(quiz.percent)}`
      : "Ещё не проходил";
    main.innerHTML = `
      <button class="back-button" id="quiz-back" type="button">
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        Назад
      </button>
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
          <li><span class="title-master">Магистр ШУЕ</span><strong>${renderPercent("95–100")}</strong></li>
          <li><span class="title-mad">Безумец</span><strong>${renderPercent("80–94")}</strong></li>
          <li><span class="title-expert">Знаток</span><strong>${renderPercent("65–79")}</strong></li>
          <li><span class="title-viewer">Почетный зрил</span><strong>${renderPercent("50–64")}</strong></li>
          <li><span class="title-poser">Позер</span><strong>меньше ${renderPercent(50)}</strong></li>
        </ul>
      </section>
      <section class="quiz-leaderboard">
        <div class="quiz-leaderboard-heading">
          <div>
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
    document.getElementById("quiz-back").addEventListener(
      "click",
      () => renderProfile(state.me),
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
                <button class="quiz-ranking-profile" type="button" data-quiz-profile="${entry.id}">
                  ${displayName({
                    name: entry.name,
                    furry_badge: entry.furry_badge,
                    quiz_title: entry.title,
                    quiz_percent: entry.percent,
                    gender: entry.gender,
                  })}
                </button>
              </span>
              <small>${entry.score}/${entry.total_questions} правильных</small>
            </span>
            <strong class="quiz-ranking-score">${renderPercent(entry.percent)}</strong>
          </li>`).join("")}
      </ol>`;
    list.querySelectorAll("[data-quiz-profile]").forEach((button) => {
      button.addEventListener("click", () => {
        const profileId = Number(button.dataset.quizProfile);
        runAction(() => profileId === state.me.id
          ? loadTab("profile")
          : openPublicProfile(profileId, () => runAction(loadQuiz)));
      });
    });
  }

  async function startQuiz() {
    const result = await api("/api/quiz/start", { method: "POST" });
    state.quizSession = result;
    renderQuizQuestions(result);
  }

  function renderQuizQuestions(session) {
    setNativeBackAction(() => runAction(loadQuiz));
    main.innerHTML = `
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
        <h1>${renderPercent(result.percent)}</h1>
        <p>${result.score} из ${result.total_questions} правильных ответов</p>
        <h2>${escapeHtml(result.title)}</h2>
        <p>Лучший результат: ${result.best_score}/${result.total_questions} · ${renderPercent(result.best_percent)} — ${escapeHtml(result.best_title)}</p>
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
        ${renderProfileTags(profile.profile_tags)}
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
              <span class="profile-stat-value">${renderPercent(profile.quiz_percent)}</span>
              <span class="profile-stat-label">Тест</span>
            </div>`
          : ""}
      </section>`);
    main.insertAdjacentHTML("beforeend", `
      <section class="profile-settings-card profile-entry-list quiz-profile-link-card">
        <button class="profile-setting-row profile-card-action" id="open-profile-quiz" type="button">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-quiz"></use></svg></span>
          <span class="setting-copy">
            <strong>Тест и таблица лидеров</strong>
            <small>${profile.quiz_percent !== null && profile.quiz_percent !== undefined
              ? `Твой лучший результат: ${renderPercent(profile.quiz_percent)}`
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
      <section class="profile-settings-card profile-entry-list" aria-label="Настройки профиля">
        <button class="profile-setting-row profile-card-action" data-profile-setting="settings">
          <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-settings"></use></svg></span>
          <span class="setting-copy">
            <strong>Настройки</strong>
            <small>Темы, уведомления и другие параметры</small>
          </span>
          <span class="setting-chevron">›</span>
        </button>
      </section>
      ${profile.is_admin ? `
        <section class="profile-settings-card profile-entry-list" aria-label="Администрирование">
          <button class="profile-setting-row profile-card-action" data-profile-setting="admin">
            <span class="setting-icon"><svg viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-shield"></use></svg></span>
            <span class="setting-copy">
              <strong>Администрирование</strong>
              <small>Жалобы, обращения и блокировки пользователей</small>
            </span>
            <span class="setting-chevron">›</span>
          </button>
        </section>` : ""}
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
        if (action === "settings") openProfileSettings("menu");
        else if (action === "admin") openAdminDashboard();
        else if (action === "pause") runAction(toggleProfileStatus);
        else if (action === "home-screen") runAction(addHomeScreenShortcut);
        else if (action === "delete") runAction(deleteProfile);
      });
    });
  }

  function openProfileSettings(section) {
    const layer = document.getElementById("profile-settings-layer");
    const title = document.getElementById("profile-settings-title");
    const content = document.getElementById("profile-settings-content");
    layer.classList.remove("hidden");
    if (section === "menu") {
      title.textContent = "Настройки";
      const options = [
        ["themes", "Оформление", "Темы и светлый/тёмный режим"],
        ["notifications", "Уведомления", "Лайки, мэтчи и сообщения"],
        ["banned-words", "Бан-слова", "Фильтр нежелательных сообщений"],
        ...(typeof telegram?.addToHomeScreen === "function"
          ? [["home-screen", "Добавить на экран телефона", "Быстрый доступ к приложению"]]
          : []),
        ["pause", state.me.is_active ? "Приостановить анкету" : "Возобновить анкету",
          state.me.is_active ? "Временно скрыть из поиска" : "Снова показывать в поиске"],
        ["legal", "Правила и конфиденциальность", "Условия использования приложения"],
        ["delete", "Удалить анкету", "Удалить профиль и переписки"],
      ];
      content.innerHTML = `
        <div class="settings-menu">
          ${options.map(([action, label, description]) => `
            <button class="profile-setting-row ${action === "delete" ? "destructive-setting" : ""}"
              type="button" data-settings-action="${action}">
              <span class="setting-copy"><strong>${escapeHtml(label)}</strong>
                <small>${escapeHtml(description)}</small>
              </span>
              <span class="setting-chevron" aria-hidden="true">›</span>
            </button>`).join("")}
        </div>`;
      content.querySelectorAll("[data-settings-action]").forEach((button) => {
        button.addEventListener("click", () => {
          const action = button.dataset.settingsAction;
          if (["themes", "notifications", "banned-words"].includes(action)) {
            openProfileSettings(action);
          } else if (action === "home-screen") {
            layer.classList.add("hidden");
            runAction(addHomeScreenShortcut);
          } else if (action === "pause") {
            layer.classList.add("hidden");
            runAction(toggleProfileStatus);
          } else if (action === "delete") {
            layer.classList.add("hidden");
            runAction(deleteProfile);
          } else if (action === "legal" && telegram?.openLink) {
            telegram.openLink(new URL("/legal", window.location.href).href);
          }
        });
      });
      return;
    }

    content.innerHTML = `
      <button class="settings-subsection-back" type="button" data-settings-back>
        <svg class="ui-icon" viewBox="0 0 32 32" aria-hidden="true"><use href="#aero-back"></use></svg>
        <span>Настройки</span>
      </button>`;
    content.querySelector("[data-settings-back]").addEventListener(
      "click",
      () => openProfileSettings("menu"),
    );

    if (section === "themes") {
      title.textContent = "Оформление";
      const activeStyle = document.documentElement.dataset.style;
      const styles = [
        ["aero", "Frutiger Aero de ШУЕ"],
        ["neon", "Здравый неон"],
        ["classic", "Винтаж 357"],
        ["newyear", "С новым гадом!"],
      ];
      content.insertAdjacentHTML("beforeend", `
        <section class="theme-picker" aria-label="Выбор темы">
          ${styles.map(([style, label]) => `
            <button class="theme-tile theme-tile-${style} ${activeStyle === style ? "selected" : ""}"
              type="button" data-visual-style="${style}" aria-pressed="${activeStyle === style}">
              <span class="theme-tile-preview" aria-hidden="true">
                <span class="theme-preview-orb"></span><span class="theme-preview-card"></span>
              </span>
              <span class="theme-tile-copy"><strong>${label}</strong></span>
              <span class="theme-tile-check" aria-hidden="true">✓</span>
            </button>`).join("")}
        </section>`);
      content.querySelectorAll("[data-visual-style]").forEach((button) => {
        button.addEventListener("click", () => {
          selectStyle(button.dataset.visualStyle);
          showToast(`Включена тема ${button.querySelector("strong").textContent}`);
        });
      });
      return;
    }

    if (section === "notifications") {
      title.textContent = "Уведомления";
      content.insertAdjacentHTML("beforeend", `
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
        </form>`);
      content.querySelector("#notifications-form").addEventListener(
        "submit",
        saveProfilePreferences,
      );
      return;
    }
    title.textContent = "Бан-слова";
    content.insertAdjacentHTML("beforeend", `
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
      </form>`);
    content.querySelector("#banned-words-form").addEventListener(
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

  function renderProfileEditor() {
    const profile = state.me;
    state.profileTagsSelection = (profile.profile_tags || []).map((tag) => tag.id);
    setNativeBackAction(() => renderProfile(state.me));
    main.innerHTML = `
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
        ${renderProfileTagField(profile.profile_tags)}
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
    bindProfileTagField();
    document.getElementById("detect-profile-city").addEventListener(
      "click",
      () => runAction(suggestProfileCity),
    );
  }

  function renderProfileTagField(tags = []) {
    return `<section class="profile-tag-field" aria-labelledby="profile-tags-label">
      <label class="field-label" id="profile-tags-label">Интересы · до 7</label>
      <div class="profile-tag-selection" id="profile-tag-selection">
        ${tags.map((tag) => `
          <button class="profile-tag-chip profile-tag-remove" type="button"
            data-profile-tag-category="${escapeHtml(tag.category_id)}"
            data-remove-profile-tag="${escapeHtml(tag.id)}"
            aria-label="Убрать тег ${escapeHtml(tag.label)}">${escapeHtml(tag.label)} <span aria-hidden="true">×</span>
          </button>`).join("")}
        ${tags.length ? "" : '<span class="profile-tag-empty">Пока ничего не выбрано</span>'}
      </div>
      <button class="secondary-button profile-tag-open" type="button" id="open-profile-tags">
        Выбрать интересы (${tags.length}/7)
      </button>
    </section>`;
  }

  function renderProfileTagFieldFromSelection() {
    const tags = state.profileTagsSelection
      .map(profileTagInfo)
      .filter(Boolean);
    document.getElementById("profile-tag-selection").innerHTML = `
      ${tags.map((tag) => `
        <button class="profile-tag-chip profile-tag-remove" type="button"
          data-profile-tag-category="${escapeHtml(tag.category_id)}"
          data-remove-profile-tag="${escapeHtml(tag.id)}"
          aria-label="Убрать тег ${escapeHtml(tag.label)}">${escapeHtml(tag.label)} <span aria-hidden="true">×</span>
        </button>`).join("")}
      ${tags.length ? "" : '<span class="profile-tag-empty">Пока ничего не выбрано</span>'}`;
    document.getElementById("open-profile-tags").textContent =
      `Выбрать интересы (${tags.length}/7)`;
  }

  function bindProfileTagField() {
    document.getElementById("open-profile-tags").addEventListener(
      "click",
      () => runAction(openProfileTagPicker),
    );
    document.getElementById("profile-tag-selection").addEventListener(
      "click",
      (event) => {
        const button = event.target.closest("[data-remove-profile-tag]");
        if (!button) return;
        state.profileTagsSelection = state.profileTagsSelection.filter(
          (id) => id !== button.dataset.removeProfileTag,
        );
        renderProfileTagFieldFromSelection();
      },
    );
  }

  async function openProfileTagPicker() {
    const categories = await loadProfileTagCategories();
    let activeCategoryId = categories[0]?.id;
    const previousBackAction = state.nativeBackAction;
    const backdrop = document.createElement("div");
    backdrop.className = "settings-backdrop profile-tags-backdrop";
    backdrop.innerHTML = `
      <section class="search-settings-sheet profile-tags-sheet" role="dialog"
        aria-modal="true" aria-labelledby="profile-tags-title">
        <div class="sheet-handle" aria-hidden="true"></div>
        <div class="sheet-heading">
          <h2 id="profile-tags-title">Твои интересы</h2>
          <button class="icon-button close-settings" type="button"
            aria-label="Закрыть выбор интересов">×</button>
        </div>
        <p class="profile-tags-count">${state.profileTagsSelection.length}/7 выбрано</p>
        <nav class="profile-tag-categories" aria-label="Категории интересов">
          ${categories.map((category) => `
            <button class="profile-tag-category ${category.id === activeCategoryId ? "active" : ""}"
              type="button" data-profile-tag-category="${category.id}">
              ${escapeHtml(category.name)}
            </button>`).join("")}
        </nav>
        <label class="sr-only" for="profile-tags-search">Поиск интересов</label>
        <input class="chat-input profile-tags-search" id="profile-tags-search"
          type="search" placeholder="Поиск по интересам">
        <div class="profile-tags-options" id="profile-tags-options"></div>
        <p class="profile-tags-limit">Можно выбрать не больше 7 интересов.</p>
        <button class="primary-button profile-tags-done" type="button">Готово</button>
      </section>`;
    document.body.append(backdrop);

    const categoryNav = backdrop.querySelector(".profile-tag-categories");
    const searchInput = backdrop.querySelector("#profile-tags-search");
    const options = backdrop.querySelector("#profile-tags-options");
    let query = "";

    const renderOptions = () => {
      const normalizedQuery = query.trim().toLocaleLowerCase("ru");
      const matchingCategories = normalizedQuery
        ? categories.map((category) => ({
            ...category,
            tags: category.tags.filter((tag) =>
              tag.label.toLocaleLowerCase("ru").includes(normalizedQuery)),
          })).filter((category) => category.tags.length)
        : categories.filter((category) => category.id === activeCategoryId);
      options.innerHTML = matchingCategories.length
        ? matchingCategories.map((category) => `
            ${normalizedQuery ? `<h3 class="profile-tag-search-category" data-profile-tag-category="${escapeHtml(category.id)}">${escapeHtml(category.name)}</h3>` : ""}
            <div class="profile-tag-options-group">
              ${category.tags.map((tag) => {
                const selected = state.profileTagsSelection.includes(tag.id);
                const latinFurryTag = category.id === "furry"
                  && /[A-Za-z]/u.test(tag.label);
                return `<button class="profile-tag-option ${selected ? "selected" : ""}"
                  type="button" data-profile-tag="${escapeHtml(tag.id)}"
                  data-profile-tag-category="${escapeHtml(category.id)}"
                  aria-pressed="${selected}">
                  <span class="${latinFurryTag ? "profile-tag-label--latin" : ""}">${escapeHtml(tag.label)}</span><span class="profile-tag-check" aria-hidden="true">${selected ? "✓" : "+"}</span>
                </button>`;
              }).join("")}
            </div>`).join("")
        : '<p class="profile-tag-no-results">Ничего не найдено.</p>';
      backdrop.querySelector(".profile-tags-count").textContent =
        `${state.profileTagsSelection.length}/7 выбрано`;
    };

    const close = () => {
      backdrop.remove();
      setNativeBackAction(previousBackAction);
    };

    categoryNav.addEventListener("click", (event) => {
      const button = event.target.closest("[data-profile-tag-category]");
      if (!button) return;
      activeCategoryId = button.dataset.profileTagCategory;
      categoryNav.querySelectorAll(".profile-tag-category").forEach((item) => {
        item.classList.toggle("active", item === button);
      });
      renderOptions();
    });
    searchInput.addEventListener("input", () => {
      query = searchInput.value;
      renderOptions();
    });
    options.addEventListener("click", (event) => {
      const button = event.target.closest("[data-profile-tag]");
      if (!button) return;
      const tagId = button.dataset.profileTag;
      if (state.profileTagsSelection.includes(tagId)) {
        state.profileTagsSelection = state.profileTagsSelection.filter(
          (id) => id !== tagId,
        );
      } else if (state.profileTagsSelection.length >= 7) {
        showToast("Можно выбрать не больше 7 интересов.");
        return;
      } else {
        state.profileTagsSelection.push(tagId);
      }
      renderProfileTagFieldFromSelection();
      renderOptions();
    });
    backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop
        || event.target.closest(".close-settings, .profile-tags-done")) {
        close();
      }
    });
    renderOptions();
    setNativeBackAction(close);
  }

  function renderProfileCreator() {
    setNativeBackAction(null);
    state.profileTagsSelection = [];
    main.innerHTML = `
      <h1 class="page-heading">Создание анкеты</h1>
      <form class="profile-panel profile-form" id="profile-create-form">
        <label class="field-label" for="create-profile-name">Имя</label>
        <input class="chat-input profile-field" id="create-profile-name" name="name"
          minlength="2" maxlength="100" required autocomplete="name">
        <label class="field-label" for="create-profile-age">Возраст</label>
        <input class="chat-input profile-field" id="create-profile-age" name="age"
          type="number" min="18" max="100" required>
        <label class="field-label" for="create-profile-gender">Пол</label>
        <select class="chat-input profile-field" id="create-profile-gender" name="gender" required>
          <option value="">Выбери</option>
          <option value="male">Парень</option>
          <option value="female">Девушка</option>
        </select>
        <label class="field-label" for="create-profile-city">Город</label>
        <input class="chat-input profile-field" id="create-profile-city" name="city"
          minlength="2" maxlength="100" required autocomplete="address-level2">
        <label class="field-label" for="create-search-gender">Кого ищешь</label>
        <select class="chat-input profile-field" id="create-search-gender" name="search_gender" required>
          <option value="all">Всех</option>
          <option value="male">Парней</option>
          <option value="female">Девушек</option>
        </select>
        <div class="profile-age-range">
          <label class="profile-age-field">
            <span class="field-label">Возраст от</span>
            <input class="chat-input profile-field" name="search_age_min"
              type="number" min="18" max="100" value="18" required>
          </label>
          <label class="profile-age-field">
            <span class="field-label">Возраст до</span>
            <input class="chat-input profile-field" name="search_age_max"
              type="number" min="18" max="100" value="100" required>
          </label>
        </div>
        <label class="field-label" for="create-profile-description">О себе</label>
        <textarea class="chat-input profile-field profile-description-input"
          id="create-profile-description" name="description" maxlength="1000"></textarea>
        ${renderProfileTagField()}
        <p class="profile-hint">Фото можно добавить после создания анкеты в чате с ботом.</p>
        <div class="profile-form-actions">
          <button class="primary-button" type="submit">Создать анкету</button>
        </div>
      </form>`;
    bindProfileTagField();
    document.getElementById("profile-create-form").addEventListener(
      "submit",
      createProfile,
    );
  }

  async function createProfile(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitButton = form.querySelector('button[type="submit"]');
    const values = Object.fromEntries(new FormData(form));
    const payload = {
      ...values,
      age: Number(values.age),
      search_age_min: Number(values.search_age_min),
      search_age_max: Number(values.search_age_max),
      profile_tags: [...state.profileTagsSelection],
    };
    if (
      !Number.isInteger(payload.age)
      || !Number.isInteger(payload.search_age_min)
      || !Number.isInteger(payload.search_age_max)
      || payload.search_age_max < payload.search_age_min
    ) {
      showToast("Проверь возраст и диапазон поиска.");
      return;
    }
    submitButton.disabled = true;
    try {
      await api("/api/me", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.me = await api("/api/me");
      renderProfile(state.me);
      showToast("Анкета создана ❤️");
    } catch (error) {
      submitButton.disabled = false;
      showToast(error.message);
    }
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
    const payload = {
      ...Object.fromEntries(new FormData(form)),
      profile_tags: [...state.profileTagsSelection],
    };
    submitButton.disabled = true;
    try {
      await api("/api/me", {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      state.me = await api("/api/me");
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

  function totalUnreadChats(result) {
    return (result.system_chat?.unread_count || 0)
      + result.chats.reduce((total, chat) => total + chat.unread_count, 0)
      + (result.anonymous_unread_count || 0)
      + (result.support_unread_count || 0);
  }

  async function loadTab(tab) {
    cancelActiveVoiceRecording();
    try {
      if (!state.me) {
        state.me = await api("/api/me");
        applyStyle(localStorage.getItem(styleStorageKey) || "aero");
      }
      if (!state.badgesLoaded) {
        const [likes, chats] = await Promise.all([api("/api/likes"), api("/api/chats")]);
        updateBadges(
          likes.profiles.length,
          totalUnreadChats(chats),
        );
        state.badgesLoaded = true;
      }
      if (tab === "feed") await loadFeed();
      else if (tab === "discover") await discover();
      else if (tab === "connections") {
        if (state.connectionsView === "matches") await loadMatches();
        else await loadLikes();
      }
      else if (tab === "chats") await loadChats();
      else await loadProfile();
    } catch (error) {
      if (error.status === 404 && !state.me) {
        applyStyle(localStorage.getItem(styleStorageKey) || "aero");
        setActiveTab("profile");
        renderProfileCreator();
        return;
      }
      showError(error);
    }
  }

  document.querySelectorAll(".nav-item").forEach((item) => {
    item.addEventListener("click", () => loadTab(item.dataset.tab));
  });
  document.getElementById("theme-toggle").addEventListener("click", toggleTheme);
  document.getElementById("header-action").addEventListener("click", () => loadTab(state.tab));
  loadTab("feed");
})();
