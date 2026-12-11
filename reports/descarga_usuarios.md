# Descarga de puntajes de usuarios (AniList)

Actualizado el 2026-12-11 con `python -m src.ingest.anilist_usuarios`.

- ID máximo estimado: 8.462.031 (tramos de 1 M con usuarios: 6 M, 7 M, 8 M)
- IDs consultados al azar: 126.600, en 2.532 lotes y 22.826 pedidos
- Usuarios con alguna entrada de obras de pares: **30.000** (23.7% de los IDs consultados)
- … con algún puntaje: 18.587; probable escala de 3 puntos (se excluyen): 343
- Entradas guardadas: 1.076.532
- Rendimiento: 1.31 usuarios por pedido, unos **2.208 por hora** al límite de 28 pedidos por minuto
- Días de descarga: 2026-12-10, 2026-12-11

Los usuarios se eligen al azar por ID entre todas las cuentas de AniList; de cada uno se guardan solo las entradas de las obras que forman pares (sin las pendientes).
