# COMTCP v0.4.3 — prioridad CW experimental

Base: PyHamRemote/main, commit `ab0e44ca1745cebdbf16c46f7ab9e3c29f32cb47`, `bridge.py` v0.4.2, Git blob `0da42bdfc1cf4718ed134019222e2a1a6bb6579c`.

## Instalar en ambos extremos

1. Detener com2tcp y tcp2com. Respaldar los JSON locales y el puente. Los JSON incluidos corresponden a los dos canales del commit base; si hay cambios locales de COM, credenciales, TLS, coalescencia u otros, preservarlos al integrar los nuevos campos. No alterar los mapas de señales ni `safe_outputs`/`arm_on_low` sin comprobación física.
2. Extraer el ZIP en la raíz del repositorio (contiene `comtcp/`).
3. Desde `comtcp`, ejecutar `python actualizar_prioridad.py --check` y luego `python actualizar_prioridad.py`. El actualizador sólo acepta el blob Git exacto (normaliza CRLF), comprueba todos los anclajes y compila el resultado antes de sustituirlo; guarda `bridge.py.v0.4.2.bak`.
4. `python com2tcp.py --version` y `python tcp2com.py --version` deben devolver 0.4.3. Ambos lanzadores importan el mismo bridge.py; no requieren modificaciones.
5. `python -m unittest discover -s tests -p "test_priority*.py" -v` ejecuta las pruebas nuevas sobre la instalación. El ensayo de sockets no requiere COM ni transmisor.
6. Arrancar los dos extremos con los comandos habituales. Para pruebas de CW, inhibir RF físicamente, desconectar PTT/KEY del transmisor si es posible y observar la forma de onda de la salida con instrumental. Reanudar RF sólo tras verificar el estado de reposo y los tiempos de desactivación.

Alternativa: desde la raíz del repo, después de extraer el ZIP, `git apply --check comtcp/bridge-v0.4.3.patch` y `git apply comtcp/bridge-v0.4.3.patch`. NO ejecutar también el actualizador. Esta alternativa modifica sólo bridge.py; el resto de archivos ya están incluidos en el ZIP. La comprobación de blob y la copia de respaldo pertenecen al actualizador.

## Configuración

En ambos archivos, canal 1 CAT: `priority=10`, `priority_mode="normal"`, `poll_ms=2`. Canal 2 Keyer: `priority=100`, `priority_mode="exclusive"`, `priority_hold_ms=65`, `priority_max_ms=300`, `priority_lines=["rts","dtr"]`, `poll_ms=1`, `coalesce_ms=0`.

