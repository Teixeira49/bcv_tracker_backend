import json
from fastapi.responses import HTMLResponse

from api.utils.html.head_links import (
    THEME_V2_COLORS,
    THEME_V2_FONT_FAMILY,
    render_head_tags,
)


def get_custom_redoc_html(app):
    # Definimos el objeto de tema optimizado para legibilidad en modo oscuro
    theme_obj = {
        "colors": {
            "primary": { "main": THEME_V2_COLORS["semantic_success"] },  # Acentos y links (usamos el verde éxito para resaltar)
            "success": { "main": THEME_V2_COLORS["semantic_success"] },
            "error": { "main": THEME_V2_COLORS["semantic_error"] },
            "text": { 
                "primary": THEME_V2_COLORS["text_primary"],          # Texto central principal legible
                "secondary": THEME_V2_COLORS["text_muted"]           # Texto de descripción/metadatos
            },
            "border": {
                "dark": THEME_V2_COLORS["primary_main"],
                "light": THEME_V2_COLORS["surface_panel"]
            },
            "tonalOffset": 0.2
        },
        "sidebar": {
            "backgroundColor": THEME_V2_COLORS["surface_card"],      # Color oscuro del menú
            "textColor": THEME_V2_COLORS["text_primary"],            # Texto blanco para el menú
            "activeTextColor": THEME_V2_COLORS["semantic_success"],  # Resaltador en verde
            "width": "260px"
        },
        "rightPanel": {
            "backgroundColor": THEME_V2_COLORS["surface_panel"],     # Fondo ligeramente más claro para el panel derecho
            "textColor": THEME_V2_COLORS["text_primary"]
        },
        "typography": {
            "fontSize": "16px",
            "fontFamily": THEME_V2_FONT_FAMILY,
            "headings": {
                "fontFamily": "system-ui, sans-serif",
                "fontWeight": "700",
                "color": THEME_V2_COLORS["text_primary"]             # Títulos blancos
            },
            "code": {
                "fontSize": "14px",
                "fontFamily": "monospace",
                "backgroundColor": "#0B1621",
                "color": THEME_V2_COLORS["text_primary"]
            }
        }
    }

    head_tags = render_head_tags(f"{app.title} - ReDoc Documentation")

    # Inicialización imperativa usando Redoc.init (Paso del 'theme' dentro de 'options' corregido)
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
{head_tags}
        <style>
            /* Fondo base para evitar parpadeos blancos */
            body {{
                margin: 0;
                padding: 0;
                background-color: {THEME_V2_COLORS["bg_gradient_end"]} !important;
                color: {THEME_V2_COLORS["text_primary"]};
            }}
        </style>
    </head>
    <body>
        <div id="redoc-container"></div>
        <script src="https://cdn.redoc.ly/redoc/v2.2.0/bundles/redoc.standalone.js"></script>
        <script>
            (function initRedoc() {{
                var container = document.getElementById('redoc-container');
                function mount() {{
                    if (typeof Redoc === 'undefined' || !container) {{
                        if (container) {{
                            container.innerHTML = '<div style="padding:2rem;color:#FFFFFF;font-family:system-ui,sans-serif;"><h2>No se pudo cargar ReDoc</h2><p>Verifica la conexión o visita <a href="/docs" style="color:#39E079;">/docs</a>.</p></div>';
                        }}
                        return;
                    }}
                    try {{
                        Redoc.init(
                            "{app.openapi_url}",
                            {{ theme: {json.dumps(theme_obj)} }},
                            container
                        );
                    }} catch (err) {{
                        container.innerHTML = '<div style="padding:2rem;color:#FFFFFF;font-family:system-ui,sans-serif;"><h2>Error renderizando la documentación</h2><p>Puedes usar <a href="/docs" style="color:#39E079;">/docs</a> como alternativa.</p></div>';
                        if (window.console && console.error) {{
                            console.error('ReDoc.init failed:', err);
                        }}
                    }}
                }}
                if (document.readyState === 'loading') {{
                    document.addEventListener('DOMContentLoaded', mount);
                }} else {{
                    mount();
                }}
            }})();
        </script>
    </body>
    </html>
    """
    return HTMLResponse(html_content)
