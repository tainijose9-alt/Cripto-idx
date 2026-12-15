import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
TZ = ZoneInfo("America/Santo_Domingo")
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

ACTIVO = "Crypto IDX"
SUSCRIPTORES_FILE = "suscriptores.json"

BLOQUES = [
    (12, 0, 13, 0, 6, "12:00 PM"),
    (13, 0, 14, 0, 4, "1:00 PM"),
    (16, 0, 17, 30, 12, "4:00 PM"),
    (20, 0, 20, 45, 6, "8:00 PM"),
]

senales_bloque = {}
ultimo_rompimiento = None
last_update_id = 0


def cargar_suscriptores():
    if not os.path.exists(SUSCRIPTORES_FILE):
        return set()
    try:
        with open(SUSCRIPTORES_FILE, "r", encoding="utf-8") as f:
            return set(int(x) for x in json.load(f))
    except Exception:
        return set()


def guardar_suscriptores(subs):
    with open(SUSCRIPTORES_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(list(subs)), f)


suscriptores = cargar_suscriptores()


def tg_post(method, payload):
    r = requests.post(f"{API_URL}/{method}", json=payload, timeout=15)
    return r.json()


def enviar_a_todos(texto):
    for chat_id in list(suscriptores):
        res = tg_post(
            "sendMessage",
            {"chat_id": chat_id, "text": texto, "parse_mode": "Markdown"},
        )
        if not res.get("ok") and res.get("error_code") in (403, 400):
            suscriptores.discard(chat_id)
            guardar_suscriptores(suscriptores)


def procesar_nuevos_vip():
    global last_update_id
    data = tg_post("getUpdates", {"offset": last_update_id + 1, "timeout": 3})
    if not data.get("ok"):
        return

    for upd in data.get("result", []):
        last_update_id = upd["update_id"]
        msg = upd.get("message")
        if not msg:
            continue

        chat_id = msg["chat"]["id"]
        texto = (msg.get("text") or "").strip()

        if texto == "/start":
            suscriptores.add(chat_id)
            guardar_suscriptores(suscriptores)
            tg_post(
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": (
                        "✅ *Bot VIP Activo — Osotraderobot*\n"
                        "📊 *Activo:* Crypto IDX\n"
                        "🕒 *Horario (L-V, UTC-4 RD):* 12:00 PM, 1:00 PM, 4:00 PM y 8:00 PM.\n"
                        "Aquí recibirás las señales automáticamente cuando haya rompimiento."
                    ),
                    "parse_mode": "Markdown",
                },
            )


def bloque_activo(ahora):
    if ahora.weekday() >= 5:
        return None
    mins = ahora.hour * 60 + ahora.minute
    for h1, m1, h2, m2, limite, nombre in BLOQUES:
        if (h1 * 60 + m1) <= mins <= (h2 * 60 + m2):
            clave = f"{ahora.strftime('%Y-%m-%d')}_{nombre}"
            return clave, limite, nombre
    return None


def obtener_velas_indice():
    pares = [("BTCUSDT", 0.5), ("ETHUSDT", 0.3), ("LTCUSDT", 0.2)]
    series = []
    for symbol, peso in pares:
        r = requests.get(
            "https://api.binance.com/api/v3/klines",
            params={"symbol": symbol, "interval": "1m", "limit": 15},
            timeout=10,
        )
        data = r.json()
        if not isinstance(data, list) or len(data) < 12:
            return []
        series.append((data, peso))

    velas = []
    for i in range(15):
        high = sum(float(s[i][2]) * w for s, w in series)
        low = sum(float(s[i][3]) * w for s, w in series)
        close = sum(float(s[i][4]) * w for s, w in series)
        velas.append({"high": high, "low": low, "close": close})
    return velas


def detectar_rompimiento(velas):
    global ultimo_rompimiento
    if len(velas) < 12:
        return None

    ventana = velas[-11:-1]
    ultima = velas[-1]
    maximo = max(v["high"] for v in ventana)
    minimo = min(v["low"] for v in ventana)
    rango = max(maximo - minimo, 1e-6)
    margen = rango * 0.08

    if ultima["close"] > maximo + margen:
        nivel = round(maximo, 2)
        if ultimo_rompimiento != ("UP", nivel):
            ultimo_rompimiento = ("UP", nivel)
            return "COMPRA | ARRIBA ⬆️", nivel

    if ultima["close"] < minimo - margen:
        nivel = round(minimo, 2)
        if ultimo_rompimiento != ("DOWN", nivel):
            ultimo_rompimiento = ("DOWN", nivel)
            return "VENTA | ABAJO ⬇️", nivel

    return None


def formatear_senal(direccion, nivel, bloque_nombre, num, limite, hora_str):
    return (
        f"🤖 *SEÑAL VIP {ACTIVO.upper()}*\n"
        f"📊 *Activo:* {ACTIVO}\n"
        f"🕒 *Zona horaria:* UTC-4 (RD)\n"
        f"💥 *Rompimiento:* `{nivel}`\n"
        f"🧭 *Dirección:* *{direccion}*\n"
        f"⏰ *Hora:* {hora_str}\n"
        f"📌 *Señal:* {num}/{limite} ({bloque_nombre})"
    )


def run():
    while True:
        try:
            procesar_nuevos_vip()
            ahora = datetime.now(TZ)
            info = bloque_activo(ahora)
            if info:
                clave, limite, nombre = info
                usadas = senales_bloque.get(clave, 0)
                if usadas < limite:
                    velas = obtener_velas_indice()
                    rotura = detectar_rompimiento(velas)
                    if rotura:
                        direccion, nivel = rotura
                        num = usadas + 1
                        senales_bloque[clave] = num
                        msg = formatear_senal(
                            direccion, nivel, nombre, num, limite, ahora.strftime("%I:%M %p")
                        )
                        enviar_a_todos(msg)
            time.sleep(5)
        except Exception as e:
            print("Error:", e)
            time.sleep(5)


if __name__ == "__main__":
    run()
