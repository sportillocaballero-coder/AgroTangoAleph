"""Íconos propios de Agrotango: trazos simples de un solo color, sin emojis.

Son pocos a propósito: solo marcan acciones (hablar, escuchar, agregar) y a la persona en la charla.
Cada forma se dibuja en una grilla de 24 × 24 con línea de 2 px y puntas redondeadas.
"""
from __future__ import annotations

import base64

FORMAS = {
    # Cápsula del micrófono, el arco del soporte y el pie
    "microfono": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0"/>'
                 '<path d="M12 17.5V21"/>',
    # Parlante con una sola onda
    "parlante": '<path d="M4 9.5h3.5L12 6v12l-4.5-3.5H4z"/><path d="M16 9a4.5 4.5 0 0 1 0 6"/>',
    "mas": '<path d="M12 5v14M5 12h14"/>',
    # Cabeza y hombros
    "persona": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    # Tango: una T, nada más
    "tango": '<path d="M6 6.5h12M12 6.5V19"/>',
}


def svg(nombre: str, color: str = "currentColor", tam: int = 24, fondo: str | None = None,
        borde: str = "#3A3A40") -> str:
    """El ícono como SVG. Con `fondo`, va dentro de un cuadrado con borde fino (para avatares)."""
    caja = (f'<rect x=".5" y=".5" width="23" height="23" fill="{fondo}" stroke="{borde}" stroke-width="1"/>'
            if fondo else "")
    escala = ' transform="translate(3 3) scale(.75)"' if fondo else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{tam}" height="{tam}">{caja}'
            f'<g fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"{escala}>'
            f'{FORMAS[nombre]}</g></svg>')


def _uri(nombre: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg(nombre, "#000").encode()).decode()


def css_botones(asignacion: dict[str, str]) -> str:
    """CSS que pone el ícono antes del texto de un botón o desplegable con esa clave (st-key-...).

    Las claves que empiezan con "panel_" son desplegables: el ícono va solo en su título, no en los botones
    de adentro. El ícono se usa como máscara y se pinta con el color del texto, así combina en cualquier estado.
    """
    reglas = []
    for clave, nombre in asignacion.items():
        uri = _uri(nombre)
        destino = "summary p::before" if clave.startswith("panel_") else "button p::before"
        reglas.append(
            f'.st-key-{clave} {destino} {{'
            f'content: ""; display: inline-block; width: 1.25em; height: 1.25em; margin-right: .45em;'
            f'vertical-align: -.25em; background-color: currentColor;'
            f'-webkit-mask: url("{uri}") center / contain no-repeat; mask: url("{uri}") center / contain no-repeat; }}'
        )
    return "\n".join(reglas)
