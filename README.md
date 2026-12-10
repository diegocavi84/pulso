# Pulso

**La actualidad, sin ruido.** Un lector de noticias minimalista en español que reúne titulares de medios de referencia, los ordena por sección y por país, y añade una barra de mercados con datos gratuitos.

El proyecto no usa frameworks ni dependencias externas: un servidor en Python sirve la interfaz y una API JSON, y el frontend es HTML, CSS y JavaScript vanilla.

## Características

- **Cinco secciones editoriales:** Internacional, Política, Deportes, Economía y Finanzas.
- **Dieciséis ediciones por país:** México, Argentina, Colombia, Chile, España, Estados Unidos, Perú, Venezuela, Ecuador, Uruguay, Bolivia, Paraguay, Costa Rica, Panamá, República Dominicana y Guatemala.
- **Titulares en tiempo casi real** mediante RSS y Google News, con caché de 10 minutos.
- **Mercados:** S&P 500, Nasdaq, IBEX 35, Bitcoin, Ethereum y tipos de cambio.
- **Diseño editorial responsive**, modo claro/oscuro, esqueletos de carga, búsqueda local y actualización manual.
- **Sin cuentas, cookies, rastreo ni muros de pago.** Cada titular enlaza al artículo original.

## Cómo ejecutarlo

Requiere Python 3.10 o superior. No hace falta instalar nada más.

```bash
python3 server.py
```

Abre <http://127.0.0.1:8000>.

Para cambiar el puerto o escuchar en la red local:

```bash
PORT=8080 python3 server.py
HOST=0.0.0.0 PORT=8080 python3 server.py
```

> La primera carga de cada sección puede tardar varios segundos porque el servidor consulta varios RSS en paralelo. Después se sirve desde caché.

## Estructura

```
.
├── server.py         # Servidor HTTP, parser RSS, caché y API
├── README.md
└── web/
    ├── index.html    # Estructura de la página
    ├── styles.css    # Sistema visual y responsive
    ├── app.js        # Carga, renderizado, búsqueda y tema
    └── favicon.svg
```

## API

Todos los endpoints devuelven JSON y aceptan `?refresh=1` para saltarse la caché.

| Endpoint | Descripción |
| --- | --- |
| `GET /api/health` | Comprobación de estado. |
| `GET /api/meta` | Secciones, países, fuentes y TTL de caché. |
| `GET /api/section/{slug}` | Titulares de una sección (`internacional`, `politica`, `deportes`, `economia`, `finanzas`). |
| `GET /api/country/{code}` | Titulares de un país (`mx`, `ar`, `co`, `cl`, `es`, `us`, `pe`, `ve`, `ec`, `uy`, `bo`, `py`, `cr`, `pa`, `do`, `gt`). |
| `GET /api/markets` | Índices, criptomonedas y divisas. |

Cada artículo incluye `id`, `title`, `summary`, `link`, `image`, `source`, `sourceUrl` y `published` (ISO 8601 UTC). Los artículos de Google News suelen no traer imagen ni resumen; la interfaz muestra un fallback tipográfico.

## Fuentes

### Secciones

- **Internacional:** BBC Mundo, El País y France 24.
- **Política:** La Nación, Clarín, El Tiempo y El País.
- **Deportes:** El País, France 24, La Nación, Clarín y Olé.
- **Economía:** El País, France 24, Expansión y Cinco Días.
- **Finanzas:** Investing.com, Expansión y Google News (El Economista, Cinco Días, Expansión y Bloomberg Línea).

### Países

La mayoría usa el RSS del medio local. Cuando no hay un feed fiable se recurre a Google News RSS con una búsqueda restringida a medios del país (`site:`). Los nombres de dominio que devuelve Google News se normalizan a marcas legibles.

### Mercados

- **Índices:** endpoint público de cotizaciones de CNBC, con reintento individual si el lote no devuelve algún símbolo y Yahoo Finance como respaldo.
- **Criptomonedas:** [CoinGecko](https://www.coingecko.com/en/api) (precio y variación 24 h).
- **Divisas:** [ExchangeRate-API](https://www.exchangerate-api.com/) y, como respaldo, [Frankfurter](https://www.frankfurter.app/).

Las cotizaciones pueden tener retraso y no constituyen asesoramiento financiero.

## Caché y comportamiento

- Los feeds se guardan en caché **10 minutos** (`FEED_TTL`).
- Las vistas de sección y país, también **10 minutos** (`VIEW_TTL`).
- Los mercados, **5 minutos** (`MARKET_TTL`).
- El botón de actualizar del frontend solicita las vistas con `?refresh=1`.
- Si una fuente falla, se ignora y el resto de la sección sigue funcionando.
- Se limita el número de artículos por fuente para evitar que un solo medio monopolice una sección.
- Se deduplican titulares y enlaces antes de servir la respuesta.

## Notas de diseño

- Tipografías **Newsreader** (titulares) e **Inter** (interfaz), cargadas desde Google Fonts.
- Paleta cálida de papel con acento rojo; modo oscuro con variables CSS.
- La búsqueda (`Ctrl+K`, `/` o el icono de lupa) filtra en el navegador sobre los titulares ya cargados.
- El país elegido y el tema se guardan en `localStorage`.
- Interfaz accesible: navegación por teclado, `aria-live`, enlace para saltar al contenido y respeto por `prefers-reduced-motion`.

## Limitaciones

- Depende de la disponibilidad y del formato de los RSS de terceros; algunos medios cambian sus feeds sin aviso.
- Google News puede devolver nombres de fuente inconsistentes o enlaces de redirección.
- No hay base de datos ni historial: cada respuesta se genera a partir de la caché en memoria.
- El proyecto es un ejercicio editorial independiente y no está afiliado a los medios citados.

## Verificación rápida

```bash
curl -s http://127.0.0.1:8000/api/health
curl -s http://127.0.0.1:8000/api/meta
curl -s http://127.0.0.1:8000/api/section/internacional
curl -s http://127.0.0.1:8000/api/country/mx
curl -s http://127.0.0.1:8000/api/markets
```
