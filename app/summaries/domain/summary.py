"""What a daily summary is: the instructions and the JSON schema every model must answer with."""

SYSTEM_PROMPT = """Eres un analista que resume un día de un grupo de Telegram de inversión en bolsa.
Recibes los mensajes del canal del analista (publica alertas de compra y venta)
y una selección de los comentarios de los miembros. Resume en español, sin inventar datos:
cita solo precios, niveles y tickers que aparezcan en los mensajes. Sé breve: quien lo lee
quiere entender el día de un vistazo."""

_SENTIMENT = {"type": "string", "enum": ["positivo", "negativo", "mixto", "neutral"]}
_STR = {"type": "string"}


def _obj(**props: object) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SUMMARY_SCHEMA = _obj(
    animo={**_SENTIMENT, "description": "ánimo general del chat"},
    titular={"type": "string", "description": "la causa principal del ánimo, en minúscula, máx. 12 palabras"},
    entradilla={"type": "string", "description": "2-3 frases: qué hizo el analista y cómo reaccionó el chat"},
    operaciones={
        "type": "array",
        "description": "compras, ventas y opiniones del analista sobre valores concretos, en orden de hora",
        "items": _obj(
            hora={"type": "string", "description": "HH:MM"},
            ticker={"type": "string", "description": "ticker en mayúsculas, p. ej. ORCL"},
            accion={"type": "string", "enum": ["compra", "venta", "mantener", "opinion", "aviso"]},
            detalle={"type": "string", "description": "precio, nivel, stop, objetivo, motivo"},
            reaccion={"type": "string", "description": "cómo reaccionó el chat, una frase"},
        ),
    },
    temas={
        "type": "array",
        "description": "3-6 temas de conversación del chat",
        "items": _obj(tema=_STR, sentimiento=_SENTIMENT, resumen=_STR),
    },
    destacado={
        "description": "tabla de cifras del día si las hay (p. ej. resultados de una empresa), si no null",
        "anyOf": [
            {"type": "null"},
            _obj(
                titulo={"type": "string", "description": "la conclusión de las cifras"},
                filas={
                    "type": "array",
                    "items": _obj(dato=_STR, real=_STR, esperado=_STR, por_debajo={"type": "boolean"}),
                },
                fuente={"type": "string", "description": "de qué mensajes salen las cifras"},
            ),
        ],
    },
)
