# Estado de la versión 2 — capítulos

## Terminados y verificados (1080x1920, 30 fps)
- Capítulo 1: clips/capitulo_01_la_leyenda_y_el_tambor_roto.mp4 (52,5 s)
- Capítulo 2: clips/capitulo_02_la_ultima_ensenanza_del_maestro.mp4 (37,2 s)
- Capítulo 3: clips/capitulo_03_los_jaguares_de_dorimen.mp4 (30,1 s)
- Capítulo 4: clips/capitulo_04_el_regreso_de_la_fe.mp4 (31,1 s)
- Capítulo 5: clips/capitulo_05_el_despertar_y_la_prueba.mp4 (32,1 s)
- Capítulo 6: clips/capitulo_06_el_canto_del_nagual.mp4 (34,1 s)
- Capítulo 7: clips/capitulo_07_el_corazon_de_la_ciudad.mp4 (27,1 s)
- Capítulo 8: clips/capitulo_08_el_corazon_y_la_promesa.mp4 (25,6 s). Narración final corregida: Dorimen se convierte en un enorme jaguar negro.
- Capítulo 9: clips/capitulo_09_la_muerte_de_dorimen.mp4 (30,5 s)
- Compilado vertical: clips/10_temporada_1_completa_compilado_vertical.mp4 (310,1 s). README.md actualizado.

Hojas de contacto: previews/capitulo_0N_hoja_contacto.jpg.

## Estado de la temporada
Los nueve capítulos suman 300,5 s (5 min 0,5 s). Con la tarjeta final, el compilado dura 5 min 10 s.

## Preparado para continuar
- Guion: guion_maestro.md.
- Voces de los capítulos 2 a 9: capitulos/voces_caps.json (líneas en capitulos/lineas_caps.json; voces_caps.py).
- Referencias: capitulo1/ref_nino.jpg, ref_maestro.jpg, ref_dorimen.jpg, ref_jaguar.jpg; refs/ref_nina.jpg (la niña en caricatura), refs/ref_tambor.jpg (tambor de danza cilíndrico con cuerdas, roto, con baqueta), refs/ref_dragon.jpg (dragón verde en caricatura). Para mantener la continuidad, pueden usarse también cuadros de los capítulos 4 a 6.
- Montaje general: capitulos/montar_cap.py <cfg.json>; ejemplos capitulos/cfg_cap4.json, cfg_cap5.json y cfg_cap6.json.
- Hojas de contacto: capitulos/hoja.py <video> <salida.jpg> <timeline.json>. Hojas de escenas: capitulo1/contacto.py <salida.jpg> <videos...>. Verificación de audio: capitulos/transcribir.py <videos...>.
- Escenas generadas: capitulos/escenas/.

## Continuidad obligatoria
- Un solo estilo: caricatura 2D. Dorimen es un brujo encapuchado con túnica negra y ojos rojos; los jaguares negros de ojos rojos son sus nahuales.
- El niño danzante lleva el penacho blanco y turquesa desde el capítulo 4.
- La niña no lleva penacho de plumas: lleva un listón rosa en su trenza larga, blusa crema bordada y falda verde azulada.
- Los ojos rojos solo van en las criaturas, nunca en las ventanas de las casas.
- El tambor es el tambor de danza de madera, de dos parches y con cuerdas, golpeado con baqueta.
- Final del capítulo 9: configurar "final" para el avance de la Temporada 2.

## Tomas débiles
- Capítulo 1: Dorimen aparece de espaldas al inicio; no hay sincronía labial.
- Capítulos 2 y 3: en algunas tomas la niña lleva penacho; al final del capítulo 2 hay ojos rojos en ventanas.
- Capítulo 4: el niño no lleva el penacho mientras se ata las sonajas; cerca del inicio se ven plumas detrás de la niña (son del penacho del niño).
- Capítulo 5: la primera toma empieza muy cerrada en las piernas del niño; breve aparición de una silueta dorada algo extraña; pausa larga antes de «Continuará».
- Capítulo 6: un jaguar pasa muy cerca de la cámara; mientras habla el dragón, dos jaguares pequeños siguen cerca de los niños, que sonríen durante el ataque; transición disuelta al dragón.

- Capítulo 7: en el círculo de listones aparecen danzantes que se parecen a los niños; al final, la niña vuelve a verse borrosa al fondo.
- Capítulo 8: al inicio los niños se ven pequeños en la azotea; Dorimen cae como un jaguar algo menos gigantesco de lo descrito.
- Capítulo 9: antes de desaparecer, Dorimen adopta brevemente una forma oscura irregular; la niña aparece antes de lo esperado en la primera escena; el avance de la Temporada 2 está ralentizado y muestra dos siluetas por un momento
- En toda la serie no hay sincronía labial.

## Publicación
Clon separado en /workspace/rmv-publicacion-dorimen (D-lang-gif/rmv-capital-sistema, rama main). No usar /workspace/repo_rmv_capital_sistema, que tiene cambios ajenos.

