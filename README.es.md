# keepwarm

[English](README.md) | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | Español

Mantiene activa la caché de prompts de las sesiones de Claude Code que elijas, para que volver unas horas después no suponga pagar por reescribirla entera.

Es una pequeña página web en tu propio equipo, en seis idiomas. No es oficial ni está afiliada a Anthropic.

![Sesiones registradas y gráfico de costes (datos de demostración inventados)](docs/screenshot.es.png)

## Requisitos

- Python 3.9 o posterior. No hay que instalar paquetes
- Claude Code con la sesión iniciada y la caché de 1 hora en la conversación principal (lo predeterminado en una suscripción dentro del uso incluido)
- Linux. En macOS debería funcionar si se inicia a mano, pero no se ha probado; en Windows tampoco

## Uso

```bash
git clone https://github.com/e950280/keepwarm.git
cd keepwarm
python3 keepwarm.py          # iniciar; puerto 8787 por defecto
python3 keepwarm.py --url    # en otra terminal: mostrar tu enlace privado
./install.sh                 # Linux: instalar como servicio de usuario de systemd que arranca con el equipo
```

1. En **Registrar una sesión**, elige una y fija cuántas horas mantenerla.
2. Pulsa **Iniciar servicio** arriba a la derecha. Antes de eso no se envía nada.
3. **Probar ping** envía uno al momento para comprobar que acierta en la caché.

Abre el enlace privado una vez en cada navegador. Después basta con http://127.0.0.1:8787. La clave está en el archivo `secret`, que solo puede leer tu cuenta. No la compartas; para cambiarla, borra el archivo y reinicia.

La página solo se sirve en `127.0.0.1`. Para verla desde otro equipo: `ssh -L 8787:localhost:8787 <equipo>`.

## Cómo funciona

- 55 minutos después del **inicio** de la última petición, ejecuta `claude -p --resume <id> --fork-session --no-session-persistence` y solo pide "OK". Leer la caché reinicia su hora. Tu conversación no cambia.
- Cuando vuelves a usar la sesión, el reloj y el límite de horas empiezan de nuevo.
- Nunca hace ping a una caché caducada, porque la reescribiría entera.
- Se detiene al llegar al límite de horas, si un ping no acierta, tras 3 fallos seguidos y si la caché baja a 5 minutos.

## Cuándo compensa

Con los precios de lista de la API y un contexto de 150k:

| Modelo | Una escritura de 1 hora equivale a estas lecturas | Punto de equilibrio | Límite por defecto |
|---|---|---|---|
| Fable 5.1, 5.2 | 80 | unas 63 horas | 24 horas |
| Opus, Sonnet 5.5, 5.6 | 40 | unas 31 horas | 18 horas |
| Opus 5, 4.8, Sonnet 5, Haiku 5.5 | 20 | unas 16 horas | 4 horas |

Si estás fuera menos de una hora no hace falta, y si son varios días sale más caro. Los límites por defecto vienen de una simulación con unas 200 ausencias del autor durante 12 semanas. En ese mismo registro, el mejor caso ahorró solo un 6 % del coste total de las conversaciones principales.

## Antes de usarlo

- **Cada ping consume parte de tu uso.** No se ha publicado cómo cuentan las lecturas y escrituras de caché en los límites de la suscripción, así que la tabla no indica cuánto límite ahorras.
- Los precios están en `MODELS`, en `keepwarm.py`, y son de diciembre de 2026. Actualízalos tú si cambian o salen modelos nuevos. A los modelos desconocidos no se les hace ping.
- Lee los archivos de conversación de `~/.claude`. Es un formato interno de Claude Code y puede cambiar.
- Un ping es una ejecución real de `claude -p`, así que tus hooks y servidores MCP pueden arrancar con él. Durante un ping se bloquean todas las herramientas, y si el modelo intenta usar una, esa sesión deja de mantenerse. Una excepción: si la configuración gestionada por tu empresa desactiva los hooks, el bloqueo no funciona y solo quedan los permisos.
- En un equipo compartido: mientras keepwarm no está en marcha, otro usuario podría ocupar su puerto y mostrar una página falsa para obtener la clave de tu navegador. Instálalo como servicio y cambia la clave si sospechas una filtración.
- Comprueba que tu uso cumple los términos de Anthropic. Los límites de la suscripción suponen un uso individual normal.

## Pruebas

```bash
python3 -B test_keepwarm.py   # usa un claude falso: sin red y sin gastar uso
```

## Licencia

MIT. `base.css` y `tokens.css` se generaron con [Hallmark](licenses/hallmark-MIT.txt) (MIT) y luego se modificaron.
