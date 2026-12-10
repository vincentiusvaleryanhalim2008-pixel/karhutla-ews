"""Peta dasar: CARTO bila CARTO_API_KEY terisi, selain itu Esri (tanpa key)."""
from urllib.parse import quote

import folium

from src import config as cfg

ESRI = ("https://server.arcgisonline.com/ArcGIS/rest/services/"
        "Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}")


def url_dasar() -> tuple[str, str]:
    key = cfg.get_secret("CARTO_API_KEY")
    if key:
        return ("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png?key=" + quote(key.strip()),
                "&copy; OpenStreetMap contributors &copy; CARTO")
    return ESRI, "Tiles &copy; Esri"


def peta_folium(**kw) -> folium.Map:
    url, attr = url_dasar()
    return folium.Map(tiles=url, attr=attr, **kw)
