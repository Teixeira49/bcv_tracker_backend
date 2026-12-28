"""Guardrail automatizado de protección de endpoints de escritura (issue #13).

Verifica que:
1. Toda ruta mutante (PUT/PATCH/DELETE) y toda ruta bajo ``/api/v1/admin/``
   declare ``verify_write_access`` y ``enforce_write_rate_limit``.
2. OpenAPI exponga los esquemas ``BearerAuth`` y ``QStashSignature`` y las
   rutas protegidas declaren ``security`` junto con respuestas ``401`` y ``429``.
"""

from fastapi.routing import APIRoute

import api.main as main
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.utils.constants.constants import Constants as c

_WRITE_METHODS = {"PUT", "PATCH", "DELETE"}
_ADMIN_PREFIX = f"{c.API_V1_STR}/admin/"
_INTERNAL_PREFIX = f"{c.API_V1_STR}/internal/"
_EXPLICIT_PROTECTED_PATHS = {"/health/ready"}


def _collect_dependency_calls(dependant):
    calls = set()
    for dep in getattr(dependant, "dependencies", []):
        if dep.call is not None:
            calls.add(dep.call)
        calls.update(_collect_dependency_calls(dep))
    return calls


def _protected_api_routes():
    routes = []
    for route in main.app.routes:
        if not isinstance(route, APIRoute):
            continue
        methods = route.methods or set()
        if (
            (methods & _WRITE_METHODS)
            or route.path.startswith(_ADMIN_PREFIX)
            or route.path.startswith(_INTERNAL_PREFIX)
            or route.path in _EXPLICIT_PROTECTED_PATHS
        ):
            routes.append(route)
    return routes


def test_all_write_and_admin_routes_enforce_auth_and_rate_limit():
    """Ninguna ruta de escritura o admin puede nacer sin auth y rate-limit."""
    protected = _protected_api_routes()
    assert protected, "Se esperaban rutas de escritura/admin registradas"

    missing_auth = []
    missing_rate_limit = []
    for route in protected:
        calls = _collect_dependency_calls(route.dependant)
        if verify_write_access not in calls:
            missing_auth.append(f"{sorted(route.methods)} {route.path}")
        if enforce_write_rate_limit not in calls:
            missing_rate_limit.append(f"{sorted(route.methods)} {route.path}")

    assert not missing_auth, f"Rutas sin verify_write_access: {missing_auth}"
    assert not missing_rate_limit, f"Rutas sin enforce_write_rate_limit: {missing_rate_limit}"


def test_openapi_documents_security_schemes_and_401_429_responses():
    """OpenAPI declara BearerAuth, QStashSignature (OR) y respuestas 401/429."""
    main.app.openapi_schema = None
    schema = main.app.openapi()
    security_schemes = schema.get("components", {}).get("securitySchemes", {})

    assert "BearerAuth" in security_schemes
    assert security_schemes["BearerAuth"]["type"] == "http"
    assert security_schemes["BearerAuth"]["scheme"] == "bearer"

    assert "QStashSignature" in security_schemes
    assert security_schemes["QStashSignature"]["type"] == "apiKey"
    assert security_schemes["QStashSignature"]["name"] == "Upstash-Signature"

    paths = schema.get("paths", {})
    for path, method in [
        (f"{c.API_V1_STR}/venezuela/update-currencies", "put"),
        (f"{c.API_V1_STR}/venezuela/update-currencies/{{market}}", "put"),
        (f"{c.API_V1_STR}/admin/settings/{{topic}}", "put"),
        (f"{c.API_V1_STR}/admin/settings/{{topic}}/enabled", "patch"),
        (f"{c.API_V1_STR}/admin/settings/{{topic}}", "delete"),
        (f"{c.API_V1_STR}/internal/alerts/dispatch", "post"),
        ("/health/ready", "get"),
    ]:
        operation = paths[path][method]
        assert operation.get("security") == [
            {"QStashSignature": []},
            {"BearerAuth": []},
        ], f"{method.upper()} {path} debe documentar QStashSignature O BearerAuth"
        responses = operation.get("responses", {})
        assert "401" in responses, f"{method.upper()} {path} sin respuesta 401 en OpenAPI"
        assert "429" in responses, f"{method.upper()} {path} sin respuesta 429 en OpenAPI"
