# Descarga de puntajes de usuarios (AniList)

Actualizado el 2026-12-10 con `python -m src.ingest.anilist_usuarios`.

- ID máximo estimado: 8.462.031 (tramos de 1 M con usuarios: 6 M, 7 M, 8 M)
- IDs consultados al azar: 77.050, en 1.541 lotes y 13.858 pedidos
- Usuarios con alguna entrada de obras de pares: **18.303** (23.8% de los IDs consultados)
- … con algún puntaje: 11.297; probable escala de 3 puntos (se excluyen): 217
- Entradas guardadas: 653.313
- Rendimiento: 1.32 usuarios por pedido, unos **2.218 por hora** al límite de 28 pedidos por minuto
- Días de descarga: 2026-12-10, 2026-12-11

Los usuarios se eligen al azar por ID entre todas las cuentas de AniList; de cada uno se guardan solo las entradas de las obras que forman pares (sin las pendientes).
