# Observatory station

Use a city name or city, country. No automatic precise location or IP location is sent to weather services.

| Command | Data source | Keys |
| --- | --- | --- |
| :weather city | Open-Meteo model, seven days | i radar, u wind |
| :radar city | RainViewer composite observations | p older, n newer, z scale |
| :wind city / :windy city | Open-Meteo hourly wind, gusts and precipitation | m regional model wind field |
| :solar | NOAA GOES, NOAA SUVI, NASA SDO | i images |
| :aurora | Lancaster University AuroraWatch / NOAA links | text reading |

Use h/l to page, j/k to select, Enter to view, q to return one level, w to return to the Wiki prompt. Uppercase keys work. On line-mode terminals press Enter after the key. If graphics are enabled, f/t/g sends normal/tiny/huge via the negotiated format (Robot, JPEG, GIF, PCX, M1); i gives a text preview on the radar/wind image pages. In the solar image menu, choose the actual wavelength or visible solar image by index. Text-only terminals never receive unsolicited image frames.

## Data provenance

RainViewer radar is a recent composite, not a local forecast. A frame's
generation UTC time is shown (individual radar observations may be older).
Gray indicates unavailable or unconfirmed coverage; an empty map is not proof
of dry weather. The map uses a 320x188 Mercator crop with selected-place
crosshair, coarse coastlines/borders and a scale bar. Historical frames and
three zoom levels are available on request. The public educational/community
API is rate limited; access may be unavailable in some regions. Tiles and
metadata are fetched only on demand and cached within strict limits.

Radar: https://www.rainviewer.com/ and
https://www.rainviewer.com/api/weather-maps-api.html

Geography: public-domain Natural Earth 1:110m coastline and land-boundary
lines, https://www.naturalearthdata.com/ ; reduced to hundredths of a degree,
packed as gzip JSON in natural_earth_lines.json.gz. Not suitable for navigation
or legal boundary interpretation. Source GeoJSON:
https://github.com/nvkelso/natural-earth-vector/tree/master/geojson
(ne_110m_coastline.geojson and ne_110m_admin_0_boundary_lines_land.geojson).

Wind: https://open-meteo.com/ — current and 24-hour model estimates, not
instrument observations. The regional wind map shows 15 actual model sample
locations (not a fabricated smooth field); arrows point downwind and numbers
give speed in km/h. Includes direct Windy map link for that location.
Windy Point Forecast's free testing API returns modified data and is not
licensed for production; we do not present those as real forecasts or scrape
Windy's proprietary maps. See https://api.windy.com/point-forecast/pricing .

Solar: https://www.swpc.noaa.gov/products/solar-ultraviolet-imager-suvi and
https://umbra.gsfc.nasa.gov/images/latest.html . Current images show actual
solar wavelengths, not a matched image of the latest catalogued flare.
Individual image timestamps may differ from the flare report. Never infer
local aurora visibility, space-weather danger or optical safety from images.

For important decisions consult official weather warnings and appropriate
observations.
