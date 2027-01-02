class Constants:

    APP_NAME = "DolarTracker"
    
    APP_SUMMARY = "API RESTful de alto rendimiento para el monitoreo y centralización de tasas de cambio en Venezuela (BCV, Paralelo y Cripto) con procesamiento concurrente y persistencia histórica."

    APP_DESCRIPTION="""
## ¡Bienvenido a DolarTracker! 🚀
Esta API proporciona acceso en tiempo real a las tasas cambiarias de Venezuela, consolidando datos de múltiples fuentes confiables:
*   **Banco Central de Venezuela (BCV)**: Tasas oficiales.
*   **Yadio.io**: Tasas del mercado paralelo.
*   **Binance P2P**: Tasas del mercado cripto (USDT/USDC).
*   **Bybit P2P**: Tasas del mercado cripto (USDT/USDC).
*   **OKX P2P**: Tasas del mercado cripto (USDT/USDC).
*   **Bitget P2P**: Tasas del mercado cripto (USDT/USDC).
*   **Airtm**: Tasas de compra/venta del dólar (USD/VES).
*   **DolarAPI**: Agregador del dólar oficial y paralelo (USD/VES).
*   **Exchange Monitor**: Agregador de mercados (valor propio + promedio estimado + mercados que reporta).
### Características Principales:
*   **Caché inteligente**: Caché TTL en memoria por fuente para lecturas en vivo y respaldo persistente en base de datos.
*   **Promediado automático**: Cálculo de valores medios en mercados volátiles.
*   **Persistencia**: Actualización masiva de la base de datos con un solo clic.
    """

    APP_LICENSE = {
        "name": "MIT License",
        "url": "https://opensource.org/licenses/MIT",
    }

    APP_CONTACT = {
        "name": "Teixeira49 Support",
        "url": "https://github.com/Teixeira49",
    }

    VERSION = "4.2.2"

    # Prefijo de versión del contrato de la API (versionado por path). Es
    # independiente de VERSION (versión semántica de la app / metadata OpenAPI):
    # un futuro `v2` convive con `v1` montando su propio router en paralelo.
    # Los endpoints de negocio cuelgan de aquí; la infraestructura (health,
    # docs, root) queda sin versionar.
    API_V1_STR = "/api/v1"

    EMPTY_STRING = ""

    EMPTY_SPACE = " "

    PAGE_LIMIT = 10

    F_HTML = 'lxml'

    # La verificación TLS se desactiva EXCLUSIVAMENTE para el host oficial del
    # BCV debido a incidencias recurrentes con su cadena de certificados en
    # entornos Linux/serverless. HttpClient rechaza verify=False para cualquier
    # otro host (ver api/core/client/http_client.py).
    BCV_VERIFY_TLS = False

    HTTP_TIMEOUT = 10.0

    # --- CORS ---
    # Orígenes locales por defecto cuando CORS_ORIGINS no está definida. En
    # producción/preview se configura con la lista explícita separada por comas.
    CORS_DEFAULT_ORIGINS = (
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
    )

    CORS_ALLOW_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")

    REQUEST_ID_HEADER = "X-Request-ID"

    REQUEST_ID_MAX_LENGTH = 128

    CORS_ALLOW_HEADERS = (
        "Authorization",
        "Content-Type",
        "Upstash-Signature",
        REQUEST_ID_HEADER,
    )

    CORS_EXPOSE_HEADERS = ("Retry-After", REQUEST_ID_HEADER)

    # --- Caché en memoria (TTL por tipo de fuente) ---
    # BCV cambia una vez al día; agregadores en minutos; paralelo/P2P en segundos.
    CACHE_TTL_BCV_SECONDS = 1800

    CACHE_TTL_AGGREGATOR_SECONDS = 300

    CACHE_TTL_PARALLEL_SECONDS = 60

    CACHE_TTL_CRYPTO_SECONDS = 45

    CACHE_MAX_ENTRIES = 128

    # --- Logging ---
    # Namespace raíz de los loggers del proyecto. Todo logger se cuelga de aquí
    # (`dolartracker.<modulo>`) para configurarse en un solo punto sin pisar la
    # configuración de uvicorn.
    LOGGER_NAMESPACE = "dolartracker"

    # Nivel por defecto si no se define la variable de entorno LOG_LEVEL.
    LOG_LEVEL_DEFAULT = "INFO"

    LOG_FORMAT_JSON = "json"

    LOG_FORMAT_TEXT = "text"

    # Formato estructurado y consistente de cada línea de log.
    LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

    LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

    STATUS_OK = 200

    STATUS_OK_MSG = 'Success'

    STATUS_OK_DEATILS = 'Elemento retornado con exito'

    STATUS_PARTIAL = 207

    STATUS_PARTIAL_MSG = 'Partial'

    STATUS_PARTIAL_DETAILS = 'Actualización completada parcialmente; algunas fuentes fallaron'

    # Reintentos internos por fuente en update_currencies (absorbe hipos
    # temporales sin depender de reintentos completos en QStash cuando hay 207).
    SOURCE_MAX_RETRIES = 1

    SOURCE_RETRY_DELAY = 1.0

    STATUS_NOT_FOUND = 404

    STATUS_NOT_FOUND_MSG = 'Not Found'

    STATUS_REQUEST_TIMEOUT = 408

    STATUS_REQUEST_TIMEOUT_MSG = 'Request Timeout'

    STATUS_TOO_MANY_REQUESTS = 429

    STATUS_TOO_MANY_REQUESTS_MSG = 'Too Many Requests'

    # --- Rate-limit de endpoints de escritura ---
    WRITE_RATE_LIMIT_MAX_REQUESTS = 10

    WRITE_RATE_LIMIT_WINDOW_SECONDS = 60

    WRITE_RATE_LIMIT_MAX_KEYS = 2048

    WRITE_RATE_LIMIT_EXCEEDED_MSG = (
        'Demasiadas peticiones de escritura. Intenta nuevamente más tarde.'
    )

    STATUS_BAD_GATEWAY = 502

    STATUS_BAD_GATEWAY_MSG = 'Bad Gateway'

    STATUS_INTERNAL_SERVER_ERROR = 500

    STATUS_INTERNAL_SERVER_ERROR_MSG = 'Internal Server Error'

    STATUS_ERROR_MSG = 'Error'

    # Mensaje genérico para errores internos no controlados (500). No expone
    # `str(exc)` al cliente para no filtrar detalles internos; el detalle real
    # se registra en el servidor.
    INTERNAL_ERROR_MSG = 'Ocurrió un error interno inesperado al procesar la solicitud.'

    # Mensajes de fallo de las fuentes externas de tasas (BCV, Yadio, Binance, Bybit, Airtm, Exchange Monitor).
    # {source} se rellena con el nombre de la plataforma afectada.
    SOURCE_TIMEOUT_MSG = 'Tiempo de espera agotado al consultar la fuente: {source}.'

    SOURCE_UNAVAILABLE_MSG = 'La fuente {source} no está disponible o respondió con un error.'

    SOURCE_PARSING_MSG = 'No se pudo interpretar la respuesta de la fuente: {source}.'

    SOURCE_EMPTY_MSG = 'La fuente {source} no devolvió ofertas disponibles.'

    # --- Variante, mercado y taxonomía de cotización (issues #73 y #74) -----
    # Una misma moneda de una misma plataforma puede cotizar en varias series a
    # la vez (compra/venta en los P2P y Airtm, promedio en modos averaged / EM).
    # ``VARIANT_NA`` es un centinela NO nulo: tanto PostgreSQL como SQLite
    # tratan los NULL como distintos entre sí en un índice único, así que una
    # columna nullable no impediría duplicados en la clave de negocio
    # ``(country_code, currency_id, platform_id, variant, market_type)``.
    VARIANT_NA = 'na'

    VARIANT_BUY = 'buy'

    VARIANT_SELL = 'sell'

    VARIANT_AVERAGE = 'average'

    # Eje de mercado (separado del lado/variante). En BD usa centinela 'na'
    # para proteger el UNIQUE; en JSON se serializa como null cuando es 'na'.
    MARKET_TYPE_NA = 'na'

    MARKET_TYPE_OFFICIAL = 'official'

    MARKET_TYPE_PARALLEL = 'parallel'

    # Taxonomía de tipos de activo en currency_types.
    ASSET_TYPE_FIAT = 'fiat'

    ASSET_TYPE_STABLECOIN = 'stablecoin'

    ASSET_TYPE_CRYPTO = 'crypto'

    # País por defecto (ISO-3166 alpha-2).
    DEFAULT_COUNTRY_CODE = 'VE'

    DEFAULT_COUNTRY_NAME = 'Venezuela'

    DEFAULT_COUNTRY_TIMEZONE = 'America/Caracas'

    QUOTE_CURRENCY_CODE_VE = 'VES'

    # Nombres canónicos limpios por código de moneda (Opción A, sin sufijos).
    CANONICAL_CURRENCY_NAMES = {
        'VES': 'Bolívar',
        'USD': 'Dólar',
        'EUR': 'Euro',
        'CNY': 'Yuan',
        'TRY': 'Lira',
        'RUB': 'Rublo',
        'BTC': 'Bitcoin',
        'USDT': 'Tether',
        'USDC': 'USD Coin',
    }

    # --- Assets públicos en Vercel Blob (issue #75) -------------------------
    # La API no usa el SDK de Vercel Blob en runtime; solo sirve URLs públicas
    # estables almacenadas en platforms.logo_url, currency_types.icon_url y
    # countries.flag_url. Si se migra a R2/S3, basta con actualizar estas URLs
    # y correr un UPDATE en BD.
    ASSETS_BASE_URL = 'https://4iub0o3ebxt9o3ac.public.blob.vercel-storage.com'

    CURRENCY_ICON_URLS = {
        'VES': f'{ASSETS_BASE_URL}/currencies/ves.png',
        'USD': f'{ASSETS_BASE_URL}/currencies/usd.png',
        'EUR': f'{ASSETS_BASE_URL}/currencies/eur.png',
        'CNY': f'{ASSETS_BASE_URL}/currencies/cny.png',
        'TRY': f'{ASSETS_BASE_URL}/currencies/try.png',
        'RUB': f'{ASSETS_BASE_URL}/currencies/rub.png',
        'BTC': f'{ASSETS_BASE_URL}/currencies/btc.png',
        'USDT': f'{ASSETS_BASE_URL}/currencies/usdt.png',
        'USDC': f'{ASSETS_BASE_URL}/currencies/usdc.png',
    }

    COUNTRY_FLAG_URLS = {
        'VE': f'{ASSETS_BASE_URL}/countries/ve.svg',
    }

    BCV_NAME = 'Banco Central de Venezuela'

    BCV_SLUG = 'bcv'

    BCV_PUBLIC_URL = 'https://www.bcv.org.ve'
    
    BCV_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/bcv.png'

    YADIO_NAME = 'Yadio.io'

    YADIO_SLUG = 'yadio'

    YADIO_PUBLIC_URL = 'https://yadio.io'

    YADIO_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/yadio.png'

    BINANCE_NAME = 'Binance'

    BINANCE_SLUG = 'binance'

    BINANCE_PUBLIC_URL = 'https://p2p.binance.com'

    BINANCE_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/binance.png'

    BYBIT_NAME = 'Bybit'

    BYBIT_SLUG = 'bybit'

    BYBIT_PUBLIC_URL = 'https://www.bybit.com'

    BYBIT_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/bybit.png'

    OKX_NAME = 'OKX'

    OKX_SLUG = 'okx'

    OKX_PUBLIC_URL = 'https://www.okx.com'

    OKX_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/okx.png'

    AIRTM_NAME = 'Airtm'

    AIRTM_SLUG = 'airtm'

    AIRTM_PUBLIC_URL = 'https://www.airtm.com'

    AIRTM_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/airtm.png'

    BITGET_NAME = 'Bitget'

    BITGET_SLUG = 'bitget'

    BITGET_PUBLIC_URL = 'https://www.bitget.com'

    BITGET_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/bitget.png'

    # Bitget aplica un rate limit por ráfaga más estricto que las otras fuentes:
    # 4 requests concurrentes al mismo endpoint gatillan 429. Por eso sus pares se
    # piden en serie (no en ráfaga) y cada request reintenta ante 429 con backoff
    # exponencial (respetando `Retry-After` si viene). Ver fix DT-017.
    BITGET_MAX_RETRIES = 2

    BITGET_RETRY_BACKOFF = 0.5

    HTTP_TOO_MANY_REQUESTS = 429

    DOLARAPI_NAME = 'DolarAPI'

    DOLARAPI_SLUG = 'dolarapi'

    DOLARAPI_PUBLIC_URL = 'https://dolarapi.com'

    DOLARAPI_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/dolarapi.png'

    EXCHANGE_MONITOR_NAME = 'Exchange Monitor'

    EXCHANGE_MONITOR_SLUG = 'exchange-monitor'

    EXCHANGE_MONITOR_PUBLIC_URL = 'https://exchangemonitor.net'

    EXCHANGE_MONITOR_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/exchange-monitor.png'

    MONITOR_DOLAR_LOGO_URL = f'{ASSETS_BASE_URL}/platforms/monitor-dolar.png'

    # Iconos en memoria para las entradas adicionales en vivo de Exchange Monitor
    # (bancos y otras plataformas que no se persisten en BD; issue #161).
    EXCHANGE_MONITOR_LIVE_ICON_URLS = {
        'bcv': BCV_LOGO_URL,
        'binance': BINANCE_LOGO_URL,
        'yadio': YADIO_LOGO_URL,
        'md': MONITOR_DOLAR_LOGO_URL,
        'bank-bancaribe': f'{ASSETS_BASE_URL}/banks/bank-bancaribe.png',
        'bank-exterior': f'{ASSETS_BASE_URL}/banks/bank-exterior.png',
        'bank-mercantil': f'{ASSETS_BASE_URL}/banks/bank-mercantil.png',
        'bank-provincial': f'{ASSETS_BASE_URL}/banks/bank-provincial.png',
        'bank-banesco': f'{ASSETS_BASE_URL}/banks/bank-banesco.png',
        'bank-bnc': f'{ASSETS_BASE_URL}/banks/bank-bnc.png',
        'bank-bvc': f'{ASSETS_BASE_URL}/banks/bank-bvc.png',
        'bank-instituciones': f'{ASSETS_BASE_URL}/banks/bank-instituciones.png',
    }

    # --- Exchange Monitor (scraping híbrido: token CSRF del HTML + JSON) -------
    # El sitio no expone API pública ni sirve las tasas en el HTML estático (los
    # contenedores llegan vacíos y se rellenan por JS). Se obtiene el token CSRF
    # del HTML y con él se pide el JSON de datos de Venezuela. Estas constantes
    # centralizan las claves del payload y los identificadores del sitio.
    EM_USER_AGENT = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                     'AppleWebKit/537.36 (KHTML, like Gecko) '
                     'Chrome/136.0.0.0 Safari/537.36')

    EM_PAGE_ACCEPT = ('text/html,application/xhtml+xml,application/xml;q=0.9,'
                      'image/avif,image/webp,*/*;q=0.8')

    EM_ACCEPT_LANGUAGE = 'es-VE,es;q=0.9,en;q=0.8'

    EM_ACCEPT = 'application/json, text/javascript, */*; q=0.01'

    # El endpoint de datos espera la zona horaria del cliente en el body.
    EM_TIMEZONE = 'America/Caracas'

    EM_TIMEZONE_KEY = 'timezone'

    # Los ids del sitio vienen prefijados por país (ej. "ve-em"). Persistimos
    # solo el valor propio del sitio (ve-em -> USD variant='na') y el promedio
    # estimado (ve-average -> USD variant='average'); el resto de mercados se
    # exponen solo en vivo.
    EM_ID_PREFIX = 've-'

    EM_ID_OWN = 've-em'

    EM_ID_AVERAGE = 've-average'

    # Claves del payload JSON de Exchange Monitor.
    EM_KEY_SUCCESS = 'success'

    EM_KEY_DATA = 'data'

    EM_KEY_SETTINGS = 'settings'

    EM_KEY_DATE = 'date'

    EM_KEY_ID = 'id'

    EM_KEY_NAME = 'name'

    EM_KEY_NAME_LARGE = 'name_large'

    EM_KEY_RATE = 'rate'
