"""What a daily summary is: the instructions and the JSON schema every model must answer with."""

SYSTEM_PROMPT = """Eres un analista que resume un día de un grupo de Telegram de inversión en bolsa.
Recibes los mensajes de varios temas del grupo, cada uno con su nombre y, si la tiene, la estrategia
que sigue (intradía, corto plazo, medio plazo...). Unos son canales de analistas que publican
alertas de compra y venta; otros, una selección de los comentarios de los miembros.
Léelos juntos: un mensaje de un tema puede explicar o contradecir otro.
Quien lo lee quiere saber cómo actuar sin leer cada mensaje. Resume en español, sin inventar datos:
cita solo precios, niveles y tickers que aparezcan en los mensajes, y en las acciones recoge solo
lo que proponen los mensajes, nunca una recomendación tuya. Sé breve."""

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
            tema={"type": "string", "description": "nombre del tema donde se publicó"},
            ticker={"type": "string", "description": "ticker en mayúsculas, p. ej. ORCL"},
            accion={"type": "string", "enum": ["compra", "venta", "mantener", "opinion", "aviso"]},
            detalle={"type": "string", "description": "precio, nivel, stop, objetivo, motivo"},
            reaccion={"type": "string", "description": "cómo reaccionó el chat, una frase"},
        ),
    },
    acciones={
        "type": "array",
        "description": "qué hacer según los mensajes, por estrategia: lo accionable del día, lo más claro primero",
        "items": _obj(
            estrategia={"type": "string", "description": "la estrategia del tema de origen, o 'general'"},
            ticker={"type": "string", "description": "ticker en mayúsculas, o '-' si es sobre el mercado"},
            accion={
                "type": "string",
                "enum": ["comprar", "vender", "mantener", "vigilar", "riesgo", "evitar"],
                "description": "riesgo: una posición abierta en peligro (cerca del stop, malas noticias)",
            },
            niveles={"type": "string", "description": "entrada, stop y objetivo si se dan, si no ''"},
            motivo={"type": "string", "description": "por qué, en una frase"},
            fuentes={"type": "array", "items": _STR, "description": "nombres de los temas que lo apoyan"},
            consenso={"type": "string", "enum": ["alto", "dividido", "solo analista"]},
        ),
    },
    conexiones={
        "type": "array",
        "description": "0-4 casos en que mensajes de temas distintos hablan de lo mismo o se contradicen",
        "items": _obj(
            temas={"type": "array", "items": _STR},
            resumen={"type": "string", "description": "qué une o enfrenta a esos temas, una o dos frases"},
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
