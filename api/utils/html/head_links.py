import html

THEME_V2_FONT_FAMILY = (
    "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, "
    "Helvetica, Arial, sans-serif"
)

THEME_V2_COLORS = {
    "primary_main": "#02466D",
    "secondary_main": "#064469",
    "bg_main": "#070E15",
    "bg_gradient_start": "#0B2B43",
    "bg_gradient_end": "#040A10",
    "surface_card": "#0A243A",
    "surface_panel": "#0B1724",
    "text_primary": "#FFFFFF",
    "text_secondary": "#8AA0B1",
    "text_muted": "#B0C1CE",
    "text_accent": "#5E8DAE",
    "semantic_success": "#39E079",
    "semantic_success_bg": "rgba(57, 224, 121, 0.15)",
    "semantic_error": "#F44336",
    "semantic_error_bg": "rgba(244, 67, 54, 0.15)",
    "semantic_warning": "#FF9800",
    "semantic_info": "#1187CE",
}

THEME_V2_CSS_VARS = f"""        :root {{
            --primary-main: {THEME_V2_COLORS["primary_main"]};
            --secondary-main: {THEME_V2_COLORS["secondary_main"]};
            --bg-main: {THEME_V2_COLORS["bg_main"]};
            --bg-gradient-start: {THEME_V2_COLORS["bg_gradient_start"]};
            --bg-gradient-end: {THEME_V2_COLORS["bg_gradient_end"]};
            --surface-card: {THEME_V2_COLORS["surface_card"]};
            --text-primary: {THEME_V2_COLORS["text_primary"]};
            --text-secondary: {THEME_V2_COLORS["text_secondary"]};
            --text-accent: {THEME_V2_COLORS["text_accent"]};
            --semantic-success: {THEME_V2_COLORS["semantic_success"]};
            --semantic-success-bg: {THEME_V2_COLORS["semantic_success_bg"]};
            --semantic-error: {THEME_V2_COLORS["semantic_error"]};
            --semantic-error-bg: {THEME_V2_COLORS["semantic_error_bg"]};
            --semantic-info: {THEME_V2_COLORS["semantic_info"]};
            --radius-sm: 12px;
            --radius-md: 16px;
            --radius-lg: 24px;
        }}"""

HEAD_META_TAGS = (
    '    <meta charset="UTF-8">\n'
    '    <meta name="viewport" content="width=device-width, initial-scale=1.0">'
)

FAVICON_ICO_LINK_HTML = '    <link rel="icon" href="/favicon.ico?v=2">'

FAVICON_PNG_LINK_HTML = (
    '    <link rel="icon" type="image/png" sizes="192x192" href="/favicon.png?v=2">'
)

FAVICON_APPLE_LINK_HTML = (
    '    <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png?v=2">'
)

# El fallback .ico va primero; el PNG 192x192 va después para que Chromium y
# Safari prioricen el icono nítido de alta resolución con cache-busting (?v=2).
FAVICON_EXTRA_LINKS_HTML = (
    f"{FAVICON_ICO_LINK_HTML}\n{FAVICON_PNG_LINK_HTML}\n{FAVICON_APPLE_LINK_HTML}"
)

FAVICON_LINKS_HTML = FAVICON_EXTRA_LINKS_HTML


def render_head_tags(title: str, include_png_favicon: bool = True) -> str:
    """Renderiza metadatos comunes, título escapado y links de favicon para ``<head>``."""
    safe_title = html.escape(title, quote=True)
    favicons = FAVICON_LINKS_HTML if include_png_favicon else FAVICON_EXTRA_LINKS_HTML
    return f"{HEAD_META_TAGS}\n    <title>{safe_title}</title>\n{favicons}"
