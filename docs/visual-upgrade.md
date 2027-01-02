# BAND//WIDTH: especificación de la mejora visual

Base: `feef28a` (fix/playability, ya con los nombres de parodia). Aplicada en la rama `feat/visual-upgrade`. Las secciones 1 a 7 son la especificación aprobada, con los valores del prototipo; la sección 8 dice qué cambió al integrarla.

## 1. La decisión

**Tinta al frente, bruma al fondo.** Todo lo que se pisa, se agarra o hace daño lleva contorno de tinta (`#1A1A2E`) y un filo claro. Todo lo demás pierde contorno y contraste, y se disuelve en el color del horizonte. Es la luz del arte del sitio (sol grande, capas de ciudad, tinta) convertida en regla de lectura.

Orden de lectura: 1) canto de la plataforma, 2) punto de instalación (tecla E en placa oscura) y rival (torreta ámbar), 3) jugador, 4) cables y postes, 5) ciudad y clima.

Se mantiene la década (indie de los 2010): vector limpio, contorno, luz atmosférica. Sin píxel visible, sin 3D.

**Se conserva:** un solo archivo, sin recursos externos, sin dependencias nuevas (pygame 2.6.1 y numpy, ya presentes). Colisiones, física, niveles y guardado no cambian.

## 2. Técnicas

| Pedida por el dueño | Qué es aquí | Cómo y dónde | Parámetros |
|---|---|---|---|
| Dispersión atmosférica | **Real, precalculada** | `_sky_light`: dispersión simple de Rayleigh + Mie + ozono, integrada en 96x54 (16 pasos de vista, 6 de sol) y ampliada con ruido contra bandas en `_bake_sky`. | `sun`, `alt` (Bogotá a 2600 m), `turb`, `expo`; `tint`/`k` llevan el resultado hacia la paleta; `lum` fija la luminancia media |
| | **Equivalente 2D** | Perspectiva aérea: `_fog` y `CityArt.fog_at` (Beer-Lambert) mezclan cada capa hacia el color del horizonte. | `haze`; profundidad 0.95 lejana, 0.62 media |
| Nubes volumétricas | **Reales, precalculadas** | `_bake_clouds`: volumen de 480 x alto/3 x 24, cúmulos de esferas erosionadas con ruido, 7 pasos de autosombra hacia el sol, integración frente a fondo. Se vuelven una imagen con paralaje y deriva: no cambian de forma ni se cruzan. | `clouds=((cobertura, y, alto), ...)` |
| Texturas PBR | **Reales, luz horneada** | `_material` + `_pbr` (GGX): altura, albedo, rugosidad y metal de 7 materiales a 256 px. Con cámara ortográfica y sol fijo, hornear la luz da el mismo resultado que calcularla por cuadro. | `walls`, `roof`, `glass`; sol del material `(-0.60, -0.58, 0.55)` |
| Geometría procedural | **Real** | Sierras por perfil + ruido (`RIDGES`), hitos por lista de piezas (`LANDMARKS`), fachadas (`_facade`), edificios de fondo por arquetipo (`paint_backdrop`). | datos por ciudad |
| Partículas en GPU | **Equivalente en CPU** | Ambiente sin estado: posición = f(tiempo, índice), como en un vertex shader (`FxLayer.ambient`). Efectos: reserva fija de 192 en numpy. | 6 a 40 motas por ciudad |
| Desenfoque de movimiento | **Equivalente** | Estela de 5 copias del jugador a más de 9.5 px/cuadro; lluvia y chispas alargadas según su velocidad; primer plano con copia ya desenfocada cuando la cámara pasa de 8.5 px/cuadro. | |
| | **Descartado: pantalla completa** | Borra los cantos que hay que leer al saltar y cuesta varias copias de pantalla por cuadro. | |

**Motor nuevo o GPU real: no se justifica.** El prototipo tarda 1.3 ms por cuadro de 16.7. Una GPU exigiría `moderngl` u otro contexto de video, prohibido por la regla de dependencias, para resolver un problema que no existe.

## 3. Las 10 ciudades

Los valores exactos están en `CITY_LOOK`, `RIDGES` y `LANDMARKS`. La tabla explica la intención; si difieren, mandan los datos.

