/* ============================================================
   ВАЙБ/КОД — логика сайта
   Без библиотек: меню, активный пункт, выбор услуги, формы.
   ============================================================ */

(function () {
  "use strict";

  var config = window.SITE_CONFIG || {};
  var formConfig = config.form || {};
  var endpoint = config.endpoint || "/api/lead";

  /* ---------- Мелочи: год в подвале и тень шапки ---------- */

  document.querySelectorAll("[data-year]").forEach(function (node) {
    node.textContent = String(new Date().getFullYear());
  });

  var header = document.querySelector(".site-header");

  function updateHeader() {
    if (!header) return;
    header.classList.toggle("is-scrolled", window.scrollY > 8);
  }

  updateHeader();
  window.addEventListener("scroll", updateHeader, { passive: true });

  /* ---------- Мобильное меню ---------- */

  var menuToggle = document.querySelector(".menu-toggle");
  var mainNav = document.getElementById("main-nav");

  function closeMenu() {
    if (!mainNav || !menuToggle) return;
    mainNav.classList.remove("is-open");
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "Открыть меню");
    document.body.classList.remove("menu-open");
  }

  function openMenu() {
    if (!mainNav || !menuToggle) return;
    mainNav.classList.add("is-open");
    menuToggle.setAttribute("aria-expanded", "true");
    menuToggle.setAttribute("aria-label", "Закрыть меню");
    document.body.classList.add("menu-open");
  }

  if (menuToggle && mainNav) {
    menuToggle.addEventListener("click", function () {
      if (mainNav.classList.contains("is-open")) closeMenu();
      else openMenu();
    });

    mainNav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", closeMenu);
    });

    document.addEventListener("click", function (event) {
      if (!mainNav.classList.contains("is-open")) return;
      if (mainNav.contains(event.target) || menuToggle.contains(event.target)) return;
      closeMenu();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeMenu();
    });

    window.addEventListener("resize", function () {
      if (window.innerWidth > 960) closeMenu();
    });
  }

  /* ---------- Активный пункт меню ---------- */

  var navLinks = Array.prototype.slice.call(document.querySelectorAll(".main-nav a"));
  var sections = Array.prototype.slice.call(document.querySelectorAll("main section[id]"));

  function updateActiveLink() {
    if (!sections.length || !navLinks.length) return;

    var current = sections[0].id;

    sections.forEach(function (section) {
      if (window.scrollY + 150 >= section.offsetTop) current = section.id;
    });

    // Секция «Обо мне» в середине страницы — отдельный пункт меню.
    if (current === "about") current = "top";

    navLinks.forEach(function (link) {
      var isActive = link.getAttribute("href") === "#" + current;
      link.classList.toggle("is-active", isActive);
      if (isActive) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
  }

  updateActiveLink();
  window.addEventListener("scroll", updateActiveLink, { passive: true });
  window.addEventListener("resize", updateActiveLink);

  /* ---------- Выбор услуги из карточек ---------- */

  var serviceInputs = Array.prototype.slice.call(document.querySelectorAll('input[name="service"]'));
  var mainForm = document.querySelector("#contact .lead-form");

  function showServiceNote(form, service) {
    if (!form) return;

    var fields = form.querySelector(".form-fields");
    var grid = form.querySelector(".form-grid");
    if (!fields || !grid) return;

    var note = fields.querySelector(".selected-service");

    if (!service) {
      if (note) note.remove();
      return;
    }

    if (!note) {
      note = document.createElement("p");
      note.className = "selected-service";

      var label = document.createElement("span");
      label.textContent = "Выбрана услуга: ";

      var value = document.createElement("b");
      value.setAttribute("data-service-value", "");

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "selected-service-remove";
      remove.setAttribute("aria-label", "Убрать выбранную услугу");
      remove.textContent = "×";
      remove.addEventListener("click", function () {
        serviceInputs.forEach(function (input) { input.value = ""; });
        note.remove();
      });

      note.appendChild(label);
      note.appendChild(value);
      note.appendChild(remove);
      fields.insertBefore(note, grid);
    }

    var valueNode = note.querySelector("[data-service-value]");
    if (valueNode) valueNode.textContent = service;
  }

  function selectService(service) {
    if (!service) return;
    serviceInputs.forEach(function (input) { input.value = service; });
    showServiceNote(mainForm, service);
  }

  document.querySelectorAll("[data-service]").forEach(function (link) {
    link.addEventListener("click", function () {
      selectService(link.getAttribute("data-service"));
    });
  });

  // Если пришли по ссылке вида /?service=Лендинг — подставим услугу.
  try {
    var presetService = new URLSearchParams(window.location.search).get("service");
    if (presetService) selectService(presetService.slice(0, 80));
  } catch (error) {
    /* старые браузеры — просто пропускаем */
  }

  /* ---------- Формы заявок ---------- */

  var forms = Array.prototype.slice.call(document.querySelectorAll("[data-lead-form]"));

  function getFieldContainer(input) {
    return input.closest(".field");
  }

  function setError(input, message) {
    var field = getFieldContainer(input);
    if (!field) return;
    field.classList.add("has-error");
    var errorNode = field.querySelector('[data-error-for="' + input.name + '"]');
    if (errorNode) errorNode.textContent = message;
    input.setAttribute("aria-invalid", "true");
  }

  function clearError(input) {
    var field = getFieldContainer(input);
    if (!field) return;
    field.classList.remove("has-error");
    var errorNode = field.querySelector('[data-error-for="' + input.name + '"]');
    if (errorNode) errorNode.textContent = "";
    input.removeAttribute("aria-invalid");
  }

  function clearErrors(form) {
    form.querySelectorAll(".field.has-error").forEach(function (field) {
      field.classList.remove("has-error");
    });
    form.querySelectorAll(".field-error").forEach(function (node) {
      node.textContent = "";
    });
    form.querySelectorAll("[aria-invalid]").forEach(function (node) {
      node.removeAttribute("aria-invalid");
    });
  }

  function validateForm(form) {
    var data = new FormData(form);
    var name = String(data.get("name") || "").trim();
    var contact = String(data.get("contact") || "").trim();
    var task = String(data.get("task") || "").trim();
    var deadline = String(data.get("deadline") || "").trim();
    var consent = form.querySelector('input[name="consent"]');
    var errors = [];

    clearErrors(form);

    if (name.length < 2) {
      setError(form.elements.name, "Напишите, как к вам обращаться");
      errors.push(form.elements.name);
    }

    if (contact.length < 3) {
      setError(form.elements.contact, "Оставьте Telegram, телефон или e-mail");
      errors.push(form.elements.contact);
    }

    if (task.length < 10) {
      setError(form.elements.task, "Добавьте пару слов о задаче — минимум 10 символов");
      errors.push(form.elements.task);
    }

    if (!deadline) {
      setError(form.elements.deadline, "Выберите желаемый срок");
      errors.push(form.elements.deadline);
    }

    if (!consent || !consent.checked) {
      if (consent) setError(consent, "Без согласия я не могу принять заявку");
      errors.push(consent);
    }

    if (errors.length) {
      var first = errors[0];
      if (first) {
        first.focus({ preventScroll: true });
        var field = getFieldContainer(first);
        if (field) field.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return false;
    }

    return true;
  }

  function setSending(form, isSending) {
    form.classList.toggle("is-sending", isSending);
    var button = form.querySelector('button[type="submit"]');
    if (!button) return;
    if (isSending) {
      button.dataset.originalLabel = button.textContent.trim();
      button.setAttribute("aria-busy", "true");
    } else {
      button.removeAttribute("aria-busy");
    }
  }

  function getTelegramLink() {
    if (!formConfig.telegramUrl) return null;
    var link = document.createElement("a");
    link.href = formConfig.telegramUrl;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = formConfig.telegramLabel || "Написать в Telegram";
    return link;
  }

  function showError(form, message) {
    var alertNode = form.querySelector(".form-alert");
    if (!alertNode) return;
    alertNode.hidden = false;
    alertNode.replaceChildren();

    var text = document.createElement("span");
    text.textContent = message;
    alertNode.appendChild(text);

    var telegram = getTelegramLink();
    if (telegram) {
      alertNode.appendChild(document.createTextNode(" "));
      alertNode.appendChild(telegram);
    }
  }

  function hideError(form) {
    var alertNode = form.querySelector(".form-alert");
    if (!alertNode) return;
    alertNode.hidden = true;
    alertNode.replaceChildren();
  }

  function showSuccess(form, mode) {
    var fields = form.querySelector(".form-fields");
    var success = form.querySelector(".form-success");
    if (!fields || !success) return;

    var isFallback = mode === "fallback";
    var title = isFallback
      ? (formConfig.fallbackTitle || formConfig.successTitle || "Заявку сохранили.")
      : (formConfig.successTitle || "Получили, вернёмся в течение часа.");
    var text = isFallback
      ? (formConfig.fallbackText || formConfig.successText || "")
      : (formConfig.successText || "");

    var titleNode = success.querySelector("[data-success-title]");
    var textNode = success.querySelector("[data-success-text]");
    if (titleNode) titleNode.textContent = title;
    if (textNode) textNode.textContent = text;

    // Ссылка на Telegram в резервном сценарии.
    var oldTelegram = success.querySelector(".form-success-telegram");
    if (oldTelegram) oldTelegram.remove();

    if (isFallback) {
      var telegram = getTelegramLink();
      if (telegram) {
        telegram.className = "form-success-telegram";
        var reset = success.querySelector("[data-form-reset]");
        success.insertBefore(telegram, reset || null);
      }
    }

    fields.hidden = true;
    success.hidden = false;
    success.setAttribute("tabindex", "-1");
    success.focus({ preventScroll: true });
    success.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function resetForm(form) {
    var fields = form.querySelector(".form-fields");
    var success = form.querySelector(".form-success");
    if (!fields || !success) return;

    form.reset();
    form.dataset.startedAt = String(Date.now());
    clearErrors(form);
    hideError(form);

    var telegram = success.querySelector(".form-success-telegram");
    if (telegram) telegram.remove();

    success.hidden = true;
    fields.hidden = false;

    var serviceNote = form.querySelector(".selected-service");
    if (serviceNote) serviceNote.remove();
    serviceInputs.forEach(function (input) { input.value = ""; });

    document.querySelectorAll(".selected-service").forEach(function (note) {
      note.remove();
    });

    var nameInput = form.querySelector('input[name="name"]');
    if (nameInput) nameInput.focus({ preventScroll: true });
  }

  function handleSubmit(event) {
    event.preventDefault();

    var form = event.currentTarget;
    if (form.classList.contains("is-sending")) return;

    hideError(form);

    var data = new FormData(form);

    // Ловушка для ботов: поле скрыто от людей.
    if (String(data.get("company") || "").trim()) {
      showSuccess(form, "success");
      return;
    }

    if (!validateForm(form)) return;

    var startedAt = Number(form.dataset.startedAt || Date.now());
    var payload = {
      name: String(data.get("name") || "").trim(),
      contact: String(data.get("contact") || "").trim(),
      task: String(data.get("task") || "").trim(),
      deadline: String(data.get("deadline") || "").trim(),
      consent: true,
      service: String(data.get("service") || "").trim(),
      source: form.getAttribute("data-source") || "Сайт",
      page: window.location.href,
      elapsedMs: Date.now() - startedAt
    };

    setSending(form, true);

    var controller = new AbortController();
    var timeout = window.setTimeout(function () { controller.abort(); }, 15000);

    fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json"
      },
      body: JSON.stringify(payload),
      signal: controller.signal
    })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (result) {
          if (!response.ok) {
            var message = result && result.message
              ? result.message
              : "Сервис заявок ответил ошибкой. Попробуйте ещё раз или напишите в Telegram.";
            throw new Error(message);
          }
          return result;
        });
      })
      .then(function (result) {
        if (!result || result.ok !== true) {
          throw new Error("Не удалось подтвердить отправку. Напишите в Telegram.");
        }

        if (result.delivered === false) {
          showSuccess(form, "fallback");
        } else {
          showSuccess(form, "success");
        }
      })
      .catch(function (error) {
        var message = error && error.name === "AbortError"
          ? "Отправка заняла слишком долго. Проверьте связь или напишите в Telegram."
          : (error && error.message) || "Не получилось отправить заявку. Напишите в Telegram.";
        showError(form, message);
      })
      .finally(function () {
        window.clearTimeout(timeout);
        setSending(form, false);
      });
  }

  forms.forEach(function (form) {
    form.dataset.startedAt = String(Date.now());
    form.addEventListener("submit", handleSubmit);

    form.addEventListener("input", function (event) {
      if (event.target && event.target.name) {
        clearError(event.target);
        hideError(form);
      }
    });

    form.addEventListener("change", function (event) {
      if (event.target && event.target.name) clearError(event.target);
    });

    var resetButton = form.querySelector("[data-form-reset]");
    if (resetButton) {
      resetButton.addEventListener("click", function () {
        resetForm(form);
      });
    }
  });
})();
