import html

from api.utils.html.head_links import (
    THEME_V2_CSS_VARS,
    THEME_V2_FONT_FAMILY,
    render_head_tags,
)


def root_html(app_name: str, version: str) -> str:
    """Genera el HTML del panel de bienvenida (``/``) alineado a ``design/themeV2.json``."""
    safe_name = html.escape(app_name, quote=True)
    safe_version = html.escape(version, quote=True)
    head_tags = render_head_tags(f"{app_name} API")

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
{head_tags}
    <style>
{THEME_V2_CSS_VARS}
        * {{
            box-sizing: border-box;
        }}
        body {{
            font-family: {THEME_V2_FONT_FAMILY};
            background: linear-gradient(135deg, var(--bg-gradient-start), var(--bg-gradient-end));
            color: var(--text-primary);
            min-height: 100vh;
            margin: 0;
            padding: 24px 16px;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .panel {{
            width: 100%;
            max-width: 720px;
            background-color: var(--surface-card);
            border-radius: var(--radius-lg);
            padding: 32px;
            box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
        }}
        .hero {{
            text-align: center;
            margin-bottom: 28px;
        }}
        .logo {{
            width: 96px;
            height: 96px;
            margin-bottom: 16px;
        }}
        h1 {{
            margin: 0 0 8px 0;
            font-size: 32px;
            font-weight: 700;
            letter-spacing: 2px;
            text-transform: uppercase;
        }}
        .version {{
            display: inline-block;
            background-color: var(--primary-main);
            color: var(--text-primary);
            padding: 4px 12px;
            border-radius: 16px;
            font-size: 13px;
            font-weight: 500;
            margin-bottom: 16px;
        }}
        .subtitle {{
            color: var(--text-secondary);
            font-size: 16px;
            font-weight: 500;
            line-height: 1.6;
            margin: 0 auto;
            max-width: 560px;
        }}
        .section-title {{
            font-size: 13px;
            text-transform: uppercase;
            letter-spacing: 1px;
            color: var(--text-accent);
            margin: 24px 0 12px 0;
            font-weight: 700;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 12px;
        }}
        .btn {{
            display: flex;
            flex-direction: column;
            gap: 4px;
            padding: 14px 16px;
            border-radius: var(--radius-sm);
            background-color: var(--primary-main);
            color: var(--text-primary);
            text-decoration: none;
            transition: background-color 0.2s, transform 0.15s;
        }}
        .btn:hover {{
            background-color: var(--secondary-main);
            transform: translateY(-2px);
        }}
        .btn strong {{
            font-size: 15px;
        }}
        .btn span {{
            font-size: 13px;
            color: rgba(255, 255, 255, 0.8);
        }}
        .btn-outline {{
            background-color: transparent;
            border: 1.5px solid var(--primary-main);
        }}
        .btn-outline:hover {{
            background-color: rgba(2, 70, 109, 0.35);
        }}
        .btn-highlight {{
            background-color: var(--semantic-success);
            color: var(--bg-gradient-end);
        }}
        .btn-highlight:hover {{
            background-color: #2eb361;
        }}
        .btn-highlight span {{
            color: rgba(4, 10, 16, 0.82);
        }}
        .sources {{
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 8px;
        }}
        .chip {{
            background-color: var(--bg-main);
            color: var(--text-secondary);
            border: 1px solid rgba(94, 141, 174, 0.25);
            border-radius: 16px;
            padding: 4px 12px;
            font-size: 12px;
            font-weight: 500;
        }}
        .status-pill {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background-color: var(--semantic-success-bg);
            color: var(--semantic-success);
            padding: 4px 12px;
            border-radius: 16px;
            font-size: 12px;
            font-weight: 600;
            margin-left: 8px;
        }}
        footer {{
            margin-top: 28px;
            padding-top: 16px;
            border-top: 1px solid rgba(138, 160, 177, 0.18);
            text-align: center;
            color: var(--text-secondary);
            font-size: 13px;
        }}
        footer a {{
            color: var(--semantic-info);
            text-decoration: none;
        }}
        footer a:hover {{
            text-decoration: underline;
        }}
        @media (max-width: 520px) {{
            .panel {{
                padding: 24px 18px;
            }}
            h1 {{
                font-size: 26px;
            }}
        }}
    </style>
</head>
<body>
    <main class="panel">
        <header class="hero">
            <img src="/logo_center.svg" alt="Logo de {safe_name}" class="logo">
            <h1>{safe_name}</h1>
            <div>
                <span class="version">v{safe_version}</span>
                <span class="status-pill">API Activa</span>
            </div>
            <p class="subtitle">
                Plataforma centralizada de monitoreo cambiario en Venezuela. Consulta tasas oficiales,
                paralelas y P2P en tiempo real, explora la documentación interactiva o accede a nuestras aplicaciones.
            </p>
        </header>

        <h2 class="section-title">Documentación de la API</h2>
        <section class="grid" aria-label="Documentación">
            <a href="/redoc" class="btn">
                <strong>ReDoc UI</strong>
                <span>Referencia clara y organizada por mercado</span>
            </a>
            <a href="/docs" class="btn btn-outline">
                <strong>Swagger UI</strong>
                <span>Prueba endpoints de forma interactiva</span>
            </a>
        </section>

        <h2 class="section-title">Estado y Monitoreo</h2>
        <section class="grid" aria-label="Monitoreo">
            <a href="/health/ui" class="btn btn-outline">
                <strong>Panel de Salud</strong>
                <span>Disponibilidad de API y fuentes externas</span>
            </a>
            <a href="/health" class="btn btn-outline">
                <strong>Health JSON</strong>
                <span>Respuesta estructurada para monitoreo</span>
            </a>
        </section>

        <h2 class="section-title">Aplicaciones y Front-ends</h2>
        <section class="grid" aria-label="Aplicaciones">
            <a href="https://github.com/Teixeira49/bcv_tracker_app" class="btn btn-highlight" target="_blank" rel="noopener noreferrer">
                <strong>App Móvil ({safe_name})</strong>
                <span>Accede al cliente móvil oficial en GitHub</span>
            </a>
        </section>

        <h2 class="section-title">Fuentes integradas</h2>
        <div class="sources" aria-label="Fuentes soportadas">
            <span class="chip">BCV</span>
            <span class="chip">Yadio</span>
            <span class="chip">Binance P2P</span>
            <span class="chip">Bybit P2P</span>
            <span class="chip">OKX P2P</span>
            <span class="chip">Bitget P2P</span>
            <span class="chip">Airtm</span>
            <span class="chip">DolarAPI</span>
            <span class="chip">Exchange Monitor</span>
        </div>

        <footer>
            {safe_name} API · v{safe_version} ·
            <a href="/redoc">Documentación</a> ·
            <a href="https://github.com/Teixeira49/bcv_tracker_backend" target="_blank" rel="noopener noreferrer">Repositorio Backend</a>
        </footer>
    </main>
</body>
</html>
"""
