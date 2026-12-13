"""Limpieza del texto generado por el modelo."""

_QUOTE_PAIRS = {'"': '"', "“": "”", "«": "»"}


def strip_wrapping_quotes(text: str) -> str:
    """Quita las comillas que envuelven todo el texto (Nova a veces las añade).

    No toca el texto si las comillas aparecen también dentro, por ejemplo
    `"a" y "b"`, ni si solo hay una al principio o al final.
    """
    text = text.strip()
    if len(text) >= 2:
        opening, closing = text[0], text[-1]
        if _QUOTE_PAIRS.get(opening) == closing:
            inner = text[1:-1]
            if opening not in inner and closing not in inner:
                return inner.strip()
    return text