| # | Ciudad | Hora y luz | Cielo: cenit a horizonte | Bruma | Nubes (cobertura) | Materiales y techo | Hito y cerros | Partículas |
|---|---|---|---|---|---|---|---|---|
| 0 | Monterrey | Tarde dorada, sol 8.5° izq. | `#4068C4` a `#FFB280` | 1.0 | 0.50 / 0.40 | estuco terracota y ocre, block, ladrillo; techo rojo | Cerro de la Silla, Faro del Comercio, naves y chimeneas | polvo; calor en lo lejano |
| 1 | CDMX | Media tarde velada, 15° der. | `#969EAC` a `#E2CCB0` | 1.7 | 0.62 / 0.30 | tezontle, ladrillo, estuco verde | torre escalonada, monumento de cúpula, columna; volcanes | jirones de smog |
| 2 | Guadalajara | Mañana limpia, 19.5° izq. | `#4A8CD6` a `#D6E2E8` | 0.75 | 0.52 / 0.46 | estuco crema, concreto claro, vidrio | catedral de agujas amarillas; lomas | flor de jacaranda |
| 3 | Río | Mediodía húmedo, 18° der. | `#3A9ED6` a `#CEECEC` | 1.05 | 0.55 / 0.55 | colores vivos, ladrillo | Corcovado con el Cristo, Pan de Azúcar, casas apiladas | gaviotas; lluvia |
| 4 | São Paulo | Anochecer gris, 4° der. | `#5C6286` a `#D6A496` | 1.5 | 0.72 / 0.52 | concreto, vidrio, block | torre escalonada, puente atirantado, edificio ondulado | llovizna |
| 5 | Dallas | Ocaso texano, 6° izq. | `#4660BE` a `#FFA064` | 0.85 | 0.42 / 0.32 | ladrillo, vidrio, concreto | torre con esfera de luces, rascacielos de perfil verde; llanura | polvo; viento |
| 6 | Bogotá | Mañana alta y fría, 19° der. | `#5C84B0` a `#CCD8DE` | 1.6 | 0.66 / 0.62 | ladrillo rojo casi total | Monserrate con iglesia; techos a dos aguas | jirones de neblina; lluvia |
| 7 | Buenos Aires | Tarde de otoño, 11° izq. | `#5482D2` a `#F0C8BA` | 0.9 | 0.50 / 0.42 | piedra París, azul, amarillo, rojo | Obelisco, cúpula verde, mansarda | hojas ocre; viento fuerte |
| 8 | Miami | Ocaso rosa, 5° der. | `#465CBA` a `#FF8CA8` | 0.8 | 0.46 / 0.52 | pasteles | art déco con aletas de neón, palmeras; mar | destellos aguamarina |
| 9 | Final | Noche de tormenta, 3° der. | `#1A1242` a `#E84682` | 1.2 | 0.60 / 0.55 | concreto y vidrio violeta | torre del espectro con anillo magenta; estrellas | brasas que suben |

Regla de luminancia: `lum` entre 0.38 y 0.50 de día, 0.055 de noche. No usar valores intermedios: ahí ni la tinta ni el filo claro contrastan. (Es el error que cometió la primera versión del prototipo.)

## 4. Elementos y estados

| Elemento | Diseño | Estados |
|---|---|---|
| Plataforma seca | losa con material, filo cálido de 3 px, tinta de 2 px | única |
| Plataforma mojada (resbala) | losa azul, **filo frío** `#CEECFF`, escurrimientos, charcos que reflejan el horizonte | con u sin ondas |
| Rejilla, viga, montaje | acero; el montaje lleva franja amarilla y negra | única |
| Fachadas y torres de soporte | decorativas, bajo la losa, se pierden en la bruma | única |
| Cable | naranja con tinta y paquete de luz viajando | libre / en uso |
| Poste | madera oscura con peldaños claros: "aquí se trepa" | única |
| Punto de instalación | mástil blanco, anillo violeta con tinta, tecla E | pendiente / instalado (mástil verde, ondas que suben) |
| Camión rival | camioneta con `self.brand`, franja de advertencia, torreta ámbar. Tres colores inventados (`LIVERIES`): ya no se eligen por marca | izquierda / derecha |
| Inhibidor | caja con tres anillos rojos sobre tinta | activo / congelado / daño (3 a 1 barras) |
| Personajes | el mismo dibujo, a 4x y reducido, con tinta, sombra y luz de borde; cuello añadido; las botas pisan la losa (antes se hundían 13 px) | todos los `AnimState` |
| NPC | mismo proceso, 8 poses de saludo | azotea / ventana |
| HUD | sin cambios. La barra del jefe estrena placa oscura y texto claro | normal / jefe |

