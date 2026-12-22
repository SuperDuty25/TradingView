# Tarjeta para compartir DesDiBot

La vista previa de `https://desdibot.com` en WhatsApp, Telegram, Facebook, LinkedIn, X,
Discord y otras redes se genera con metadatos Open Graph y una tarjeta propia de
**1200 × 630 px**.

![Tarjeta social de DesDiBot con el mensaje Mercado bajo control](<../static/brand/social/desdibot-og-1200x630.jpg>)

## Archivo publicado

- Imagen: `app/static/brand/social/desdibot-og-1200x630.jpg`
- URL pública: `https://desdibot.com/brand/social/desdibot-og-1200x630.jpg`
- Formato: JPEG RGB progresivo, optimizado.
- Peso: **87 331 bytes** (menos de 100 KB; WhatsApp suele mostrar vistas previas de hasta ~300 KB).
- SHA-256: `2ec51aeb97cefc2260238232b7d3c811f9eb6e0147e48072a6b6308c60998c27`
- Fuente reproducible: `app/tools/social-card/desdibot-og.html`

La imagen no contiene datos de una cuenta ni cotizaciones en tiempo real: el gráfico
es una ilustración generada localmente con el lenguaje visual del panel. La etiqueta
de precio y cuenta atrás reproduce el componente real de la aplicación.

## Dirección visual

- **Idea:** «Mercado bajo control.» — la disciplina y el método como centro del mensaje.
- **Paleta:** fondo verde terminal `#04110e`, menta de marca `#66efd1`, verde `#35d6a4`,
  rojo de bajada `#ff7f8d`, texto cálido `#f0fbf6`, oro de indicadores `#f7c85a`.
- **Tipografía:** Segoe UI (la familia del panel) para el titular y el cuerpo;
  Cascadia Code/Consolas para etiquetas técnicas, importes y dominio.
- **Composición:** logotipo oficial arriba a la izquierda; titular editorial a la
  izquierda; a la derecha una ventana de producto inclinada con velas, volumen, media
  móvil y la etiqueta integrada de precio + tiempo; una ficha de «Riesgo definido»
  aporta profundidad y explica otra capacidad real del producto. Marco fino y retícula
  técnica enmarcan la pieza.
- **Lectura en miniatura:** a 360 px de ancho siguen distinguiéndose DesDiBot, «Mercado
  bajo control.», `DESDIBOT.COM` y la silueta del gráfico. Los textos secundarios y de
  detalle pueden leerse en la vista grande.

No se prometen rendimientos. La frase y la ilustración son de producto; el gráfico
de la tarjeta se declara ilustrativo en su etiqueta accesible y en este documento.

## Metadatos activos

`app/static/index.html` declara:

- `og:type=website`, `og:site_name=DesDiBot`, `og:locale=es_VE`
- `og:url=https://desdibot.com/`
- `og:title=DesDiBot · Trading con disciplina`
- `og:description=Mercado bajo control: gráfico técnico, gestión de riesgo y ejecución multicuenta en una sola mesa de control.`
- `og:image` y `og:image:secure_url` con la URL HTTPS pública de la tarjeta
- `og:image:type=image/jpeg`, `og:image:width=1200`, `og:image:height=630`, `og:image:alt`
- `twitter:card=summary_large_image`, `twitter:title`, `twitter:description`,
  `twitter:image`, `twitter:image:alt`

La misma URL de imagen se sirve sin iniciar sesión y con `Content-Type: image/jpeg`.
La tarjeta también usa la descripción general de la página, alineada con la de Open Graph.

## Regenerar la tarjeta

El HTML de origen usa rutas relativas a los logotipos oficiales de `app/static/brand/`.
Se captura a tamaño exacto con Edge o Chrome en modo headless desde cualquier directorio:

```powershell
$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$html = (Resolve-Path 'app\tools\social-card\desdibot-og.html').Path
$uri  = [Uri]::new($html).AbsoluteUri
$png  = Join-Path $env:TEMP 'desdibot-og-master.png'
& $edge --headless=new --disable-gpu --hide-scrollbars --no-first-run --disable-extensions `
  --force-device-scale-factor=1 --window-size=1200,630 --screenshot=$png $uri
```

Después se convierte el PNG maestro a JPEG RGB optimizado con Pillow:

```python
from PIL import Image
im = Image.open(png).convert("RGB")
im.save(dest, "JPEG", quality=86, optimize=True, progressive=True, subsampling=2)
```

Ese ajuste produce la versión actual de 87 331 bytes. Si se cambia el diseño:

1. Capturar y revisar la imagen a tamaño completo y reducida a ~360 px.
2. Guardar con un **nombre nuevo**; WhatsApp conserva la tarjeta asociada a la URL
   anterior. Actualizar `og:image`, `og:image:secure_url` y `twitter:image` en
   `app/static/index.html`.
3. Actualizar los metadatos de tamaño/peso/hash en este documento, la prueba
   `test_social_share_card_and_open_graph_metadata` y la versión de caché del service worker.
4. Desplegar y solicitar la URL pública sin sesión para comprobar el Content-Type,
   los bytes y las etiquetas antes de compartir.

La prueba automática valida el conjunto de metadatos, que la imagen pública mida
1200 × 630, pese menos de 100 KB, sea JPEG y que exista la fuente editable.
