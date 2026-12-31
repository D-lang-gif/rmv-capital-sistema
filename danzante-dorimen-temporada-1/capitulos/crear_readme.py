import os,glob,subprocess,datetime,json
B="/workspace/danzante-dorimen-temporada-1"
os.chdir(B)
data=[
("La leyenda y el tambor roto","Dorimen, el Nagual, quiere acabar con la danza de Gómez Palacio. El viejo maestro de Luján le entrega su tambor sagrado al niño danzante, pero Dorimen lo rompe con su magia.","Cuenta la leyenda que en Gómez Palacio vive Dorimen, un brujo que se convierte en jaguar… 🐆 ¿Sabías esta historia? Síguenos para conocer lo que pasa con el tambor del niño danzante. 🥁"),
("La última enseñanza del maestro","Bajo la lluvia, el viejo maestro deja su última enseñanza: «Baila para recordar». La niña, guardiana de las sonajas, llega para acompañar al niño danzante.","«Baila para recordar». 🌧️ ¿Quién te enseñó a ti nuestras tradiciones? Coméntalo y comparte este capítulo con tu familia."),
("Los jaguares de Dorimen","Los niños huyen entre los mezquites de los jaguares negros que obedecen a Dorimen. Frente a ellos aparece el Nagual.","Los jaguares de Dorimen rodean a los niños… 🐆 ¿Crees que lograrán escapar? Cuéntanos en los comentarios."),
("El regreso de la fe","Los niños se refugian en el altar de la Virgen de Guadalupe. El niño se pone el penacho de su maestro y se ata las sonajas, y la grieta del tambor empieza a brillar.","Cuando falta el valor, la fe y la amistad iluminan el camino. ✨ Comparte este mensaje con alguien que necesite recordarlo."),
("El Despertar y la Prueba","El niño danzante descubre su poder al bailar y un anillo de luz dorada lo rodea. Desde una colina, Dorimen lo observa.","¡No tienes que demostrar nada! ¡Solo baila! 🥁 Síguenos para ver cómo sigue despertando el Danzante Legendario."),
("El Canto del Nagual","Dorimen reúne a sus jaguares, pero el dragón verde, guardián de los danzantes, baja del cielo para proteger a los niños. Entonces Dorimen dirige su oscuridad hacia la ciudad.","¡Llegó el dragón verde, guardián de los danzantes! 🐉 Comenta cuál es tu personaje favorito hasta ahora."),
("El Corazón de la Ciudad","La oscuridad llega a la plaza de Gómez Palacio. Los niños y los danzantes forman un círculo de listones, hasta que una ola oscura de Dorimen separa a los amigos.","Cuando bailamos juntos, nadie está solo. 🎀 Etiqueta a la persona con la que bailarías para defender nuestras tradiciones."),
("El Corazón y la Promesa","Los niños se reencuentran en una azotea y prometen bailar hasta el amanecer. El tambor y la sonaja brillan, mientras Dorimen se convierte en un enorme jaguar negro y cae sobre la plaza.","«Te prometo que bailaremos juntos hasta el amanecer». 🌅 Mañana llega la gran batalla final. ¡Síguenos para no perdértela!"),
("La Muerte de Dorimen","En la gran plaza, el niño, su amiga, los danzantes y el dragón verde enfrentan a Dorimen. La cultura, la tradición y la fe vencen al Nagual, pero una nueva sombra aparece entre las ruinas.","Dorimen fue vencido por la cultura, la tradición y la fe… pero la leyenda aún no termina. 🥁✨ Comenta qué te gustaría ver en la Temporada 2. ¡Que viva la danza!"),
("Temporada 1 Completa — Compilado","Los nueve capítulos completos, en orden, con sus títulos y una tarjeta final con los créditos y la invitación a seguir, comentar y compartir.","¡Ya puedes ver completa la Temporada 1 de La Muerte de Dorimen — El Danzante Legendario! 🥁 Sigue la historia, comenta qué escena te gustó más y compártela con tu familia. ¡Que viva la danza!")
]
tags="#DíaDelDanzante2026 #LujánTierraDeDanzantes #QueVivaLaDanza #GómezPalacioDanza #GómezPalacio #TradiciónMexicana #DanzaDePluma"
files=sorted(glob.glob("clips/capitulo_0[1-9]_*.mp4"))+["clips/10_temporada_1_completa_compilado_vertical.mp4"]
assert len(files)==10
days=["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
months=["","enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre"]
def meta(f):
 d=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f]))
 return d,os.path.getsize(f)/1e6
def fmt(d):
 s=round(d);return f"{s//60}:{s%60:02d}"
rows=[];sections=[];total=0
for i,(f,(title,syn,cap)) in enumerate(zip(files,data)):
 d,sz=meta(f)
 if i<9:total+=d
 date=datetime.date(2026,12,31)+datetime.timedelta(days=i)
 hour="9:00 p. m." if i==9 else ("8:30 p. m." if i in (2,5,8) else "8:00 p. m.")
 when=f"{days[date.weekday()]} {date.day} de {months[date.month]} de {date.year}, {hour}"
 label=f"Capítulo {i+1} — {title}" if i<9 else title
 rows.append(f"| {i+1} | [{label}]({f}) | {fmt(d)} | {sz:.1f} MB | {when} |")
 sections.append(f"""### {label}

{syn}

**Duración:** {d:.1f} s · **Tamaño:** {sz:.1f} MB · **Publicar:** {when} (hora del centro de México)

Texto para copiar:

~~~text
{cap}
{tags}
~~~
""")
cd,cs=meta(files[-1])
text=f"""# La Muerte de Dorimen — El Danzante Legendario · Temporada 1

Serie de caricatura animada en 2D para toda la familia del **Instituto de Arte y Cultura General Gregorio A. García, A.C.**, Villa Gregorio A. García, Gómez Palacio, Durango.

## Sinopsis

Cuenta la leyenda que en Gómez Palacio vive Dorimen, el Nagual, un brujo que se convierte en jaguar y quiere acabar con la danza. En Luján, tierra de danzantes, un niño hereda de su viejo maestro un tambor sagrado que Dorimen rompe. Con la ayuda de su amiga, la guardiana de las sonajas, de los danzantes de su pueblo y del dragón verde guardián, el niño descubre su poder al danzar y defiende la cultura, la tradición y la fe.

Versión 2. Todos los videos son verticales, de 1080 × 1920 y 30 cuadros por segundo, con narración, voces y subtítulos en español. La música fue creada para esta serie. Los nueve capítulos suman {fmt(total)}; el compilado dura {fmt(cd)} con la tarjeta final.

## Orden de reproducción y calendario de publicación

Publicar un video por día, entre las **7 y las 10 p. m., hora del centro de México (CDMX, UTC−6)**. Para ver la temporada completa de una sola vez, reproducir el compilado.

| Orden | Video | Duración | Tamaño | Publicación sugerida |
|---:|---|---:|---:|---|
"""+"\n".join(rows)+"""

## Sinopsis y textos para publicar

"""+"\n".join(sections)+"""
## Guion, hojas de contacto y versión anterior

- [Guion maestro](guion_maestro.md)
- [Hoja de contacto del compilado](previews/compilado_hoja_contacto.jpg)
- Hojas de contacto de cada capítulo en [previews](previews/).
- Los videos de la primera versión se conservan en [v1](v1/).

© Instituto de Arte y Cultura General Gregorio García. Todos los derechos reservados.
"""
open("README.md","w").write(text)
print("README written")
