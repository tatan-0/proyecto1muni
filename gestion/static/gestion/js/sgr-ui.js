/* SGR La Serena · interacciones y animaciones de la interfaz.
   Sin dependencias. Si el usuario pide "reducir movimiento", solo quedan las ayudas funcionales
   (cerrar avisos, ver contraseña, menú móvil). */
(() => {
  "use strict";
  const doc = document.documentElement;
  doc.classList.add("sgr-js");
  const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* Accesibilidad (D-076): letra grande y modo oscuro (D-083), recordados en este navegador */
  document.querySelectorAll("[data-sgr-acc]").forEach((boton) => {
    const clase = boton.dataset.sgrAcc;
    const pintar = () => boton.setAttribute("aria-pressed", doc.classList.contains(clase) ? "true" : "false");
    pintar();
    boton.addEventListener("click", () => {
      const activo = doc.classList.toggle(clase);
      try { localStorage.setItem(clase, activo ? "1" : "0"); } catch (e) { /* modo privado */ }
      pintar();
    });
  });

  /* Menú del usuario (D-084): se cierra al hacer clic fuera o con Escape */
  document.querySelectorAll(".sgr-usuario-menu").forEach((menu) => {
    document.addEventListener("click", (e) => { if (menu.open && !menu.contains(e.target)) menu.open = false; });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && menu.open) { menu.open = false; menu.querySelector("summary").focus(); }
    });
  });

  /* Imprimir (D-077) */
  document.querySelectorAll("[data-sgr-imprimir]").forEach((boton) => {
    boton.addEventListener("click", () => window.print());
  });

  /* Barra de carga al navegar */
  const loader = document.createElement("div");
  loader.className = "sgr-loader";
  loader.setAttribute("aria-hidden", "true");
  document.body.appendChild(loader);
  const encenderLoader = () => { if (!quieto) requestAnimationFrame(() => loader.classList.add("is-on")); };
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || a.target === "_blank" || a.hasAttribute("download")) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname.startsWith("/exportar/") || (url.pathname === location.pathname && url.hash)) return;
    encenderLoader();
  });
  document.addEventListener("submit", (e) => {
    const accion = (e.target.getAttribute("action") || "");
    if (!accion.includes("/exportar/")) encenderLoader();
  });
  window.addEventListener("pageshow", () => loader.classList.remove("is-on"));

  /* Avisos tipo toast: se cierran solos (salvo errores) y con botón */
  document.querySelectorAll(".sgr-toasts .alert").forEach((aviso, i) => {
    aviso.style.animationDelay = `${i * 90}ms`;
    const cerrar = document.createElement("button");
    cerrar.type = "button";
    cerrar.className = "sgr-cerrar-toast";
    cerrar.setAttribute("aria-label", "Cerrar aviso");
    cerrar.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>';
    aviso.appendChild(cerrar);
    const quitar = () => {
      aviso.classList.add("is-saliendo");
      setTimeout(() => aviso.remove(), quieto ? 0 : 400);
    };
    cerrar.addEventListener("click", quitar);
    if (!aviso.classList.contains("alert-error")) setTimeout(quitar, 7000 + i * 90);
    else aviso.style.setProperty("--sin-tiempo", "1");
  });
  document.querySelectorAll(".sgr-toasts .alert-error").forEach((a) => a.classList.add("sgr-fijo"));

  /* Menú lateral plegable en móvil */
  const botonMenu = document.querySelector(".sgr-menu-btn");
  if (botonMenu) {
    botonMenu.addEventListener("click", () => {
      const abierto = document.body.classList.toggle("sgr-menu-abierto");
      botonMenu.setAttribute("aria-expanded", String(abierto));
    });
  }

  /* Mostrar u ocultar contraseña */
  document.querySelectorAll('input[type="password"]').forEach((input) => {
    if (input.closest(".sgr-clave")) return;
    const envoltura = document.createElement("div");
    envoltura.className = "sgr-clave";
    input.parentNode.insertBefore(envoltura, input);
    envoltura.appendChild(input);
    const boton = document.createElement("button");
    boton.type = "button";
    boton.className = "sgr-ver-clave";
    boton.setAttribute("aria-label", "Mostrar contraseña");
    boton.setAttribute("aria-pressed", "false");
    const ojo = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
    const ojoTachado = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 3l18 18M10.6 5.1A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6C3.8 8.4 2 12 2 12s3.6 7 10 7a10 10 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';
    boton.innerHTML = ojo;
    boton.addEventListener("click", () => {
      const ver = input.type === "password";
      input.type = ver ? "text" : "password";
      boton.innerHTML = ver ? ojoTachado : ojo;
      boton.setAttribute("aria-pressed", String(ver));
      boton.setAttribute("aria-label", ver ? "Ocultar contraseña" : "Mostrar contraseña");
      input.focus();
    });
    envoltura.appendChild(boton);
  });

  if (quieto) return;

  /* Entrada escalonada del contenido */
  const contenido = document.querySelector(".municipal-main > section, .municipal-main > div:not(.sgr-toasts)");
  if (contenido) contenido.classList.add("sgr-entra");

  /* Efecto "onda" al pulsar botones */
  document.addEventListener("pointerdown", (e) => {
    const btn = e.target.closest(".btn");
    if (!btn || btn.disabled) return;
    const r = btn.getBoundingClientRect();
    const d = Math.max(r.width, r.height);
    const onda = document.createElement("span");
    onda.className = "sgr-onda";
    onda.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
    btn.appendChild(onda);
    setTimeout(() => onda.remove(), 650);
  });

  /* Contadores animados en los indicadores */
  const contar = (el) => {
    const texto = el.textContent.trim();
    const m = texto.match(/^(-?\d+(?:[.,]\d+)?)(.*)$/);
    if (!m) return;
    const decimales = (m[1].split(/[.,]/)[1] || "").length;
    const sep = m[1].includes(",") ? "," : ".";
    const destino = parseFloat(m[1].replace(",", "."));
    if (!isFinite(destino) || destino === 0) return;
    const inicio = performance.now();
    const dur = Math.min(1400, 500 + Math.abs(destino) * 12);
    const paso = (t) => {
      const p = Math.min(1, (t - inicio) / dur);
      const e = 1 - Math.pow(1 - p, 3);
      el.textContent = (destino * e).toFixed(decimales).replace(".", sep) + m[2];
      if (p < 1) requestAnimationFrame(paso);
      else el.textContent = texto;
    };
    requestAnimationFrame(paso);
  };

  /* Revelado al hacer scroll + contadores + barras de progreso */
  const objetivos = document.querySelectorAll(
    ".municipal-main .ls-panel, .municipal-main .ls-stat, .municipal-main .municipal-panel, .municipal-main .ls-task"
  );
  const barras = document.querySelectorAll(".ls-barra, .ls-progreso");
  barras.forEach((b) => b.classList.add("is-pendiente"));
  const alturaVentana = window.innerHeight;
  objetivos.forEach((el, i) => {
    if (el.getBoundingClientRect().top > alturaVentana * 0.92) {
      el.classList.add("sgr-revela");
      el.style.transitionDelay = `${(i % 4) * 60}ms`;
    }
  });
  const yaContado = new WeakSet();
  const observador = new IntersectionObserver((entradas) => {
    entradas.forEach((en) => {
      if (!en.isIntersecting) return;
      const el = en.target;
      el.classList.add("is-visible");
      el.classList.remove("is-pendiente");
      el.querySelectorAll?.(".ls-stat dd, .sgr-contar").forEach((n) => { if (!yaContado.has(n)) { yaContado.add(n); contar(n); } });
      if (el.matches(".ls-stat")) el.querySelectorAll("dd").forEach((n) => { if (!yaContado.has(n)) { yaContado.add(n); contar(n); } });
      el.querySelectorAll?.(".ls-barra.is-pendiente, .ls-progreso.is-pendiente").forEach((b) => b.classList.remove("is-pendiente"));
      observador.unobserve(el);
    });
  }, { threshold: 0.12, rootMargin: "0px 0px -4% 0px" });
  objetivos.forEach((el) => observador.observe(el));
  barras.forEach((b) => observador.observe(b));

  /* Brillo que sigue al cursor en los indicadores */
  document.querySelectorAll(".ls-stat").forEach((kpi) => {
    kpi.addEventListener("pointermove", (e) => {
      const r = kpi.getBoundingClientRect();
      kpi.style.backgroundImage = `radial-gradient(240px circle at ${e.clientX - r.left}px ${e.clientY - r.top}px, rgba(224,168,46,.12), transparent 60%)`;
    });
    kpi.addEventListener("pointerleave", () => { kpi.style.backgroundImage = ""; });
  });
})();
