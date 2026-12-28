import html
from typing import Optional

from api.utils.html.head_links import (
    THEME_V2_CSS_VARS,
    THEME_V2_FONT_FAMILY,
    render_head_tags,
)


def error_html(
    title: str = "Servicio temporalmente no disponible",
    message: str = "No se pudo completar la inicialización del servicio. Intenta nuevamente más tarde.",
    status_code: int = 503,
    detail_hint: Optional[str] = None,
    debug_url: Optional[str] = None,
    app_name: str = "DolarTracker",
) -> str:
    """Genera una vista HTML de error con branding dark-mode de ``themeV2.json``."""
    safe_app_name = html.escape(app_name, quote=True)
    safe_title = html.escape(title, quote=True)
    safe_message = html.escape(message, quote=True)
    safe_status = int(status_code)

    head_tags = render_head_tags(f"{app_name} - Error {safe_status}")

    hint_block = ""
    if detail_hint:
        safe_hint = html.escape(detail_hint, quote=True)
        hint_block = f'\n        <p class="hint">{safe_hint}</p>'

    debug_action = ""
    if debug_url and debug_url.startswith("/"):
        safe_debug_url = html.escape(debug_url, quote=True)
        debug_action = (
            f'\n            <a href="{safe_debug_url}" class="btn btn-outline">'
            "Ver detalle técnico</a>"
        )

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
            max-width: 560px;
            background-color: var(--surface-card);
            border: 1px solid var(--primary-main);
            border-radius: var(--radius-lg);
            padding: 32px;
            box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
            text-align: center;
        }}
        .logo {{
            width: 80px;
            height: 80px;
            margin-bottom: 16px;
        }}
        .badge-row {{
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            margin-bottom: 16px;
            flex-wrap: wrap;
        }}
        .status-badge {{
            display: inline-block;
            background-color: var(--semantic-error-bg);
            color: var(--semantic-error);
            border: 1px solid rgba(244, 67, 54, 0.35);
            padding: 4px 12px;
            border-radius: 16px;
            font-size: 12px;
            font-weight: 700;
            letter-spacing: 0.5px;
            text-transform: uppercase;
        }}
        .brand-badge {{
            display: inline-block;
            background-color: rgba(57, 224, 121, 0.12);
            color: var(--semantic-success);
            padding: 4px 12px;
            border-radius: 16px;
            font-size: 12px;
            font-weight: 600;
        }}
        h1 {{
            margin: 0 0 12px 0;
            font-size: 24px;
            font-weight: 700;
            color: var(--text-primary);
        }}
        .message {{
            color: var(--text-secondary);
            font-size: 15px;
            line-height: 1.6;
            margin: 0 0 20px 0;
        }}
        .hint {{
            background-color: var(--bg-gradient-end);
            border: 1px solid rgba(94, 141, 174, 0.25);
            border-radius: var(--radius-sm);
            color: var(--text-secondary);
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 13px;
            line-height: 1.5;
            padding: 12px 14px;
            margin: 0 0 24px 0;
            text-align: left;
            word-break: break-word;
        }}
        .actions {{
            display: flex;
            justify-content: center;
            gap: 12px;
            flex-wrap: wrap;
        }}
        .btn {{
            display: inline-block;
            background-color: var(--primary-main);
            border: 1.5px solid var(--primary-main);
            color: var(--text-primary);
            padding: 11px 24px;
            border-radius: var(--radius-sm);
            font-size: 14px;
            font-weight: 600;
            text-decoration: none;
            transition: background-color 0.2s, transform 0.15s;
        }}
        .btn:hover {{
            background-color: var(--secondary-main);
            transform: translateY(-1px);
        }}
        .btn-outline {{
            background-color: transparent;
            border-color: var(--semantic-success);
            color: var(--semantic-success);
        }}
        .btn-outline:hover {{
            background-color: rgba(57, 224, 121, 0.15);
        }}
        footer {{
            margin-top: 24px;
            padding-top: 14px;
            border-top: 1px solid rgba(138, 160, 177, 0.18);
            color: var(--text-secondary);
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <main class="panel" role="alert">
        <img src="/logo_center.svg" alt="Logo de {safe_app_name}" class="logo">
        <div class="badge-row">
            <span class="status-badge">HTTP {safe_status}</span>
            <span class="brand-badge">{safe_app_name}</span>
        </div>
        <h1>{safe_title}</h1>
        <p class="message">{safe_message}</p>{hint_block}
        <div class="actions">
            <a href="/" class="btn">Reintentar</a>{debug_action}
        </div>
        <footer>
            {safe_app_name} API
        </footer>
    </main>
</body>
</html>
"""
