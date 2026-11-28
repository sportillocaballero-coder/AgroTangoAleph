export default function ({ parentElement, setTriggerValue }) {
  const boton = parentElement.querySelector("button");
  const estado = parentElement.querySelector("[role='status']");
  estado.textContent = "";
  const Reconocimiento = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Reconocimiento) {
    boton.disabled = true;
    estado.textContent = "Para hablar, abrí la app en Chrome o Edge.";
    return;
  }

  boton.disabled = false;
  let voz;
  boton.onclick = () => {
    boton.disabled = true;
    voz = new Reconocimiento();
    voz.lang = "es-AR";
    voz.onstart = () => {
      estado.textContent = "Te escucho…";
    };
    voz.onresult = (evento) => {
      const pregunta = evento.results[0][0].transcript.trim();
      if (pregunta) {
        estado.textContent = "Buscando la respuesta…";
        setTriggerValue("pregunta", pregunta);
      }
    };
    voz.onerror = (evento) => {
      estado.textContent = evento.error === "not-allowed"
        ? "Permití el micrófono para hablar con Tango."
        : "No se entendió la pregunta. Probá otra vez o escribila abajo.";
    };
    voz.onend = () => {
      boton.disabled = false;
      if (estado.textContent === "Te escucho…") estado.textContent = "";
    };
    try {
      voz.start();
    } catch {
      boton.disabled = false;
      estado.textContent = "No pudimos abrir el micrófono. Probá otra vez.";
    }
  };

  return () => {
    boton.onclick = null;
    if (voz) {
      voz.onresult = voz.onend = voz.onerror = voz.onstart = null;
      voz.abort();
    }
  };
}