- `priority`: entero 0..100 (predeterminado 50). Cuando algún canal usa `priority` o `exclusive`, todos los canales se ordenan por valor; empate FIFO de llegada entre cabeceras; siempre FIFO interno. Si todos usan `normal`, se conserva el FIFO y la capacidad compartida anterior.
- `priority_mode`: `normal`, `priority` (adelantamiento), `exclusive` (adelantamiento y suspensión temporal de DATA de canales inferiores). Enviar y recibir cambios de las señales lógicas seleccionadas activa la exclusividad local, en ambos extremos; no cambia el protocolo v2.
- `priority_lines`: señales lógicas del protocolo observadas para exclusividad; inicialmente RTS y DTR. Si una señal es PTT y permanece activa, CAT podría quedar relegado durante toda la portadora con ventanas de alivio. Para priorizar sólo CW, seleccionar la señal efectivamente usada por el manipulador y usar la misma lista en ambos extremos. Una muestra inicial inactiva no activa la ventana.
- `priority_hold_ms`: 0..5000; se mantiene la exclusividad durante la señal activa y hasta este intervalo después del último flanco. No identifica caracteres Morse reales.
- `priority_max_ms`: 1..10000; objetivo máximo de espera de una cola inferior bloqueada antes de autorizar una trama de alivio. NO es una garantía temporal de entrega: los flancos prioritarios pendientes y el socket pueden postergar la trama. Tras el alivio comienza otro intervalo si la exclusividad continúa. No se fuerza el corte de una señal activa.
- Se usan colas FIFO separadas con límite `queue_frames` por canal si la priorización está activa. Si una cola se desborda se cierra la sesión como antes: no se descartan silenciosamente bytes o flancos. El hilo de red se despierta con socketpair; si falla, recurre a polling objetivo de 1 ms. En Windows se intenta elevar sólo los hilos `priority`/`exclusive` a THREAD_PRIORITY_HIGHEST (no clase de proceso REALTIME); si falla queda registrado y continúa.
- DATA de CAT se difiere; las tramas de control no se someten a la exclusividad. Para conservar FIFO, si una trama de control espera detrás de datos del mismo canal se libera ese prefijo; no se adelanta un DOWN sobre los bytes/flancos previos del mismo canal. DOWN a la cabeza tiene precedencia global cuando hay prioridades. Los PING conservan la lógica anterior. Los hilos serie siguen leyendo, los datos CAT ya enviados o recibidos pueden continuar. TCP no permite adelantarse a una trama que ya está siendo escrita, ni a bytes en buffers del SO. No se regeneran señales.
- Modo normal: telemetría básica cada 60 s (v0.4.2), con una línea SCHED por canal activo. `--verbose`: intervalo JSON (10 s en la base). `edgesTX/RX` cuenta cambios lógicos observados localmente; `dispatchAvg/Max` mide cola de salida hasta selección, NO tiempo de extremo a extremo; en canales prioritarios se mide LINES (incluye snapshots), en normales todas las tramas. `deferred` cuenta cabeceras diferidas distintas, `holdMax` la espera total de las tramas diferidas despachadas, `queueMax` máximo tamaño de la cola de salida, `relief` número de despachos de alivio. Estadísticas por sesión; se reinician con la conexión y con cada reporte. No se mide P99 ni jitter físico.

## Pruebas A/B

A: ambos canales `priority_mode=normal`, poll_ms del Keyer=2 (reproduce política anterior); B: Keyer `priority_mode=priority`, mantener poll_ms=1 para ensayos B/C/D; C: Keyer exclusive, hold 65 ms; D: hold 120 ms. Para aislar únicamente el efecto del planificador, repetir A con poll_ms=1. Mantener misma velocidad CW, mensaje, parámetros y carga CAT. Cambiar ambos JSON, reiniciar ambos extremos. Medir duración de puntos/rayas y espacios en salida remota, no sólo el resumen SCHED.

## Seguridad y límites

No se modifica autenticación/TLS, protocolo, coalescencia CAT, reasignación de señales, rearmado ni salida segura de v0.4.2. El timeout TCP existente es 8 s; esta versión no incluye un watchdog físico independiente de CW/PTT. Un corte de red puede dejar una línea activa hasta el timeout; una orden de desactivación transportada como DATA CAT también puede ser diferida. No confiar en CAT ni en el software como único mecanismo de corte. Disponer de corte de RF independiente. Mantener la clave compartida larga y TLS o VPN de confianza; los JSON conservan los parámetros de conexión de la línea base.

## Verificación

Se leyó el código por el conector GitHub, se verificó el SHA del blob y la presencia única de los 13 anclajes. No se pudo descargar el fichero completo al contenedor; por eso se entrega un parche y actualizador local, no un bridge.py de reemplazo. Se ejecutaron 13 pruebas unitarias de scheduler/configuración y una prueba de comunicación bidireccional por sockets con la sección Session extraída de la base y modificada por los mismos cambios. Se verificó que el diff y el actualizador producen idénticas modificaciones en un fixture de los fragmentos afectados. No se ha ejecutado la suite completa de la línea base ni se ha probado en Windows/SerialLoom, con ZeroTier o con equipo real. Ejecutar las pruebas nuevas y la suite existente en el repositorio instalado antes de la prueba RF.
