# comtcp v0.4.0 — agrupación TCP → serie

Parche incremental sobre el ZIP comtcp_v0.3.0.zip. Extraer el contenido sobre el directorio que contiene com2tcp.py y tcp2com.py. No sustituye los JSON ni los scripts de ejecución. Detener el programa antes de reemplazar los archivos.

## Activación

En el objeto del canal CAT dentro de `ports` en el JSON del cliente, agregar:

```json
"coalesce_ms": 5,
"coalesce_max_ms": 20
```

Conservar los demás campos, especialmente keyword, device, application_port, mapeo de líneas, TLS y puertos. Agregar las comas necesarias. El servidor puede seguir ejecutando v0.3.0: no cambia el protocolo de red v2. Para disponer de la opción en el servidor, instalar también allí el parche; no es necesario habilitarla.

- `coalesce_ms` (0..1000 ms, default 0): intervalo de inactividad desde el último fragmento consumido. Cero mantiene la entrega inmediata original.
- `coalesce_max_ms` (1..1000 ms, default 20): intervalo máximo nominal desde el primer fragmento; debe ser mayor o igual al primero.
- El buffer es por canal, limitado a 4096 bytes. Se entrega antes de exceder el límite o al alcanzarlo. Conserva todos los bytes y su orden, incluso NUL, sin interpretar CAT.
- Los cambios de control se procesan en el mismo ciclo, sin pasar por el buffer. Por ello pueden adelantarse a datos retenidos. No habilitar agrupación en canales donde se requiera sincronización temporal estricta entre datos y señales.
- No se reenvían datos pendientes al cambiar de conexión, recibir DOWN, cerrar el dispositivo o detener el programa. Se contabilizan como descartados. Las escrituras fallidas no se reintentan.
- Los tiempos son nominales, no garantías de tiempo real: dependen del polling, latencia de escritura, controlador y planificación del SO. Una sola llamada a write tampoco garantiza que el receptor obtenga todos los bytes en una sola lectura.

## Verificación

Ejecutar `python com2tcp.py --version` (0.4.0), luego el launcher existente o `python com2tcp.py --config com2tcp.json --ip zt-lu7dz --port 9000 --verbose`.

Esperar mensajes como:

```
[1:CAT] TCP->serial coalesce idle=5ms max=20ms limit=4096B
[1:CAT] TCP->serial COALESCED 11B chunks=2 b'FA28020000;'
```

Si el problema persiste, comparar el log de OmniRig con los datos agrupados y obtener el texto exacto de la excepción. Probar inicialmente con PTT inhibido. Mantener la opción de escritura síncrona de HHD que permitió recuperar los comandos. Si es necesario, probar 10/30 ms; revertir con coalesce_ms=0.

## Pruebas

`python -m unittest discover -s tests -v` ejecuta las pruebas incluidas en la base y las nuevas. Se verificaron 25 pruebas en Linux, incluidas simulaciones de puertos, integración PTY/TCP, reconexión, TLS, integridad binaria, controles, límites y agrupación. No se realizó prueba física con Windows/HHD/OmniRig.
