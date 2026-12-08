PyHamRemote / comtcp 0.4.2 — actualización de telemetría
Base: bridge.py 0.4.1, GitHub lu7did/PyHamRemote, main
Git blob: 246db9d385b2805cfad5d0b179525350ba0c140c

Instalación (cliente y servidor, con el puente detenido):
1. Extraer actualizar_telemetria.py al directorio comtcp.
2. python actualizar_telemetria.py --check
3. python actualizar_telemetria.py
4. python com2tcp.py --version  (cliente)
   python tcp2com.py --version  (servidor)
   Ambos deben indicar 0.4.2.

El actualizador modifica bridge.py en el lugar, conservando copia .bak.
Si el archivo no coincide exactamente con el blob de GitHub (se acepta CRLF),
se detiene sin modificarlo. No modifica los JSON, los puntos de entrada,
las señales ni la lógica de coalescencia, autenticación o transporte.

Normal: INFO/WARNING/ERROR; conexiones y desconexiones, estadísticas cada
60 s incluso si telemetry_seconds=10 en el JSON. Sin tramas ni datos CAT.
--verbose: DEBUG original, incluyendo detalle de coalescencia, y el intervalo
telemetry_seconds original (30 s por defecto si no se configura).

Reversión: detener puente y copiar bridge.py.v0.4.1.bak sobre bridge.py.
