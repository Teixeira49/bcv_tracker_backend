from pydantic import BaseModel, ConfigDict, Field
from typing import Generic, List, Optional, TypeVar

from api.utils.constants.constants import Constants as c

T = TypeVar("T")


class PaginationMeta(BaseModel):
    page: int = Field(..., description="Número de página actual")
    size: int = Field(..., description="Cantidad de elementos por página")
    total: int = Field(..., description="Total de registros disponibles para la consulta")
    total_pages: int = Field(..., description="Cantidad total de páginas disponibles")


class BaseResponse(BaseModel, Generic[T]):
    status: str = Field(..., description="Estado de la respuesta (ej. Success)")
    message: str = Field(..., description="Detalle o mensaje de la operación")
    data: Optional[T] = Field(None, description="Datos de la respuesta")
    meta: Optional[PaginationMeta] = Field(None, description="Metadatos de paginación")


class CurrencySchema(BaseModel):
    id: Optional[int] = None
    country_code: Optional[str] = c.DEFAULT_COUNTRY_CODE
    code: str
    name: str
    platform: str
    # Serie de la cotización dentro de la clave de negocio: "buy"/"sell" en P2P
    # y Airtm, "average" en promedios/EM, y "na" en fuentes de una sola serie.
    variant: Optional[str] = None
    # Eje de mercado ("official" | "parallel"), null en JSON cuando en BD es 'na'.
    market_type: Optional[str] = None
    asset_type: Optional[str] = None
    source_date: Optional[str] = None
    value: float
    change: float
    createDate: Optional[str] = None
    updateDate: Optional[str] = None
    platform_img: Optional[str] = None
    currency_icon: Optional[str] = None
    country_flag: Optional[str] = None


class CurrencyHistorySchema(BaseModel):
    id: int
    country_code: str = c.DEFAULT_COUNTRY_CODE
    code: str
    name: str
    platform: str
    variant: Optional[str] = None
    market_type: Optional[str] = None
    asset_type: Optional[str] = None
    source_date: Optional[str] = None
    value: float
    change: float
    recorded_at: str
    platform_img: Optional[str] = None
    currency_icon: Optional[str] = None
    country_flag: Optional[str] = None


class BcvResponseData(BaseModel):
    date: Optional[str] = None
    currencies: List[CurrencySchema]


class AllCurrenciesResponseData(BaseModel):
    bcv: List[CurrencySchema]
    yadio: List[CurrencySchema]
    binance: List[CurrencySchema]
    bybit: List[CurrencySchema]
    exchange_monitor: List[CurrencySchema]


class FailedMarketSchema(BaseModel):
    market: str = Field(..., description="Mercado que falló durante la actualización")
    error: str = Field(..., description="Descripción del error ocurrido en la fuente")


class UpdateCurrenciesResponseData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    message: str
    updated_currencies: Optional[int] = Field(None, alias="updated_count")
    succeeded_markets: List[str] = Field(default_factory=list)
    failed_markets: List[FailedMarketSchema] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    status: str = Field(..., description="Estado del error (ej. Error)")
    message: str = Field(..., description="Mensaje detallado del error")
