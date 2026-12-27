import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

class Helper:
    def __init__(self):
        pass
    
    try:
        # Intentamos cargar la zona horaria de Caracas
        CARACAS_TZ = ZoneInfo('America/Caracas')
    except ZoneInfoNotFoundError:
        # Si falla (común en Windows sin tzdata), usamos UTC como fallback 
        # para que la app al menos inicie.
        import warnings
        warnings.warn("ZoneInfo 'America/Caracas' no encontrada. Usando UTC como respaldo. Instala 'tzdata'.")
        CARACAS_TZ = timezone.utc
    
    def getZoneTime(self):
        """Devuelve la hora actual en la zona de Caracas (o UTC de respaldo).

        :return: ``datetime`` con tzinfo de ``America/Caracas`` (o UTC si la zona
            no está disponible en el sistema).
        """
        return datetime.now(self.CARACAS_TZ)

    def formatCuValue(self, value: str) -> float:
        """Convierte un valor numérico en formato local o internacional a ``float``.

        Soporta:
        - Punto de miles y coma decimal (BCV): ``"1.012,83000642"`` → ``1012.83000642``
        - Coma de miles y punto decimal: ``"1,061.15"`` → ``1061.15``
        - Solo coma decimal: ``"782,74"`` → ``782.74``
        - Múltiples puntos sin coma (Exchange Monitor): ``"1.061.15"`` → ``1061.15``
        - Decimal simple o entero: ``"782.74"`` → ``782.74``, ``"0"`` → ``0.0``

        :param value: cadena con la tasa.
        :return: el valor como ``float``.
        """
        cleaned = value.strip()
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        elif cleaned.count(".") > 1:
            parts = cleaned.split(".")
            cleaned = "".join(parts[:-1]) + "." + parts[-1]
        parsed = float(cleaned)
        if not math.isfinite(parsed):
            raise ValueError(f"Valor numérico no finito: {value!r}")
        return parsed

    def rate_of_change(self, previous, current) -> float:
        """Calcula la variación porcentual (ROC) entre dos valores.

        Helper único de ROC del proyecto: lo usan tanto la persistencia
        (``save_currencies_to_db``) como el cálculo en vivo
        (``calculate_live_changes``), para no duplicar la fórmula ni el
        guard de división por cero.

        :param previous: valor previo (base de la comparación).
        :param current: valor actual.
        :return: ``((current - previous) / previous) * 100``; ``0.0`` si
            ``previous`` es ``None``/``0`` (sin base contra la cual comparar).
        """
        if previous and previous != 0:
            return ((current - previous) / previous) * 100
        return 0.0