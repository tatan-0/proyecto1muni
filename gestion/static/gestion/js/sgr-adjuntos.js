/* SGR La Serena · vista previa de archivos adjuntos (D-086).
   Solo ayuda: muestra nombre, tamaño y tipo de cada archivo elegido y permite quitarlo antes de enviar.
   El servidor valida todo igual (tipo real por firma, tamaño y cantidad). Sin dependencias. */
(() => {
  "use strict";
  const MB = 1024 * 1024;
  const LIMITES = { imagen: 5 * MB, pdf: 5 * MB, texto: 1 * MB };

  const tipoDe = (archivo) => {
    const nombre = archivo.name.toLowerCase();
    if (archivo.type === "application/pdf" || nombre.endsWith(".pdf")) return "pdf";
    if (archivo.type === "text/plain" || nombre.endsWith(".txt")) return "texto";
    if (/^image\/(jpeg|png|webp)$/.test(archivo.type) || /\.(jpe?g|png|webp)$/.test(nombre)) return "imagen";
    return "otro";
  };
  const ETIQUETA = { imagen: "Imagen", pdf: "PDF", texto: "Texto", otro: "Tipo no permitido" };
  const tamano = (bytes) => (bytes >= MB ? `${(bytes / MB).toFixed(1).replace(".", ",")} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`);

  document.querySelectorAll("input[type=file][data-sgr-adjuntos]").forEach((input) => {
    const maximo = Number(input.dataset.sgrAdjuntos) || 5;
    const caja = document.createElement("div");
    caja.className = "sgr-adjuntos";
    const estado = document.createElement("p");
    estado.className = "sgr-adjuntos-estado";
    estado.setAttribute("aria-live", "polite");
    const lista = document.createElement("ul");
    lista.className = "sgr-adjuntos-lista";
    lista.setAttribute("aria-label", "Archivos elegidos");
    caja.append(estado, lista);
    input.insertAdjacentElement("afterend", caja);
    const puedeQuitar = typeof DataTransfer !== "undefined";

    const pintar = () => {
      const archivos = Array.from(input.files || []);
      lista.replaceChildren();
      if (!archivos.length) { estado.textContent = ""; caja.hidden = true; return; }
      caja.hidden = false;
      const avisos = [];
      archivos.forEach((archivo, indice) => {
        const tipo = tipoDe(archivo);
        const excede = tipo !== "otro" && archivo.size > LIMITES[tipo];
        const item = document.createElement("li");
        item.className = "sgr-adjunto" + (tipo === "otro" || excede ? " is-error" : "");
        const icono = document.createElement("span");
        icono.className = `sgr-adjunto-icono sgr-adjunto-icono--${tipo}`;
        icono.setAttribute("aria-hidden", "true");
        icono.textContent = tipo === "imagen" ? "IMG" : tipo === "pdf" ? "PDF" : tipo === "texto" ? "TXT" : "?";
        const datos = document.createElement("span");
        datos.className = "sgr-adjunto-datos";
        const nombre = document.createElement("span");
        nombre.className = "sgr-adjunto-nombre";
        nombre.textContent = archivo.name;
        const meta = document.createElement("span");
        meta.className = "sgr-adjunto-meta";
        meta.textContent = `${ETIQUETA[tipo]} · ${tamano(archivo.size)}`
          + (excede ? ` · supera ${tipo === "texto" ? "1 MB" : "5 MB"}` : "");
        datos.append(nombre, meta);
        item.append(icono, datos);
        if (tipo === "otro") avisos.push(`«${archivo.name}» no es JPG, PNG, WebP, PDF ni TXT.`);
        if (excede) avisos.push(`«${archivo.name}» es muy grande.`);
        if (puedeQuitar) {
          const quitar = document.createElement("button");
          quitar.type = "button";
          quitar.className = "btn btn-ghost btn-xs sgr-adjunto-quitar";
          quitar.textContent = "Quitar";
          quitar.setAttribute("aria-label", `Quitar ${archivo.name}`);
          quitar.addEventListener("click", () => {
            const quedan = new DataTransfer();
            Array.from(input.files).forEach((otro, i) => { if (i !== indice) quedan.items.add(otro); });
            input.files = quedan.files;
            pintar();
            (lista.querySelector(".sgr-adjunto-quitar") || input).focus();
          });
          item.append(quitar);
        }
        lista.append(item);
      });
      if (archivos.length > maximo) avisos.unshift(`Elegiste ${archivos.length} archivos: el máximo es ${maximo} por envío.`);
      estado.textContent = avisos.length ? avisos.join(" ")
        : `${archivos.length} ${archivos.length === 1 ? "archivo listo" : "archivos listos"} para enviar.`;
      estado.classList.toggle("is-error", avisos.length > 0);
    };
    input.addEventListener("change", pintar);
    pintar();
  });
})();