**Efectos.** Aterrizaje: polvo en abanico (6 a 16 partículas según la caída) y aplastamiento de 8 cuadros, solo en el dibujo. Sprint: polvo en los talones y estela. Instalación: 26 chispas verdes, 3 ondas con tinta y el mástil cambia a verde. Jefe: aura por fase (violeta, rojo, azul, ámbar), maletín que late, camión de multas propio.

**Efectos reducidos** (Opciones > Efectos Visuales):

| Se apaga | Se mantiene |
|---|---|
| estelas, aplastamiento, motas, viento, ondas de charco, calor, deriva de nubes, vibración, franjas de glitch, desenfoque del primer plano | lluvia, polvo de aterrizaje (máx. 3), chispas de instalación, anillos de peligro |
| destellos de rayo y de golpe al jefe: opacidad máxima 40/255 | |
| especial de MorXel: marco fijo en vez de destellos de pantalla completa | |

**El ajuste se guarda** como `"reduced_effects"` y se lee con `is True`: un guardado viejo o alterado carga con efectos completos.

## 5. Rendimiento

Apple M5, nivel 2, 900 cuadros, 3 corridas. Tiempo de CPU por cuadro, sin esperas por otros procesos:

| | Antes | Después |
|---|---|---|
| Núcleo rápido: mediana / p95 / p99 | 2.3 / 4.3 / 4.7 ms | **1.3 / 3.5 / 6.4 ms** |
| Núcleo eficiente (cerca de 2x más lento): mediana / p95 / p99 | 4.8 / 7.3 / 11.1 ms | **3.0 / 6.8 / 12.0 ms** |
| Carga del nivel, rápido / eficiente | 27 / 45 ms | 645 / 1070 ms |
| Memoria máxima del proceso | 99 MB | 410 a 420 MB |

p95 y p99 son la peor de las 3 corridas. Caben en 16.7 ms.

- **Carga:** cuando hay escena previa, el horneado del fondo ocurre ahí, sobre una pantalla quieta. Los niveles 2 y 3 de cada ciudad reutilizan el fondo y solo hornean plataformas.
- **Memoria:** el pico es transitorio, de numpy al hornear la sierra (135 MB) y el cielo (85 MB). Si importa en equipos de 4 GB, hornear la sierra por mitades.
- **Picos restantes:** cada sprite nuevo cuesta de 3 a 5 ms la primera vez que aparece, repartidos en el juego.

## 6. Contraste

Aire junto al borde contra lo más contrastante a 4 px hacia adentro, Monterrey niveles 1 a 3. Es el porcentaje del contorno que llega a 3:1 (mínimo WCAG para gráficos):

| Elemento | Antes | Después |
|---|---|---|
| Plataformas (canto) | 66 % | **91 %** |
| Cables | 71 % | **99 %** |
| Postes | 100 % | 96 % |
| Jugador | 86 % | **100 %** |
| Puntos de instalación | 22 % | **97 %** |
| Camiones | 87 % | **99 %** |
| Texto del HUD | 9.6:1 | **12.0:1** |

Los postes bajan 4 puntos por los peldaños claros, pero su contraste mediano sube de 6.0 a 7.7:1. En las 10 ciudades el peor canto de plataforma queda en 3.4:1 (`test_visual.py`).

## 7. Orden de implementación

Todo está en el parche. Se puede aplicar entero o por pasos; cada paso deja el juego jugable.

