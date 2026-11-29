# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Basemap tiles.

The browser never fetches tiles from the internet itself. Every tile goes
through /tiles/<source>/<z>/<x>/<y>.png on the backend, which asks a
TileProvider for the bytes. The remote provider caches what it fetches on
disk, so a basemap browsed once keeps working without a network. Local
images (.tif with .info) that are too large for a single overlay are tiled
on demand by LocalRasterProvider through the same route.
"""

import io
import math
import os
import time

CACHE_ROOT = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "umoos_c2")
TILE_SIZE = 256
BLANK_PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
             b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84"
             b"\x00\x00\x00\x00IEND\xaeB`\x82")


def mercator_bbox(z, x, y):
    """EPSG:3857 bounds (minx, miny, maxx, maxy) of tile z/x/y, for WMS sources."""
    half = math.pi * 6378137.0
    size = 2 * half / (1 << z)
    return (-half + x * size, half - (y + 1) * size, -half + (x + 1) * size, half - y * size)


class TileSource:
    def __init__(self, name, title, url="", attribution="", min_zoom=0, max_zoom=19,
                 subdomains="", overlay=False, provider=None, kind="xyz", group=""):
        self.name = name
        self.title = title
        self.url = url
        self.attribution = attribution
        self.min_zoom = min_zoom
        self.max_zoom = max_zoom
        self.subdomains = subdomains
        self.overlay = overlay
        self.kind = kind
        self.group = group
        self.provider = provider

    def to_dict(self):
        return {"name": self.name, "title": self.title, "attribution": self.attribution,
                "min_zoom": self.min_zoom, "max_zoom": self.max_zoom, "overlay": self.overlay,
                "kind": self.kind, "group": self.group, "url": f"/tiles/{self.name}/{{z}}/{{x}}/{{y}}.png"}


ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services"
USGS = "https://basemap.nationalmap.gov/arcgis/rest/services"
NOAA_WMS = ("https://gis.charttools.noaa.gov/arcgis/rest/services/MCS/NOAAChartDisplay/MapServer/exts/"
            "MaritimeChartService/WMSServer?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS=0,1,2,3,4,5,6,7"
            "&CRS=EPSG:3857&BBOX={bbox}&WIDTH=256&HEIGHT=256&FORMAT=image/png&TRANSPARENT=true&STYLES=")
GMRT_WMS = ("https://www.gmrt.org/services/mapserver/wms_merc?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap"
            "&LAYERS=topo&SRS=EPSG:3857&BBOX={bbox}&WIDTH=256&HEIGHT=256&FORMAT=image/png&STYLES=")

# Every source here answered for the MIT tile at zoom 14 when it was added. group orders the Layers panel.
CATALOG = {
    # imagery
    "esri_sat": dict(title="Esri World Imagery", group="Imagery", url=ESRI + "/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attribution="Esri, Maxar, Earthstar Geographics", max_zoom=19),
    "usgs_imagery": dict(title="USGS Imagery (US)", group="Imagery", url=USGS + "/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
                         attribution="USGS The National Map", max_zoom=16),
    "usgs_imagery_topo": dict(title="USGS Imagery + Topo (US)", group="Imagery",
                              url=USGS + "/USGSImageryTopo/MapServer/tile/{z}/{y}/{x}",
                              attribution="USGS The National Map", max_zoom=16),
    # street and plain bases
    "osm": dict(title="OpenStreetMap", group="Street", url="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                attribution="© OpenStreetMap contributors", max_zoom=19),
    "esri_street": dict(title="Esri World Street", group="Street", url=ESRI + "/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
                        attribution="Esri", max_zoom=19),
    "esri_natgeo": dict(title="Esri National Geographic", group="Street",
                        url=ESRI + "/NatGeo_World_Map/MapServer/tile/{z}/{y}/{x}", attribution="Esri, National Geographic",
                        max_zoom=16),
    "esri_light_gray": dict(title="Esri Light Gray", group="Street",
                            url=ESRI + "/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", attribution="Esri",
                            max_zoom=16),
    "esri_dark_gray": dict(title="Esri Dark Gray", group="Street",
                           url=ESRI + "/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", attribution="Esri",
                           max_zoom=16),
    # topography and relief
    "esri_topo": dict(title="Esri World Topo", group="Topo and relief", url=ESRI + "/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
                      attribution="Esri", max_zoom=19),
    "opentopo": dict(title="OpenTopoMap", group="Topo and relief", url="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
                     attribution="© OpenStreetMap contributors, SRTM; OpenTopoMap (CC-BY-SA)", subdomains="abc", max_zoom=17),
    "usgs_topo": dict(title="USGS Topo (US)", group="Topo and relief", url=USGS + "/USGSTopo/MapServer/tile/{z}/{y}/{x}",
                      attribution="USGS The National Map", max_zoom=16),
    "esri_hillshade": dict(title="Esri Hillshade", group="Topo and relief",
                           url=ESRI + "/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}", attribution="Esri", max_zoom=16),
    "usgs_relief": dict(title="USGS Shaded Relief (US)", group="Topo and relief",
                        url=USGS + "/USGSShadedReliefOnly/MapServer/tile/{z}/{y}/{x}", attribution="USGS The National Map",
                        max_zoom=16),
    # ocean and bathymetry
    "esri_ocean": dict(title="Esri Ocean Basemap", group="Ocean and bathymetry",
                       url=ESRI + "/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}", attribution="Esri, GEBCO, NOAA",
                       max_zoom=13),
    "gebco": dict(title="GEBCO bathymetry (NOAA NCEI)", group="Ocean and bathymetry",
                  url="https://tiles.arcgis.com/tiles/C8EMgrsFcRFL6LrL/arcgis/rest/services/GEBCO_basemap_NCEI/MapServer/tile/{z}/{y}/{x}",
                  attribution="GEBCO, NOAA NCEI", max_zoom=10),
    "gmrt": dict(title="GMRT bathymetry", group="Ocean and bathymetry", url=GMRT_WMS,
                 attribution="GMRT, Lamont-Doherty Earth Observatory", max_zoom=16),
    "emodnet": dict(title="EMODnet bathymetry (Europe)", group="Ocean and bathymetry",
                    url="https://tiles.emodnet-bathymetry.eu/2020/baselayer/web_mercator/{z}/{x}/{y}.png",
                    attribution="EMODnet Bathymetry Consortium", max_zoom=12),
    # charts (opaque: land is filled, so it is a basemap)
    "noaa_enc": dict(title="NOAA charts (ENC)", group="Charts", url=NOAA_WMS, attribution="NOAA Office of Coast Survey",
                     max_zoom=18),
    # overlays
    "openseamap": dict(title="OpenSeaMap marks", group="Overlays", url="https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png",
                       attribution="© OpenSeaMap contributors", overlay=True, max_zoom=18),
    "esri_places": dict(title="Esri places and labels", group="Overlays",
                        url=ESRI + "/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", attribution="Esri",
                        overlay=True, max_zoom=19),
    "esri_transport": dict(title="Esri roads", group="Overlays",
                           url=ESRI + "/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}", attribution="Esri",
                           overlay=True, max_zoom=19),
    "esri_ocean_ref": dict(title="Esri ocean labels", group="Overlays",
                           url=ESRI + "/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}", attribution="Esri",
                           overlay=True, max_zoom=13),
    "usgs_hydro": dict(title="USGS hydrography (US)", group="Overlays", url=USGS + "/USGSHydroCached/MapServer/tile/{z}/{y}/{x}",
                       attribution="USGS The National Map", overlay=True, max_zoom=16),
}


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

class TileProvider:
    """A source of 256 px PNG tiles. Implementations return bytes or None."""

    content_type = "image/png"

    async def get_tile(self, z, x, y):
        raise NotImplementedError

    def describe(self):
        return type(self).__name__


class RemoteXYZProvider(TileProvider):
    """Fetches an XYZ template over HTTP and keeps every tile on disk."""

    def __init__(self, name, url_template, cache_root=CACHE_ROOT, subdomains="", timeout=8.0,
                 user_agent="uMOOS_C2/0.1 (+pymoos2)"):
        self.name = name
        self.url_template = url_template
        self.subdomains = subdomains or ""
        self.cache_dir = os.path.join(cache_root, "tiles", name)
        self.timeout = timeout
        self.headers = {"User-Agent": user_agent}
        self._client = None
        self.stats = {"hits": 0, "fetched": 0, "failed": 0}
        self._failed_until = 0.0

    def _path(self, z, x, y):
        return os.path.join(self.cache_dir, str(z), str(x), f"{y}.png")

    def _url(self, z, x, y):
        s = self.subdomains[(x + y) % len(self.subdomains)] if self.subdomains else ""
        bbox = ",".join(f"{v:.3f}" for v in mercator_bbox(z, x, y)) if "{bbox}" in self.url_template else ""
        return self.url_template.format(z=z, x=x, y=y, s=s, bbox=bbox)

    async def _http(self):
        if self._client is None:
            import httpx
            self._client = httpx.AsyncClient(timeout=self.timeout, headers=self.headers, follow_redirects=True)
        return self._client

    async def get_tile(self, z, x, y):
        path = self._path(z, x, y)
        if os.path.isfile(path):
            self.stats["hits"] += 1
            with open(path, "rb") as f:
                return f.read()
        if time.time() < self._failed_until:
            return None
        try:
            client = await self._http()
            r = await client.get(self._url(z, x, y))
        except Exception:
            self.stats["failed"] += 1
            self._failed_until = time.time() + 5.0      # offline: stop hammering for a few seconds
            return None
        if r.status_code != 200 or not r.content:
            self.stats["failed"] += 1
            return None
        data = r.content
        if not data.startswith(b"\x89PNG"):
            data = _to_png(data)
            if data is None:
                return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        self.stats["fetched"] += 1
        return data

    def describe(self):
        return f"remote {self.url_template} cache={self.cache_dir}"


class LocalRasterProvider(TileProvider):
    """
    Tiles a georeferenced image on demand. The image is treated as linear in
    Web Mercator between its lat/lon corners, which is how tile-derived
    images (moos-map output) are built. Tiles are cached on disk.
    """

    def __init__(self, name, image_path, bounds, cache_root=CACHE_ROOT, max_zoom=19):
        self.name = name
        self.image_path = image_path
        (self.south, self.west), (self.north, self.east) = bounds
        self.cache_dir = os.path.join(cache_root, "tiles", name)
        self.max_zoom = max_zoom
        self._img = None
        self.stats = {"hits": 0, "rendered": 0}

    def _image(self):
        if self._img is None:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = None
            self._img = Image.open(self.image_path).convert("RGBA")
        return self._img

    async def get_tile(self, z, x, y):
        path = os.path.join(self.cache_dir, str(z), str(x), f"{y}.png")
        if os.path.isfile(path):
            self.stats["hits"] += 1
            with open(path, "rb") as f:
                return f.read()
        data = self._render(z, x, y)
        if data is None:
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        self.stats["rendered"] += 1
        return data

    def _render(self, z, x, y):
        from PIL import Image
        n = 2 ** z
        t_west = x / n * 360.0 - 180.0
        t_east = (x + 1) / n * 360.0 - 180.0
        t_north = _tile_lat(y, n)
        t_south = _tile_lat(y + 1, n)
        if t_east <= self.west or t_west >= self.east or t_north <= self.south or t_south >= self.north:
            return None
        img = self._image()
        w, h = img.size
        my_n, my_s = _merc(self.north), _merc(self.south)

        def px(lon):
            return (lon - self.west) / (self.east - self.west) * w

        def py(lat):
            return (my_n - _merc(lat)) / (my_n - my_s) * h

        box = (px(t_west), py(t_north), px(t_east), py(t_south))
        tile = Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (0, 0, 0, 0))
        # Portion of the tile covered by the image, in tile pixels
        sx0 = max(0.0, (self.west - t_west) / (t_east - t_west)) * TILE_SIZE
        sx1 = min(1.0, (self.east - t_west) / (t_east - t_west)) * TILE_SIZE
        sy0 = max(0.0, (_merc(t_north) - my_n) / (_merc(t_north) - _merc(t_south))) * TILE_SIZE
        sy1 = min(1.0, (_merc(t_north) - my_s) / (_merc(t_north) - _merc(t_south))) * TILE_SIZE
        crop = (max(0, int(math.floor(box[0]))), max(0, int(math.floor(box[1]))),
                min(w, int(math.ceil(box[2]))), min(h, int(math.ceil(box[3]))))
        if crop[2] <= crop[0] or crop[3] <= crop[1]:
            return None
        tw, th = int(round(sx1 - sx0)), int(round(sy1 - sy0))
        if tw <= 0 or th <= 0:
            return None
        piece = img.crop(crop).resize((tw, th), Image.BILINEAR)
        tile.paste(piece, (int(round(sx0)), int(round(sy0))), piece)
        buf = io.BytesIO()
        tile.save(buf, format="PNG")
        return buf.getvalue()

    def describe(self):
        return f"raster {self.image_path}"


def _merc(lat):
    lat = max(-85.05112878, min(85.05112878, lat))
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _tile_lat(y, n):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def _to_png(data):
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class TileRegistry:
    def __init__(self, cache_root=CACHE_ROOT):
        self.cache_root = cache_root
        self.sources = {}         # name -> TileSource

    def add_catalog(self, name):
        spec = CATALOG.get(name)
        if spec is None:
            return None
        if name in self.sources:
            return self.sources[name]
        provider = RemoteXYZProvider(name, spec["url"], self.cache_root, spec.get("subdomains", ""))
        src = TileSource(name, spec["title"], spec["url"], spec.get("attribution", ""),
                         spec.get("min_zoom", 0), spec.get("max_zoom", 19), spec.get("subdomains", ""),
                         spec.get("overlay", False), provider, group=spec.get("group", ""))
        self.sources[name] = src
        return src

    def add_raster(self, name, image_path, bounds, title=None, max_zoom=19):
        provider = LocalRasterProvider(name, image_path, bounds, self.cache_root, max_zoom)
        src = TileSource(name, title or name, "", os.path.basename(image_path), 0, max_zoom,
                         overlay=True, provider=provider, kind="raster")
        self.sources[name] = src
        return src

    def get(self, name):
        return self.sources.get(name)

    def to_list(self):
        return [s.to_dict() for s in self.sources.values()]
