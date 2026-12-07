/* Contador "Hoy llevas X de 7" del registro de gestiones (regla 3).
   Al cambiar la fecha consulta /gestiones/cupo-diario/?fecha=… y actualiza el texto y el botón. */
(function () {
  "use strict";
  const caja = document.getElementById("sgr-cupo");
  const fecha = document.querySelector('input[name="fecha"]');
  const boton = document.getElementById("sgr-guardar-gestion");
  if (!caja || !fecha) return;
  const campo = (n) => caja.querySelector(`[data-cupo="${n}"]`);
  const formato = (iso) => iso.split("-").reverse().join("-");

  function pintar(c) {
    caja.className = `sgr-cupo sgr-cupo--${c.estado}`;
    campo("registradas").textContent = c.registradas;
    campo("maximo").textContent = c.maximo;
    const cuando = c.fecha === caja.dataset.hoy ? "Hoy llevas" : `El ${formato(c.fecha)} llevas`;
    campo("titulo").textContent = `${cuando} ${c.registradas} de ${c.maximo} gestiones`;
    campo("detalle").textContent =
      c.estado === "lleno" ? "Llegaste al máximo diario: no puedes registrar más gestiones con esta fecha (regla 3)."
      : c.estado === "casi" ? "Te queda 1 gestión para esta fecha: la siguiente será la última del día."
      : `Puedes registrar ${c.restantes} más con esta fecha. El máximo se cuenta por fecha de realización.`;
    if (boton) {
      boton.disabled = c.estado === "lleno";
      if (boton.disabled) boton.setAttribute("aria-describedby", "sgr-cupo");
      else boton.removeAttribute("aria-describedby");
    }
  }

  fecha.addEventListener("change", () => {
    if (!fecha.value) return;
    fetch(`${caja.dataset.url}?fecha=${encodeURIComponent(fecha.value)}`, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : null))
      .then((c) => { if (c) pintar(c); })
      .catch(() => {});
  });
})();