| # | Paso | Aceptación |
|---|---|---|
| 1 | Kit visual (`SECTION 4B`), `CITY_LOOK`, `RIDGES`, `LANDMARKS` | `test_bandwidth.py` pasa; dibujar no gasta el azar del juego |
| 2 | `ParallaxBackground` | las 10 ciudades como en la tabla de la sección 3; mediana menor a 3 ms |
| 3 | Plataformas y horneado al cargar | peor canto de plataforma de 3:1 o más en las 10 ciudades |
| 4 | Entidades y personajes por `ink_sprite` | 90 % o más del contorno a 3:1 en cada elemento |
| 5 | `FxLayer`: aterrizaje, estela, instalación, ambiente | instalar una antena en cada ciudad sin excepciones |
| 6 | Jefe | 4 fases dibujadas; barra legible sobre magenta |
| 7 | Efectos reducidos **con guardado** | sin destellos ni estelas; el ajuste sobrevive a reiniciar |
| 8 | `test_visual.py` al repo y README | ambos chequeos pasan |
| 9 | Prueba en una laptop modesta real | 60 fps sostenidos; carga menor a 3 s |

**Contrato de las piezas nuevas.** `ink_sprite(paint, w, h)` recibe una función que dibuja con `PEN` en coordenadas 1x. `_cached(clave, crear)` guarda el resultado. Para una ciudad nueva basta con añadir datos.

## 8. Integración: lo que se añadió y lo que se desvió

**Pantallas.** Usan el mismo lenguaje: la ciudad en curso de fondo (`backdrop`), placas oscuras con filo claro (`plate`), lo elegido en una banda ámbar con texto de tinta (`menu_list`), rótulos con contorno (`headline`) y personajes a mayor escala (`hero`) sobre una viga (`beam`).

| Pantalla | Diseño |
|---|---|
| Menú | la cuadrilla desbloqueada sobre la viga y el cable de fibra en diagonal, como el arte del sitio |
| Personaje | cada quien sobre su torre; los bloqueados son silueta y candado |
| Mapa | América con las ciudades en su lugar; fibra tendida o ruta punteada; panel con postal, niveles, rival y peligro |
| Instalación | traza de los últimos segundos y medidor con zonas rotuladas (no depende solo del color) |
| Nivel completo / sin conexión | antena en línea con quien la instaló / antena caída y cable suelto |
| Opciones, idioma, ayuda, pausa, créditos y escenas | mismo fondo y placas |

**Camión rival.** Su patrulla mide 480 px aunque la azotea sea más corta. Cambiarla alteraría el juego, así que la camioneta viaja colgada de un teleférico: cable y torres con bruma, sin tinta, porque no se pisan. Ruta, choque y velocidad no cambian.

**Noche.** En la ciudad final la tinta no recorta contra el cielo oscuro. Los sprites llevan ahí un hilo claro por fuera (`CityArt.night`).

**Carga.** `ParallaxBackground.bake` hornea en 7 pasos. Menús y escenas adelantan trabajo entre cuadros; si el nivel llega antes, `run()` muestra la ciudad armándose con barras de señal. Cielo y sierra se componen por franjas para bajar el pico de memoria.

**Desviación.** El retrato del HUD ahora es el personaje real (antes, una cara genérica de casco azul). El resto del HUD no cambia.

**Tras la revisión de diseño.** La salida es una puerta con letrero, cerrada mientras falten antenas (`exit_door`). La flecha guía dice si lleva a una antena o a la salida. El jefe tiene su barra en la franja del HUD, un aviso de 3 s por fase y el letrero "controles invertidos", también con efectos reducidos. Sus camiones llevan picos porque dañan por arriba. Los vecinos siempre tienen piso y sus ventanas van en la fachada. Las franjas rojas y blancas solo las llevan los camiones, y cada rival tiene su color. `test_visual.py` exige que el 90 % de cada contorno llegue a 3:1 en las 10 ciudades. Los porcentajes de la sección 6 usan un método anterior, que contaba como contorno el borde inferior de la franja medida.

**Fuente.** Todo el texto usa Outfit Bold (OFL 1.1, `assets/fonts/`), la del logotipo en el sitio, en lugar de la que trae pygame (GPL). Es el único recurso externo. `GameFont` la dibuja en la caja de la anterior, así que los tamaños del código no cambian. `put` alinea por renglón los textos con mayúscula acentuada.

**Pendiente.** El paso 9: probar en una laptop modesta real.
